#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

/* MA2 is a private image section, not a filesystem. All wire integers are bytes
 * except little-endian run stream lengths. No aligned loads from the package. */
enum { APP_ASSET_LIMIT = 12288, APP_ASSET_NAME = 24, APP_ASSET_SIDE = 192 };
typedef struct {
    const uint8_t *palette, *runs;
    unsigned width, height, colors, length;
} app_icon_t;

/* Validate before every decode, including native hosts without a catalog. */
static inline bool app_icon_runs(const app_icon_t *icon, uint8_t *dst)
{
    unsigned left = icon->width * icon->height;
    for (unsigned i = 0; i < icon->length;) {
        unsigned code = icon->runs[i++], index = code & 15, count = 1 + (code >> 4);
        if (count == 16) {
            if (i >= icon->length) return false;
            count += icon->runs[i++];
        }
        if (index >= icon->colors || count > left) return false;
        left -= count;
        if (dst) for (unsigned n = 0; n < count; ++n, dst += 4)
            memcpy(dst, icon->palette + index*4, 4);
    }
    return left == 0;
}

/* Pass NULL, NULL to validate an entire section before committing it to NVS. */
static inline bool app_assets_find(const uint8_t *p, size_t size, const char *name, app_icon_t *out)
{
    if (!p || size < 4 || size > APP_ASSET_LIMIT || memcmp(p,"MA2",3) || !p[3] || p[3] > 16) return false;
    unsigned count = p[3];
    p += 4; size -= 4;
    char previous[APP_ASSET_NAME+1] = {0};
    bool found = false;
    for (unsigned i = 0; i < count; ++i) {
        if (size < 6) return false;
        unsigned n = p[0], width = p[1], height = p[2], colors = p[3], length = p[4] + 256U*p[5];
        p += 6; size -= 6;
        unsigned bytes = n + 4*colors + length;
        if (n < 1 || n > APP_ASSET_NAME || width < 1 || width > APP_ASSET_SIDE ||
            height < 1 || height > APP_ASSET_SIDE || !colors || colors > 16 || bytes > size) return false;
        for (unsigned j = 0; j < n; ++j) {
            uint8_t ch = p[j];
            if (ch >= 'a' && ch <= 'z') continue;
            if (!j || (!(ch >= '0' && ch <= '9') && ch != '_' && ch != '-')) return false;
        }
        char current[APP_ASSET_NAME+1];
        memcpy(current,p,n); current[n] = 0;
        if (strcmp(previous,current) >= 0) return false;
        memcpy(previous,current,n+1);
        app_icon_t icon = {p+n,p+n+4*colors,width,height,colors,length};
        if (!app_icon_runs(&icon,NULL)) return false;
        if (out && name && !strcmp(name,current)) { *out = icon; found = true; }
        p += bytes; size -= bytes;
    }
    return size == 0 && (!name || found);
}
