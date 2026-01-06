import os
import subprocess

def insecure_command_execution(user_input):
    # Security issue: command injection vulnerability
    os.system(f"echo {user_input}")

def sql_injection_example(username):
    # Security issue: SQL injection
    query = f"SELECT * FROM users WHERE name = '{username}'"
    return query

def hardcoded_password():
    # Security issue: hardcoded credentials
    password = "admin123"
    return password

def divide_by_zero():
    # Bug: potential division by zero
    x = 0
    y = 10 / x  # This will raise ZeroDivisionError
    return y

def unused_variable():
    # Quality issue: unused variable
    unused = "this is not used"
    result = 10
    return result

