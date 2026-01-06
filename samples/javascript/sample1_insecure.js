// Security vulnerabilities in JavaScript

function evalUserInput(userInput) {
    // Security issue: eval injection
    return eval(userInput);
}

function xssVulnerability(userInput) {
    // Security issue: XSS vulnerability
    document.getElementById('content').innerHTML = userInput;
}

function sqlInjectionJS(username) {
    // Security issue: SQL injection
    const query = `SELECT * FROM users WHERE name = '${username}'`;
    return query;
}

function undefinedVariable() {
    // Bug: undefined variable access
    return someUndefinedVariable + 10;
}

function infiniteLoop() {
    // Bug: potential infinite loop
    while (true) {
        console.log("loop");
    }
}

