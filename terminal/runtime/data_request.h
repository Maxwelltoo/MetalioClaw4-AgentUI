#pragma once
#include <stddef.h>
#include <string.h>

// op5 uses the original bare slug for a snapshot. Queries include a NUL separator
// that is forbidden in legacy names. The outer frame carries the exact byte count.
static inline size_t terminal_data_request(char out[128], const char *slug, const char *json, size_t size) {
    size_t n = strlen(slug);
    if (!n || n > 31 || size > 96 || (size && !json)) return 0;
    memcpy(out, slug, n);
    if (!size) return n;
    out[n++] = 0;
    memcpy(out+n, json, size);
    return n+size;
}
