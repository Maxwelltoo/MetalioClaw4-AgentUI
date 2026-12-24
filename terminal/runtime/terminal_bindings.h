#ifndef METALIO_TERMINAL_BINDINGS_H
#define METALIO_TERMINAL_BINDINGS_H

#include <stdbool.h>
#include <stddef.h>
#include "lvgl.h"
#include "capabilities.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Copied on start. resize(NULL,n) allocates, resize(p,0) frees. A null
 * resize selects libc. A null reply disables requests. reply must be
 * nonblocking and return a string valid until the next call. */
typedef struct {
    void *(*resize)(void *, size_t);
    const char *(*reply)(unsigned sequence); // Legacy demo only
    const terminal_capability_t *capabilities; // Borrowed until stop
    size_t count;
    const char *const *actions; // Verified manifest actions, borrowed until stop
    size_t action_count;
    const terminal_remote_t *remote; // Optional, borrowed until stop
    bool inbox; // Only the trusted Inbox package may submit decisions.
    void (*keyboard)(lv_obj_t *textarea, bool show); // Local UI thread only
    const char *(*voice)(const char *action, const char *value, const char **text);
    const uint8_t *assets; // Borrowed until widgets_detach, owned by the selected package
    size_t assets_size;
    const uint32_t *palette; // bg, card, raised, text, muted, accent, ink, warning, danger, green
    void (*ring)(int mode);
    void (*button)(lv_obj_t *obj);
    bool (*keyboard_visible)(void);
    const lv_font_t *icon_font;
    const lv_font_t *(*font)(int index);
    bool (*foreground)(void); // False while locked or off screen
} terminal_host_t;

/* Single instance. Call all functions on the host LVGL thread, outside Lua
 * dispatch. The host owns parent, LVGL, tick handling, touch and the font.
 * start consumes UTF-8 Lua source synchronously. A second start is rejected
 * until stop. The screen is a child, never an LVGL display or native screen.
 * A Lua exit, callback failure or parent deletion schedules cleanup on the
 * LVGL timer. stop is idempotent and cancels pending work immediately.
 * Poll alive from the host to restore navigation after shutdown. The error
 * string is borrowed until the next start; normal exit leaves it empty.
 * For trusted scripts only. The limits do not constitute a sandbox. */
bool terminal_bindings_start(lv_obj_t *parent, const char *script, size_t len,
                             const terminal_host_t *host,
                             char *error, size_t error_size);
void terminal_bindings_stop(void);
/* Developer tap, outside physical input dispatch. */
bool terminal_bindings_tap_slider(lv_obj_t *slider, int x, int y);
bool terminal_bindings_alive(void);
const char *terminal_bindings_error(void);

#ifdef __cplusplus
}
#endif
#endif
