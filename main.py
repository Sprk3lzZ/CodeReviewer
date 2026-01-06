import asyncio
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

load_dotenv()

# Website directory
WEBSITE_DIR = Path(__file__).parent / "website"
SAMPLES_DIR = Path(__file__).parent / "samples"
ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"

Language = Literal["python", "c", "javascript", "typescript", "cpp"]

# ----------------------------
# Models (entrée / sortie)
# ----------------------------
class ReviewRequest(BaseModel):
    language: Language
    code: str = Field(min_length=1, description="Source code to analyze")
    filename: Optional[str] = Field(default=None, description="Optional filename")
    focus: Optional[Literal["security", "quality", "both"]] = "both"
    max_issues_per_model: int = Field(default=25, ge=1, le=200)

    # Consensus (multi-provider)
    consensus: bool = True
    consensus_min_providers: int = Field(default=2, ge=1, le=3)


class Issue(BaseModel):
    provider: str
    type: Literal["bug", "security", "style", "performance", "maintainability", "other"]
    rule_id: Optional[str] = None
    message: str
    severity: Literal["low", "medium", "high", "critical"]
    line: Optional[int] = None
    column: Optional[int] = None
    end_line: Optional[int] = None
    cwe: Optional[str] = None
    evidence: Optional[str] = None
    fix_suggestion: Optional[str] = None


class ProviderReview(BaseModel):
    provider: str
    ok: bool
    duration_ms: int
    total_issues: int
    by_severity: Dict[str, int]
    by_type: Dict[str, int]
    issues: List[Issue]
    error: Optional[str] = None


class ReviewResponse(BaseModel):
    language: Language

    # Résultat final (dédupe + consensus)
    total_issues: int
    by_severity: Dict[str, int]
    by_type: Dict[str, int]
    issues: List[Issue]

    # ✅ Une réponse par modèle
    provider_results: List[ProviderReview]

    providers_used: List[str]
    duration_ms_total: int


# ----------------------------
# Model Ranking Models
# ----------------------------
class RankingRequest(BaseModel):
    language: Optional[Language] = None  # None = all languages


class GroundTruthIssue(BaseModel):
    type: str
    severity: str
    line: Optional[int]
    message_keywords: List[str]
    cwe: Optional[str] = None


class SampleMetadata(BaseModel):
    language: str
    name: str
    description: str
    expected_issues: List[GroundTruthIssue]
    total_expected_issues: int


class SampleResult(BaseModel):
    sample_name: str
    language: str
    expected_issues_count: int
    provider_results: List[ProviderReview]


class ProviderScore(BaseModel):
    provider: str
    total_samples: int
    total_expected_issues: int
    total_detected_issues: int
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float
    f1_score: float
    total_duration_ms: int
    average_duration_ms: float


class RankingResponse(BaseModel):
    samples_tested: List[SampleResult]
    provider_scores: List[ProviderScore]
    ranking: List[str]  # Provider names sorted by F1 score
    total_duration_ms: int


# ----------------------------
# Prompt + Schema JSON attendu
# ----------------------------
RESPONSE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string"},
                    "rule_id": {"type": ["string", "null"]},
                    "message": {"type": "string"},
                    "severity": {"type": "string"},
                    "line": {"type": ["integer", "null"]},
                    "column": {"type": ["integer", "null"]},
                    "end_line": {"type": ["integer", "null"]},
                    "cwe": {"type": ["string", "null"]},
                    "evidence": {"type": ["string", "null"]},
                    "fix_suggestion": {"type": ["string", "null"]},
                },
                "required": ["type", "message", "severity"],
            },
        }
    },
    "required": ["issues"],
}

def get_system_instructions(language: str) -> str:
    """Get system instructions with language placeholder filled."""
    return f"""You are a code audit engine (compilation/syntax + bugs + security + quality) for {language} code.
You analyze STATICALLY (do not execute code, do not make network calls, do not assume external files).

Output: YOU MUST RETURN ONLY valid JSON, with no text around it.

Objectives:
1) Blocking errors (compilation/syntax/typing) — if obvious when reading.
2) Real and actionable security vulnerabilities.
3) Probable logical bugs (crash, NPE, undefined, resource leaks).
4) Quality/performance/maintainability issues only if they are significant.

NOISE REDUCTION RULES (VERY IMPORTANT):
- Do NOT report "print()/console.log()" as a security flaw by default.
  -> Only report if the code clearly prints a secret (api key/token/password/private key), or PII (email, phone, address), or sensitive production data.
- Do NOT report "hardcoded string" for trivial strings (e.g., "hello world", UI labels).
  -> Only report if it's a secret, critical endpoint, sensitive path, or security parameter.
- Do not propose invented rules. No non-actionable "best practice" false positives.
- If a point is debatable, do NOT return it (or then severity=low + short and concrete justification).

STRICT JSON FORMAT:
{{
  "issues": [
    {{
      "type": "compile" | "bug" | "security" | "style" | "performance" | "maintainability" | "other",
      "rule_id": string|null,
      "message": string,
      "severity": "low"|"medium"|"high"|"critical",
      "line": int|null,
      "column": int|null,
      "end_line": int|null,
      "cwe": string|null,
      "evidence": string|null,
      "fix_suggestion": string|null,
      "confidence": "low"|"medium"|"high"
    }}
  ]
}}

CONVENTIONS:
- line/column are 1-indexed.
- "compile" = error that would prevent code from parsing/typing/compiling (depending on language).
- "security" must include a CWE if possible (e.g., CWE-79, CWE-89, CWE-78).
- evidence: a short excerpt or precise description (not paragraphs).
- fix_suggestion: a concrete correction (not blabla).
- confidence: high if certain, medium if probable, low if hypothesis.
"""


def build_user_prompt(req: ReviewRequest) -> str:
    focus = req.focus or "both"
    return f"""
Language: {req.language}
Requested focus: {focus}  (security / quality / both)
Goal: Find compilation/syntax/typing errors, vulnerabilities, and real bugs.

Constraints:
- Do not invent external context.
- Do not request other files.
- Limit: maximum {req.max_issues_per_model} issues, prioritize the most severe.
- If focus="security": return only type="security" or "compile" if blocking.
- If focus="quality": return "compile" + bugs/quality (no security except if obviously critical).
- If focus="both": everything.

Code:
{req.code}
""".strip()


# ----------------------------
# Dedupe / Consensus / Aggregation
# ----------------------------
def dedupe_issues(issues: List[Issue]) -> List[Issue]:
    seen = set()
    out: List[Issue] = []
    for it in issues:
        key = (it.provider, it.type, it.line or -1, (it.message[:120] if it.message else ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def consensus_filter(issues: List[Issue], min_providers: int) -> List[Issue]:
    """
    Garde une issue seulement si elle est trouvée par au moins min_providers providers.
    Matching: type + line + message (début) (provider ignoré).
    """
    buckets: Dict[tuple, List[Issue]] = {}

    for it in issues:
        key = (it.type, it.line or -1, (it.message[:120] if it.message else ""))
        buckets.setdefault(key, []).append(it)

    kept: List[Issue] = []
    sev_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

    for group in buckets.values():
        providers = {g.provider for g in group}
        if len(providers) >= min_providers:
            # Garde la plus sévère comme représentante
            group_sorted = sorted(group, key=lambda x: sev_order.get(x.severity, 0), reverse=True)
            kept.append(group_sorted[0])

    return kept


def aggregate_counts(issues: List[Issue]) -> (Dict[str, int], Dict[str, int]):
    by_sev: Dict[str, int] = {"low": 0, "medium": 0, "high": 0, "critical": 0}
    by_type: Dict[str, int] = {
        "bug": 0, "security": 0, "style": 0, "performance": 0, "maintainability": 0, "other": 0
    }
    for it in issues:
        by_sev[it.severity] = by_sev.get(it.severity, 0) + 1
        by_type[it.type] = by_type.get(it.type, 0) + 1
    return by_sev, by_type


# ----------------------------
# Parsing JSON robuste
# ----------------------------
JSON_RE = re.compile(r"\{.*\}", re.DOTALL)

def extract_json(text: str) -> Dict[str, Any]:
    text = (text or "").strip()

    try:
        return json.loads(text)
    except Exception:
        pass

    m = JSON_RE.search(text)
    if not m:
        raise ValueError("No JSON object detected in model response.")
    return json.loads(m.group(0))


def normalize_issue(provider: str, raw: Dict[str, Any]) -> Issue:
    t = (raw.get("type") or "other").lower()
    if t not in {"bug","security","style","performance","maintainability","other"}:
        t = "other"

    sev = (raw.get("severity") or "low").lower()
    if sev not in {"low","medium","high","critical"}:
        sev = "low"

    msg = str(raw.get("message") or "").strip() or "Issue detected (message missing)."

    return Issue(
        provider=provider,
        type=t,  # type: ignore
        rule_id=raw.get("rule_id"),
        message=msg,
        severity=sev,  # type: ignore
        line=raw.get("line"),
        column=raw.get("column"),
        end_line=raw.get("end_line"),
        cwe=raw.get("cwe"),
        evidence=raw.get("evidence"),
        fix_suggestion=raw.get("fix_suggestion"),
    )


# ----------------------------
# Providers
# ----------------------------
@dataclass
class ProviderResult:
    provider: str
    issues: List[Issue]
    raw_text: str


def get_env(name: str) -> Optional[str]:
    v = os.getenv(name)
    return v.strip() if v else None


class OpenAIProvider:
    name = "openai"

    def __init__(self):
        api_key = get_env("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY missing.")
        from openai import OpenAI
        self.client = OpenAI(api_key=api_key)
        self.model = get_env("OPENAI_MODEL") or "gpt-4.1-mini"

    async def review(self, req: ReviewRequest) -> ProviderResult:
        prompt = build_user_prompt(req)
        system_instructions = get_system_instructions(req.language)

        def _call():
            resp = self.client.responses.create(
                model=self.model,
                input=[
                    {"role": "system", "content": system_instructions},
                    {"role": "user", "content": prompt},
                ],
            )
            return resp.output_text or ""

        text = await asyncio.to_thread(_call)
        data = extract_json(text)
        raw_issues = data.get("issues", []) if isinstance(data, dict) else []
        issues = [normalize_issue(self.name, x) for x in raw_issues if isinstance(x, dict)]
        return ProviderResult(provider=self.name, issues=issues, raw_text=text)


class GeminiProvider:
    name = "gemini"

    def __init__(self):
        api_key = get_env("GEMINI_API_KEY") or get_env("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY (or GOOGLE_API_KEY) missing.")
        from google import genai
        self.client = genai.Client(api_key=api_key)
        self.model = get_env("GEMINI_MODEL") or "gemini-2.5-flash"

    async def review(self, req: ReviewRequest) -> ProviderResult:
        prompt = build_user_prompt(req)
        system_instructions = get_system_instructions(req.language)

        def _call():
            resp = self.client.models.generate_content(
                model=self.model,
                contents=[system_instructions + "\n\n" + prompt],
            )
            return (resp.text or "").strip()

        text = await asyncio.to_thread(_call)
        data = extract_json(text)
        raw_issues = data.get("issues", []) if isinstance(data, dict) else []
        issues = [normalize_issue(self.name, x) for x in raw_issues if isinstance(x, dict)]
        return ProviderResult(provider=self.name, issues=issues, raw_text=text)


class ClaudeProvider:
    name = "claude"

    def __init__(self):
        api_key = get_env("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY missing.")
        from anthropic import Anthropic
        self.client = Anthropic(api_key=api_key)
        self.model = get_env("CLAUDE_MODEL") or "claude-sonnet-4-5-20250929"

    async def review(self, req: ReviewRequest) -> ProviderResult:
        prompt = build_user_prompt(req)
        system_instructions = get_system_instructions(req.language)

        def _call():
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=2000,
                system=system_instructions,
                messages=[{"role": "user", "content": prompt}],
            )
            parts = []
            for block in getattr(resp, "content", []) or []:
                txt = getattr(block, "text", None)
                if txt:
                    parts.append(txt)
            return "\n".join(parts).strip()

        text = await asyncio.to_thread(_call)
        data = extract_json(text)
        raw_issues = data.get("issues", []) if isinstance(data, dict) else []
        issues = [normalize_issue(self.name, x) for x in raw_issues if isinstance(x, dict)]
        return ProviderResult(provider=self.name, issues=issues, raw_text=text)


# ----------------------------
# API
# ----------------------------
app = FastAPI(title="Multi-LLM Code Reviewer", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
if WEBSITE_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEBSITE_DIR)), name="static")

PROVIDERS = []
for ProviderCls in (OpenAIProvider, GeminiProvider, ClaudeProvider):
    try:
        PROVIDERS.append(ProviderCls())
    except Exception:
        pass


@app.get("/")
def root():
    # Serve index.html from website directory
    index_path = WEBSITE_DIR / "index.html"
    if index_path.exists():
        return FileResponse(path=str(index_path), media_type="text/html")
    return {"docs": "/docs", "health": "/health", "review": "/review"}


@app.get("/health")
def health():
    return {
        "ok": True,
        "providers_ready": [p.name for p in PROVIDERS],
        "models": {
            "openai": get_env("OPENAI_MODEL") or "gpt-4.1-mini",
            "gemini": get_env("GEMINI_MODEL") or "gemini-2.5-flash",
            "claude": get_env("CLAUDE_MODEL") or "claude-sonnet-4-5-20250929",
        },
    }


async def timed_provider_call(provider, req: ReviewRequest):
    start = time.perf_counter()
    try:
        res: ProviderResult = await provider.review(req)
        dur_ms = int((time.perf_counter() - start) * 1000)
        return provider.name, True, dur_ms, res.issues, None
    except Exception as e:
        dur_ms = int((time.perf_counter() - start) * 1000)
        return provider.name, False, dur_ms, [], str(e)


# ----------------------------
# Model Ranking Functions
# ----------------------------
def load_samples(language_filter: Optional[str] = None) -> List[tuple[str, str, SampleMetadata]]:
    """
    Load all samples from the samples directory.
    Returns list of (code_path, code_content, metadata) tuples.
    """
    samples: List[tuple[str, str, SampleMetadata]] = []
    if not SAMPLES_DIR.exists():
        print(f"Samples directory does not exist: {SAMPLES_DIR}")
        return samples

    # Map language dir names to file extensions
    lang_extensions = {
        "python": [".py"],
        "javascript": [".js"],
        "c": [".c"],
        "cpp": [".cpp", ".cc", ".cxx"],
    }

    # Standard benchmark samples from project/samples
    if SAMPLES_DIR.exists():
        for lang_dir in SAMPLES_DIR.iterdir():
            if not lang_dir.is_dir():
                continue

            lang = lang_dir.name.lower()  # Normalize to lowercase
            if language_filter and lang != language_filter.lower():
                continue

            extensions = lang_extensions.get(lang, [".py", ".js", ".c"])

            for ext in extensions:
                for code_file in lang_dir.glob(f"*{ext}"):
                    if code_file.name.endswith("_ground_truth.json"):
                        continue

                    # Extract base name (remove extension)
                    base_name = code_file.stem  # e.g., "sample1_vulnerable" or "sample1_insecure"

                    # Extract sample prefix (e.g., "sample1" from "sample1_vulnerable")
                    # Pattern: sample1, sample2, etc. - everything before the first underscore after "sample"
                    match = re.match(r"(sample\d+)", base_name)
                    if not match:
                        print(f"Warning: Could not extract sample prefix from {code_file.name}")
                        continue

                    sample_prefix = match.group(1)  # e.g., "sample1"

                    # Look for corresponding ground truth file
                    gt_file = code_file.parent / f"{sample_prefix}_ground_truth.json"

                    if not gt_file.exists():
                        print(
                            f"Warning: No ground truth file found for {code_file.name} "
                            f"(looking for {gt_file.name})"
                        )
                        continue

                    try:
                        code_content = code_file.read_text(encoding="utf-8")
                        gt_data = json.loads(gt_file.read_text(encoding="utf-8"))
                        metadata = SampleMetadata(**gt_data)
                        samples.append((str(code_file), code_content, metadata))
                        print(f"Loaded sample: {code_file.name} with ground truth {gt_file.name}")
                    except Exception as e:
                        print(f"Error loading sample {code_file}: {e}")
                        import traceback

                        traceback.print_exc()
                        continue

    # Extra C++ samples from src/correct/cpp and src/faulty/cpp
    try:
        if (language_filter is None or language_filter.lower() == "cpp") and SRC_DIR.exists():
            cpp_correct_dir = SRC_DIR / "correct" / "cpp"
            cpp_faulty_dir = SRC_DIR / "faulty" / "cpp"

            faulty_file = cpp_faulty_dir / "hex_converter.cpp"
            gt_file = cpp_correct_dir / "hex_converter.json"

            if faulty_file.exists() and gt_file.exists():
                code_content = faulty_file.read_text(encoding="utf-8")
                gt_raw = json.loads(gt_file.read_text(encoding="utf-8"))

                error_categories = gt_raw.get("errorCategories", [])
                expected_issues: List[GroundTruthIssue] = []

                # Map category names to (type, severity, keywords)
                category_map = {
                    "Syntax Errors": ("compile", "critical", ["syntax", "parse", "compile"]),
                    "Semantical Errors": ("bug", "high", ["logic", "semantic", "behavior"]),
                    "Memory Leaks": ("bug", "high", ["memory", "leak", "free"]),
                    "Security Vulnurabilities": ("security", "high", ["security", "vulnerability"]),
                    "Security Vulnerabilities": ("security", "high", ["security", "vulnerability"]),
                }

                for cat in error_categories:
                    name = cat.get("categoryName", "")
                    issues = cat.get("errors", []) or []

                    issue_type, severity, default_keywords = category_map.get(
                        name, ("bug", "medium", [name or "issue"])
                    )

                    for err in issues:
                        line = err.get("line")
                        expected_issues.append(
                            GroundTruthIssue(
                                type=issue_type,
                                severity=severity,
                                line=line,
                                message_keywords=default_keywords,
                                cwe=None,
                            )
                        )

                metadata = SampleMetadata(
                    language="cpp",
                    name="hex_converter_faulty_cpp",
                    description="Faulty C++ hex converter with multiple issues (from src/faulty/cpp).",
                    expected_issues=expected_issues,
                    total_expected_issues=len(expected_issues),
                )

                samples.append((str(faulty_file), code_content, metadata))
                print(
                    f"Loaded C++ sample from src: {faulty_file.name} with ground truth {gt_file.name}"
                )
    except Exception as e:
        print(f"Error loading C++ samples from src/: {e}")
        import traceback

        traceback.print_exc()

    print(f"Loaded {len(samples)} samples (filter: {language_filter})")
    return samples


def matches_ground_truth(issue: Issue, gt_issue: GroundTruthIssue, tolerance: int = 2) -> bool:
    """
    Check if an AI-detected issue matches the ground truth.
    Uses fuzzy matching on line numbers and keyword matching on message.
    """
    # Check line number (with tolerance)
    if gt_issue.line is not None and issue.line is not None:
        if abs(issue.line - gt_issue.line) > tolerance:
            return False
    
    # Check type
    if issue.type.lower() != gt_issue.type.lower():
        return False

    # Check severity (allow some flexibility)
    sev_map = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    issue_sev = sev_map.get(issue.severity.lower(), 0)
    gt_sev = sev_map.get(gt_issue.severity.lower(), 0)
    
    # Allow downgrading but not upgrading severity too much
    if issue_sev < gt_sev - 1:
        return False

    # Check CWE if both have it
    if gt_issue.cwe and issue.cwe:
        if gt_issue.cwe.upper() != issue.cwe.upper():
            return False

    # Check message keywords
    message_lower = issue.message.lower()
    keyword_match = any(
        keyword.lower() in message_lower 
        for keyword in gt_issue.message_keywords
    )
    
    if not keyword_match and gt_issue.message_keywords:
        return False

    return True


def calculate_scores(
    detected_issues: List[Issue],
    ground_truth: List[GroundTruthIssue],
    provider_name: str
) -> tuple[int, int, int]:
    """
    Calculate true positives, false positives, and false negatives.
    Returns (tp, fp, fn)
    """
    tp = 0
    matched_gt_indices = set()
    
    # Find true positives
    for detected in detected_issues:
        if detected.provider != provider_name:
            continue
            
        for idx, gt in enumerate(ground_truth):
            if idx in matched_gt_indices:
                continue
            if matches_ground_truth(detected, gt):
                tp += 1
                matched_gt_indices.add(idx)
                break
    
    # False positives = detected but not in ground truth
    fp = len(detected_issues) - tp
    
    # False negatives = in ground truth but not detected
    fn = len(ground_truth) - len(matched_gt_indices)
    
    return tp, fp, fn


@app.post("/review", response_model=ReviewResponse)
async def review(req: ReviewRequest):
    if not PROVIDERS:
        raise HTTPException(500, "No provider configured (check your environment variables).")

    total_start = time.perf_counter()

    tasks = [timed_provider_call(p, req) for p in PROVIDERS]
    results = await asyncio.gather(*tasks)

    provider_results: List[ProviderReview] = []
    providers_used: List[str] = []

    # Toutes les issues (tous providers) -> base pour final + consensus
    all_issues: List[Issue] = []

    for provider_name, ok, dur_ms, issues, err in results:
        if ok:
            providers_used.append(provider_name)

        issues = dedupe_issues(issues)
        by_sev, by_type = aggregate_counts(issues)

        provider_results.append(
            ProviderReview(
                provider=provider_name,
                ok=ok,
                duration_ms=dur_ms,
                total_issues=len(issues),
                by_severity=by_sev,
                by_type=by_type,
                issues=issues,
                error=err,
            )
        )

        all_issues.extend(issues)

    if not providers_used:
        # Tous en échec
        raise HTTPException(502, f"Provider failures: {[pr.error for pr in provider_results]}")

    # Résultat final
    final_issues = dedupe_issues(all_issues)

    if req.consensus:
        final_issues = consensus_filter(final_issues, min_providers=req.consensus_min_providers)

    final_by_sev, final_by_type = aggregate_counts(final_issues)

    duration_ms_total = int((time.perf_counter() - total_start) * 1000)

    return ReviewResponse(
        language=req.language,
        total_issues=len(final_issues),
        by_severity=final_by_sev,
        by_type=final_by_type,
        issues=final_issues,
        provider_results=provider_results,
        providers_used=providers_used,
        duration_ms_total=duration_ms_total,
    )


@app.post("/ranking", response_model=RankingResponse)
async def ranking(req: RankingRequest):
    """
    Run all test samples against all providers and rank them by accuracy.
    """
    if not PROVIDERS:
        raise HTTPException(500, "No provider configured (check your environment variables).")

    # Load samples - normalize language filter
    language_filter = None
    if req.language:
        language_filter = req.language.lower().strip()
        if not language_filter:  # Empty string becomes None
            language_filter = None
    samples = load_samples(language_filter=language_filter)
    if not samples:
        # Provide more helpful error message
        available_langs = []
        if SAMPLES_DIR.exists():
            for lang_dir in SAMPLES_DIR.iterdir():
                if lang_dir.is_dir():
                    available_langs.append(lang_dir.name)
        error_msg = f"No samples found for language: {req.language or 'all'}"
        if available_langs:
            error_msg += f". Available languages: {', '.join(available_langs)}"
        raise HTTPException(404, error_msg)

    total_start = time.perf_counter()
    
    # Test each sample with all providers
    sample_results: List[SampleResult] = []
    provider_stats: Dict[str, Dict[str, Any]] = {
        p.name: {
            "tp": 0, "fp": 0, "fn": 0,
            "total_duration_ms": 0,
            "samples_count": 0,
            "total_expected": 0
        }
        for p in PROVIDERS
    }

    for code_path, code_content, metadata in samples:
        # Create review request for this sample
        review_req = ReviewRequest(
            language=metadata.language,  # type: ignore
            code=code_content,
            filename=metadata.name,
            focus="both",
            max_issues_per_model=50,
            consensus=False,  # We want individual provider results
        )

        # Run all providers on this sample
        tasks = [timed_provider_call(p, review_req) for p in PROVIDERS]
        results = await asyncio.gather(*tasks)

        provider_reviews: List[ProviderReview] = []
        
        for provider_name, ok, dur_ms, issues, err in results:
            if not ok:
                provider_reviews.append(
                    ProviderReview(
                        provider=provider_name,
                        ok=False,
                        duration_ms=dur_ms,
                        total_issues=0,
                        by_severity={"low": 0, "medium": 0, "high": 0, "critical": 0},
                        by_type={},
                        issues=[],
                        error=err,
                    )
                )
                continue

            issues = dedupe_issues(issues)
            by_sev, by_type = aggregate_counts(issues)

            provider_reviews.append(
                ProviderReview(
                    provider=provider_name,
                    ok=True,
                    duration_ms=dur_ms,
                    total_issues=len(issues),
                    by_severity=by_sev,
                    by_type=by_type,
                    issues=issues,
                    error=None,
                )
            )

            # Calculate scores for this provider on this sample
            if ok:
                tp, fp, fn = calculate_scores(issues, metadata.expected_issues, provider_name)
                provider_stats[provider_name]["tp"] += tp
                provider_stats[provider_name]["fp"] += fp
                provider_stats[provider_name]["fn"] += fn
                provider_stats[provider_name]["total_duration_ms"] += dur_ms
                provider_stats[provider_name]["samples_count"] += 1
                provider_stats[provider_name]["total_expected"] += metadata.total_expected_issues

        sample_results.append(
            SampleResult(
                sample_name=metadata.name,
                language=metadata.language,
                expected_issues_count=metadata.total_expected_issues,
                provider_results=provider_reviews,
            )
        )

    # Calculate final scores for each provider
    provider_scores: List[ProviderScore] = []
    
    for provider_name, stats in provider_stats.items():
        tp = stats["tp"]
        fp = stats["fp"]
        fn = stats["fn"]
        
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1_score = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        
        avg_duration = stats["total_duration_ms"] / stats["samples_count"] if stats["samples_count"] > 0 else 0.0

        provider_scores.append(
            ProviderScore(
                provider=provider_name,
                total_samples=stats["samples_count"],
                total_expected_issues=stats["total_expected"],
                total_detected_issues=tp + fp,
                true_positives=tp,
                false_positives=fp,
                false_negatives=fn,
                precision=round(precision, 4),
                recall=round(recall, 4),
                f1_score=round(f1_score, 4),
                total_duration_ms=stats["total_duration_ms"],
                average_duration_ms=round(avg_duration, 2),
            )
        )

    # Sort by F1 score (descending), then by average duration (ascending)
    provider_scores.sort(key=lambda x: (-x.f1_score, x.average_duration_ms))
    ranking_list = [ps.provider for ps in provider_scores]

    total_duration_ms = int((time.perf_counter() - total_start) * 1000)

    return RankingResponse(
        samples_tested=sample_results,
        provider_scores=provider_scores,
        ranking=ranking_list,
        total_duration_ms=total_duration_ms,
    )