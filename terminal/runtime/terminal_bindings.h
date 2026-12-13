#ifndef METALIO_TERMINAL_BINDINGS_H
#define METALIO_TERMINAL_BINDINGS_H

#include <stdbool.h>
#include <stddef.h>
#include "lvgl.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Single instance. Call all functions on the host LVGL thread, outside Lua
 * dispatch. The host owns parent, LVGL, tick handling, touch and the font.
 * start consumes UTF-8 Lua source synchronously. A second start is rejected
 * until stop. The screen is a child, never an LVGL display or native screen.
 * A Lua exit, callback failure or parent deletion schedules cleanup on the
 * LVGL timer. stop is idempotent and cancels pending work immediately.
 * Poll alive from the host to restore navigation after shutdown. The error
 * string is borrowed until the next start; normal exit leaves it empty.
 * For trusted M1 scripts only. The limits do not constitute a sandbox. */
bool terminal_bindings_start(lv_obj_t *parent, const char *script, size_t len,
                             char *error, size_t error_size);
void terminal_bindings_stop(void);
bool terminal_bindings_alive(void);
const char *terminal_bindings_error(void);

#ifdef __cplusplus
}
#endif
#endif
