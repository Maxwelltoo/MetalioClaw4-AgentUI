#pragma once
#include <stddef.h>
#include <stdint.h>

// A snapshot is a bounded set of integer or boolean values. Keys and error
// strings must have static lifetime. No blocking I/O or callbacks into Lua.
typedef enum { TERMINAL_INTEGER, TERMINAL_BOOLEAN } terminal_type_t;
typedef struct {
    const char *key;
    int64_t value;
    terminal_type_t type;
} terminal_field_t;
typedef struct {
    terminal_field_t fields[8];
    size_t count;
} terminal_snapshot_t;
typedef struct {
    const char *name;
    const char *(*read)(terminal_snapshot_t *out); // NULL on success
} terminal_capability_t;
