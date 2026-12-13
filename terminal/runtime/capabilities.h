#pragma once
#include <stdbool.h>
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
    terminal_field_t fields[12];
    size_t count;
} terminal_snapshot_t;
// UI-thread hooks. begin returns a job owned by this session, or NULL if busy.
// poll copies the completed result. release must never wait for the worker.
typedef struct {
    void *(*begin)(void);
    bool (*poll)(void *job, terminal_snapshot_t *out, const char **error);
    void (*release)(void *job);
} terminal_async_t;
typedef struct {
    const char *name;
    const char *(*read)(terminal_snapshot_t *out); // NULL on success
    const terminal_async_t *async_ops; // optional alternative to read
} terminal_capability_t;
