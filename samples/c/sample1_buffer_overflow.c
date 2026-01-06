#include <stdio.h>
#include <string.h>
#include <stdlib.h>

// Security issue: buffer overflow vulnerability
void unsafe_strcpy(char *input) {
    char buffer[10];
    strcpy(buffer, input);  // No bounds checking
}

// Bug: null pointer dereference
int dereference_null() {
    int *ptr = NULL;
    return *ptr;  // Segmentation fault
}

// Bug: memory leak
void memory_leak() {
    int *arr = malloc(100 * sizeof(int));
    // Missing free(arr)
    return;
}

// Security issue: format string vulnerability
void format_string_vuln(char *user_input) {
    printf(user_input);  // Should use printf("%s", user_input)
}

// Quality issue: unused variable
int unused_variable() {
    int unused = 42;
    return 10;
}
