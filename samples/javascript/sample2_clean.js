function calculateSum(a, b) {
    return a + b;
}

function safeEscapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function getUserData(userId) {
    const users = {
        1: { name: 'Alice', age: 30 },
        2: { name: 'Bob', age: 25 }
    };
    return users[userId] || null;
}

// Clean JavaScript code
const result = calculateSum(5, 10);
console.log(result);

