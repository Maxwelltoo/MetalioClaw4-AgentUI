#pragma once
#include "cJSON.h"
#include <string.h>
#include <math.h>
#include <stdbool.h>

// Bound parser recursion before calling cJSON, including on malformed frames.
static inline bool terminal_valid_node(const cJSON *v, unsigned depth, unsigned *left) {
    if (!v || depth > 6 || !*left) return false;
    --*left;
    if (cJSON_IsString(v)) return strlen(v->valuestring) <= 512;
    if (cJSON_IsNumber(v)) return isfinite(v->valuedouble) && fabs(v->valuedouble) <= 1e12;
    if (cJSON_IsBool(v)) return true;
    const bool array = cJSON_IsArray(v);
    if (!array && !cJSON_IsObject(v)) return false;
    unsigned n = 0;
    for (const cJSON *c = v->child; c; c = c->next) {
        if (array && ++n > 32) return false;
        if (!array && (!c->string || strlen(c->string)>48)) return false;
        if (!terminal_valid_node(c, depth+1, left)) return false;
    }
    return true;
}
static inline cJSON *terminal_parse_object(const char *s, size_t n) {
    if (!s || !n || n > 3072 || memchr(s,0,n)) return NULL;
    bool quoted = false;
    unsigned depth = 0, left = 160;
    for (size_t i=0; i<n; ++i) {
        if (quoted && s[i]=='\\') {
            if (n-i>=6 && !memcmp(s+i,"\\u0000",6)) return NULL;
            ++i;
        } else if (s[i]=='"') quoted = !quoted;
        else if (!quoted && (s[i]=='[' || s[i]=='{')) { if (++depth>6) return NULL; }
        else if (!quoted && (s[i]==']' || s[i]=='}')) { if (!depth) return NULL; --depth; }
    }
    if (quoted || depth) return NULL;
    const char *end = NULL;
    cJSON *v = cJSON_ParseWithLengthOpts(s,n,&end,false);
    if (end == s+n && cJSON_IsObject(v) && terminal_valid_node(v,1,&left)) return v;
    cJSON_Delete(v);
    return NULL;
}
