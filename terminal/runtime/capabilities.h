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
    char text[129]; // Optional NUL-terminated UTF-8 result
    const struct cJSON *object; // Owned by asynchronous job until release.
} terminal_snapshot_t;
// begin must copy text before returning. A missing argument is NULL, 0.
typedef struct {
    bool (*subscribe)(const char *name, bool enabled);
    void *(*begin)(const char *name, const char *text, size_t len);
    bool (*poll)(void *job, terminal_snapshot_t *out, const char **error);
    void (*release)(void *job);
} terminal_remote_t;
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
