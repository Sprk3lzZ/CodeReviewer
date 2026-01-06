# CodeReviewer - Multi-LLM Code Analysis Tool

A powerful web application that uses multiple AI models (OpenAI, Google Gemini, and Anthropic Claude) to analyze code for security vulnerabilities, bugs, and quality issues. The tool provides consensus-based analysis by comparing results from multiple providers.

## Features

- **Multi-Provider Analysis**: Analyzes code using OpenAI, Google Gemini, and Anthropic Claude simultaneously
- **Consensus Filtering**: Only reports issues detected by multiple providers to reduce false positives
- **Security & Quality Focus**: Can focus on security vulnerabilities, code quality, or both
- **Multiple Language Support**: Python, JavaScript, TypeScript, C, and C++
- **Model Ranking**: Benchmark and rank AI models based on accuracy using test samples
- **Modern Web Interface**: Beautiful, responsive web UI for code analysis

## Prerequisites

- Python 3.8 to 3.13 (Python 3.14+ may have compatibility issues with pydantic-core)
- API keys for at least one of the following providers:
  - OpenAI API key
  - Google Gemini API key (or Google API key)
  - Anthropic Claude API key

## Installation

1. **Clone the repository** (if applicable) or navigate to the project directory:
   ```bash
   cd CodeReviewer
   ```

2. **Create a virtual environment** (recommended):
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```
   
   **Note**: If you have multiple Python versions installed, you can specify the version:
   ```bash
   python3.13 -m venv venv  # Use Python 3.13 specifically
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

## Configuration

1. **Create a `.env` file** in the project root directory:
   ```bash
   touch .env
   ```

2. **Add your API keys** to the `.env` file:
   ```env
   # At least one provider is required
   OPENAI_API_KEY=your_openai_api_key_here
   OPENAI_MODEL=gpt-4.1-mini  # Optional, defaults to gpt-4.1-mini
   
   GEMINI_API_KEY=your_gemini_api_key_here
   # OR use GOOGLE_API_KEY instead
   GEMINI_MODEL=gemini-2.5-flash  # Optional, defaults to gemini-2.5-flash
   
   ANTHROPIC_API_KEY=your_anthropic_api_key_here
   CLAUDE_MODEL=claude-sonnet-4-5-20250929  # Optional, defaults to claude-sonnet-4-5-20250929
   ```

   **Note**: You need at least one API key configured. The application will use all available providers.

## Running the Application

1. **Start the FastAPI server**:
   ```bash
   uvicorn main:app --reload
   ```

   Or with custom host and port:
   ```bash
   uvicorn main:app --host 0.0.0.0 --port 8000 --reload
   ```

2. **Access the web interface**:
   Open your browser and navigate to:
   ```
   http://localhost:8000
   ```

3. **Access the API documentation**:
   - Swagger UI: `http://localhost:8000/docs`
   - ReDoc: `http://localhost:8000/redoc`

## Screenshots

### Main Interface
![Main Interface](screenshots/1.png)

### Analysis Results
![Analysis Results](screenshots/2.png)

### Model Ranking
![Model Ranking](screenshots/3.png)

## Usage

### Web Interface

1. **Select a programming language** from the dropdown (Python, JavaScript, TypeScript, C, or C++)

2. **Choose a focus**:
   - **Both**: Security vulnerabilities and code quality issues
   - **Security**: Only security-related issues
   - **Quality**: Code quality, bugs, and maintainability issues

3. **Paste your code** into the text area

4. **Click "Analyze Code"** to start the analysis

5. **View results**: The interface displays:
   - Summary statistics (total issues, providers used, duration)
   - Individual provider results with detailed issue breakdowns
   - Issue details including severity, line numbers, CWE codes, and fix suggestions

### Model Ranking

The web interface includes a "Model Ranking" section that allows you to:

1. **Select a language filter** (optional) to test only specific language samples
2. **Click "Run Model Ranking"** to benchmark all available providers
3. **View ranking results** showing:
   - F1 scores, precision, and recall for each provider
   - True positives, false positives, and false negatives
   - Average response times
   - Detailed results for each test sample

### API Endpoints

#### Health Check
```bash
GET /health
```
Returns the status of the application and available providers.

#### Code Review
```bash
POST /review
Content-Type: application/json

{
  "language": "python",
  "code": "your code here",
  "filename": "example.py",  # Optional
  "focus": "both",  # "security", "quality", or "both"
  "max_issues_per_model": 25,
  "consensus": true,
  "consensus_min_providers": 2
}
```

#### Model Ranking
```bash
POST /ranking
Content-Type: application/json

{
  "language": "python"  # Optional, null for all languages
}
```

## Project Structure

```
CodeReviewer/
├── main.py                 # FastAPI application and API logic
├── requirements.txt        # Python dependencies
├── .env                   # Environment variables (create this)
├── website/
│   └── index.html         # Web interface
└── samples/               # Test samples for benchmarking
    ├── python/
    ├── javascript/
    └── c/
```

## Supported Languages

- **Python** (`.py`)
- **JavaScript** (`.js`)
- **TypeScript** (`.ts`)
- **C** (`.c`)
- **C++** (`.cpp`, `.cc`, `.cxx`)

## Issue Types

The tool detects various types of issues:

- **compile**: Compilation/syntax/typing errors
- **bug**: Logical bugs and runtime errors
- **security**: Security vulnerabilities (with CWE codes)
- **style**: Code style issues
- **performance**: Performance problems
- **maintainability**: Maintainability concerns
- **other**: Other issues

## Severity Levels

- **critical**: Critical issues that must be fixed
- **high**: High priority issues
- **medium**: Medium priority issues
- **low**: Low priority issues

## Troubleshooting

### No providers available
- Ensure at least one API key is set in your `.env` file
- Check that the API keys are valid and have sufficient credits
- Verify the `.env` file is in the project root directory

### Server won't start
- Make sure all dependencies are installed: `pip install -r requirements.txt`
- Check that port 8000 (or your chosen port) is not already in use
- Verify Python version is 3.8 to 3.13: `python --version`

### Python version compatibility issues

If you're using Python 3.14 or newer and encounter build errors with `pydantic-core`:

**Error**: `error: the configured Python interpreter version (3.14) is newer than PyO3's maximum supported version (3.13)`

**Solutions**:

1. **Recommended**: Use Python 3.13 or earlier:
   ```bash
   # Check available Python versions
   python3.13 --version
   
   # Create venv with specific Python version
   python3.13 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Workaround** (if you must use Python 3.14+):
   ```bash
   export PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1
   pip install -r requirements.txt
   ```
   Note: This uses the stable ABI and may have compatibility limitations.

### API errors
- Check the `/health` endpoint to see which providers are available
- Review the API documentation at `/docs` for endpoint details
- Check server logs for detailed error messages

## Development

To run in development mode with auto-reload:
```bash
uvicorn main:app --reload
```

The `--reload` flag automatically restarts the server when code changes are detected.

## License

Copyright © 2025 Yanis Zeghiche

## Contributing

Contributions are welcome! Please feel free to submit issues or pull requests.

