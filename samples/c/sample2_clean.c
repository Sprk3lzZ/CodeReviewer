#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int add_numbers(int a, int b) {
    return a + b;
}

void safe_string_copy(char *dest, const char *src, size_t dest_size) {
    strncpy(dest, src, dest_size - 1);
    dest[dest_size - 1] = '\0';
}

int* allocate_array(int size) {
    int *arr = malloc(size * sizeof(int));
    if (arr == NULL) {
        return NULL;
    }
    return arr;
}

void cleanup_array(int *arr) {
    if (arr != NULL) {
        free(arr);
    }
}

// Clean C code example
int main() {
    int result = add_numbers(5, 10);
    printf("Result: %d\n", result);
    return 0;
}
