def add_numbers(a, b):
    """Add two numbers together."""
    return a + b

def multiply_numbers(a, b):
    """Multiply two numbers."""
    if b == 0:
        return 0
    return a * b

def greet_user(name):
    """Greet a user with their name."""
    return f"Hello, {name}!"

# This is clean code with no issues
result = add_numbers(5, 10)
print(result)

