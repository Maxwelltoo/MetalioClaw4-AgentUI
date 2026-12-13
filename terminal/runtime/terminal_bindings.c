/* SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
 * SPDX-License-Identifier: Apache-2.0
 * Adaptation of ESP-Claw lua_lvgl_core_widgets.c (label/button text and
 * alignment), lua_lvgl_methods.c (method names) at 9b23c15. The host owns
 * the LVGL thread. VM, event queue and embedded screen are implemented here.
 */
#include "terminal_bindings.h"
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define OBJ_META "terminal.widget"
enum { MAX_WIDGETS = 32, MAX_EVENTS = 8, VM_LIMIT = 128 * 1024 };
typedef enum { SCREEN, LABEL, BUTTON } kind_t;
typedef struct {
    lv_obj_t *obj, *text;
    kind_t kind;
    int click;
} widget_t;

typedef struct {
    terminal_host_t host;
    lua_State *L;
    lv_timer_t *timer;
    widget_t widgets[MAX_WIDGETS];
    unsigned count, head, queued, sequence;
    int events[MAX_EVENTS], request;
    uint32_t requested_at;
    bool initialized, loaded, exit_requested, closing;
    size_t used;
    const char *source;
    size_t length;
} session_t;
static session_t app;
static char last_error[192];

static void *default_resize(void *ptr, size_t size)
{
    if (!size) { free(ptr); return NULL; }
    return realloc(ptr, size);
}

static void *vm_alloc(void *ud, void *ptr, size_t old, size_t size)
{
    session_t *s = ud;
    if (!ptr) old = 0;
    if (!size) { s->host.resize(ptr, 0); s->used -= old; return NULL; }
    if (size > VM_LIMIT - (s->used - old)) return NULL;
    void *p = s->host.resize(ptr, size);
    if (p) s->used = s->used - old + size;
    return p;
}

static void limit(lua_State *L, lua_Debug *debug)
{
    (void)debug;
    luaL_error(L, "Lua instruction budget exceeded");
}

static void deleted(lv_event_t *event)
{
    widget_t *w = lv_event_get_user_data(event);
    w->obj = NULL;
    w->text = NULL;
    if (!app.closing) app.exit_requested = true;
}

static void clicked(lv_event_t *event)
{
    widget_t *w = lv_event_get_user_data(event);
    if (app.closing || app.exit_requested || !app.loaded || w->click == LUA_NOREF ||
        app.queued == MAX_EVENTS) return;
    app.events[(app.head + app.queued) % MAX_EVENTS] = w->click;
    ++app.queued;
}

static widget_t *check(lua_State *L)
{
    widget_t *w = *(widget_t **)luaL_checkudata(L, 1, OBJ_META);
    if (!w->obj || app.exit_requested || app.closing) luaL_error(L, "expired widget");
    return w;
}

static int32_t pixel(lua_State *L, int idx, bool dimension)
{
    lua_Integer v = luaL_checkinteger(L, idx);
    if (v < (dimension ? 1 : -4096) || v > 4096) luaL_error(L, "invalid coordinate");
    return (int32_t)v;
}

static const char *text_arg(lua_State *L, int idx)
{
    size_t n;
    const char *value = luaL_checklstring(L, idx, &n);
    if (n > 1024 || strlen(value) != n) luaL_error(L, "invalid text");
    return value;
}

static int ok(lua_State *L) { lua_pushboolean(L, 1); return 1; }
static int init(lua_State *L) { app.initialized = true; return ok(L); }
static int create_screen(lua_State *L)
{
    if (!app.initialized || app.count != 0) return luaL_error(L, "init first; one screen only");
    *(widget_t **)lua_newuserdatauv(L, sizeof(widget_t *), 0) = &app.widgets[0];
    luaL_setmetatable(L, OBJ_META);
    app.count = 1;
    return 1;
}
static int load_screen(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind != SCREEN) return luaL_error(L, "load requires a screen");
    lv_obj_remove_flag(w->obj, LV_OBJ_FLAG_HIDDEN);
    app.loaded = true;
    return ok(L);
}

static int make_widget(lua_State *L, kind_t kind)
{
    widget_t *parent = check(L);
    if (parent->kind != SCREEN || app.count >= MAX_WIDGETS)
        return luaL_error(L, "expected screen parent and available widget slot");
    if (lua_isnoneornil(L, 2)) { lua_settop(L, 1); lua_newtable(L); }
    luaL_checktype(L, 2, LUA_TTABLE);
    int32_t xywh[] = {0, 0, LV_SIZE_CONTENT, LV_SIZE_CONTENT};
    const char *keys[] = {"x", "y", "w", "h"};
    for (int i = 0; i < 4; i++) {
        lua_getfield(L, 2, keys[i]);
        if (!lua_isnil(L, -1)) xywh[i] = pixel(L, -1, i >= 2);
        lua_pop(L, 1);
    }
    lua_getfield(L, 2, "text");
    const char *text = lua_isnil(L, -1) ? "" : text_arg(L, -1);
    widget_t *w = &app.widgets[app.count++];
    *(widget_t **)lua_newuserdatauv(L, sizeof(widget_t *), 0) = w;
    luaL_setmetatable(L, OBJ_META);
    w->kind = kind;
    w->click = LUA_NOREF;
    lv_obj_t *obj = kind == BUTTON ? lv_button_create(parent->obj) : lv_label_create(parent->obj);
    if (!obj) return luaL_error(L, "widget allocation failed");
    w->obj = obj;
    if (!lv_obj_add_event_cb(obj, deleted, LV_EVENT_DELETE, w))
        return luaL_error(L, "delete listener allocation failed");
    lv_obj_set_style_text_font(obj, lv_obj_get_style_text_font(parent->obj, LV_PART_MAIN), 0);
    lv_obj_set_pos(obj, xywh[0], xywh[1]);
    lv_obj_set_size(obj, xywh[2], xywh[3]);
    /* Adapted from ESP-Claw lua_lvgl_core_widgets.c:262-269. */
    if (kind == LABEL) {
        lv_label_set_text(obj, text);
        w->text = obj;
    } else {
        lv_obj_t *label = lv_label_create(obj);
        if (!label) return luaL_error(L, "button label allocation failed");
        lv_label_set_text(label, text);
        lv_obj_align(label, LV_ALIGN_CENTER, 0, 0);
        w->text = label;
    }
    return 1;
}
static int label_new(lua_State *L) { return make_widget(L, LABEL); }
static int button_new(lua_State *L) { return make_widget(L, BUTTON); }
static int set_text(lua_State *L)
{
    widget_t *w = check(L);
    if (!w->text) return luaL_error(L, "expected text widget");
    lv_label_set_text(w->text, text_arg(L, 2));
    return ok(L);
}
static int set_pos(lua_State *L)
{
    widget_t *w = check(L);
    lv_obj_set_pos(w->obj, pixel(L, 2, false), pixel(L, 3, false));
    return ok(L);
}
static int set_size(lua_State *L)
{
    widget_t *w = check(L);
    lv_obj_set_size(w->obj, pixel(L, 2, true), pixel(L, 3, true));
    return ok(L);
}
static int on(lua_State *L)
{
    widget_t *w = check(L);
    if (strcmp(luaL_checkstring(L, 2), "clicked") || w->kind != BUTTON || w->click != LUA_NOREF)
        return luaL_error(L, "one clicked callback per button");
    luaL_checktype(L, 3, LUA_TFUNCTION);
    lua_pushvalue(L, 3);
    w->click = luaL_ref(L, LUA_REGISTRYINDEX);
    if (!lv_obj_add_event_cb(w->obj, clicked, LV_EVENT_CLICKED, w))
        return luaL_error(L, "click listener allocation failed");
    lua_pushinteger(L, w->click);
    return 1;
}

static int request(lua_State *L)
{
    luaL_checktype(L, 1, LUA_TFUNCTION);
    if (!app.host.reply || app.exit_requested || app.request != LUA_NOREF) { lua_pushboolean(L, 0); return 1; }
    lua_pushvalue(L, 1);
    app.request = luaL_ref(L, LUA_REGISTRYINDEX);
    app.requested_at = lv_tick_get();
    return ok(L);
}
static int request_exit(lua_State *L) { app.exit_requested = true; return ok(L); }
static const luaL_Reg methods[] = {
    {"set_pos", set_pos}, {"set_size", set_size}, {"set_text", set_text},
    {"load", load_screen}, {"on", on}, {NULL, NULL}
};
static const luaL_Reg ui_api[] = {
    {"init", init}, {"create_screen", create_screen}, {"label", label_new},
    {"button", button_new}, {NULL, NULL}
};
static const luaL_Reg terminal_api[] = {
    {"request", request}, {"exit", request_exit}, {NULL, NULL}
};
static int module(lua_State *L)
{
    const char *name = luaL_checkstring(L, 1);
    if (strcmp(name, "lvgl") && strcmp(name, "terminal")) return luaL_error(L, "unknown module");
    lua_getfield(L, LUA_REGISTRYINDEX, name);
    return 1;
}
static int boot(lua_State *L)
{
    /* Minimal base. Avoid loading IO, package, debug or arbitrary source loaders. */
    luaL_requiref(L, "_G", luaopen_base, 1);
    lua_pop(L, 1);
    const char *omit[] = {"dofile", "loadfile", "load", "pcall", "xpcall", "setmetatable", "collectgarbage", NULL};
    for (int i = 0; omit[i]; i++) { lua_pushnil(L); lua_setglobal(L, omit[i]); }
    luaL_newmetatable(L, OBJ_META);
    luaL_newlib(L, methods); lua_setfield(L, -2, "__index");
    lua_pushboolean(L, 0); lua_setfield(L, -2, "__metatable"); lua_pop(L, 1);
    luaL_newlib(L, ui_api); lua_setfield(L, LUA_REGISTRYINDEX, "lvgl");
    luaL_newlib(L, terminal_api); lua_setfield(L, LUA_REGISTRYINDEX, "terminal");
    lua_pushcfunction(L, module); lua_setglobal(L, "require");
    if (luaL_loadbufferx(L, app.source, app.length, "=terminal", "t") != LUA_OK) return lua_error(L);
    lua_call(L, 0, 0);
    if (!app.loaded && !app.exit_requested) return luaL_error(L, "missing screen:load()");
    return 0;
}

static int dispatch(lua_State *L)
{
    if (app.queued) {
        lua_rawgeti(L, LUA_REGISTRYINDEX, app.events[app.head]);
        app.head = (app.head + 1) % MAX_EVENTS;
        --app.queued;
        lua_call(L, 0, 0);
    }
    if (!app.exit_requested && app.request != LUA_NOREF && lv_tick_elaps(app.requested_at) >= 250) {
        lua_rawgeti(L, LUA_REGISTRYINDEX, app.request);
        luaL_unref(L, LUA_REGISTRYINDEX, app.request);
        app.request = LUA_NOREF;
        lua_pushstring(L, app.host.reply(app.sequence++));
        lua_call(L, 1, 0);
    }
    return 0;
}
static bool invoke(lua_CFunction fn)
{
    lua_State *L = app.L;
    lua_sethook(L, limit, LUA_MASKCOUNT, 50000);
    lua_pushcfunction(L, fn);
    int status = lua_pcall(L, 0, 0, 0);
    lua_sethook(L, NULL, 0, 0);
    if (status == LUA_OK) return true;
    const char *msg = lua_type(L, -1) == LUA_TSTRING ? lua_tostring(L, -1) : "Lua callback failed";
    snprintf(last_error, sizeof(last_error), "%s", msg);
    return false;
}
static void tick(lv_timer_t *timer)
{
    if (timer != app.timer || app.closing) return;
    if (!app.exit_requested && (app.queued || (app.request != LUA_NOREF && lv_tick_elaps(app.requested_at) >= 250))) {
        if (!invoke(dispatch)) app.exit_requested = true;
    }
    if (app.exit_requested) terminal_bindings_stop();
}
void terminal_bindings_stop(void)
{
    if (app.closing || !app.L) return;
    app.closing = true;
    if (app.timer) lv_timer_delete(app.timer);
    if (app.widgets[0].obj) lv_obj_delete(app.widgets[0].obj);
    lua_close(app.L);
    memset(&app, 0, sizeof(app));
}
bool terminal_bindings_alive(void) { return app.L && !app.closing && !app.exit_requested; }
const char *terminal_bindings_error(void) { return last_error; }

bool terminal_bindings_start(lv_obj_t *parent, const char *script, size_t len,
                             const terminal_host_t *host, char *error, size_t error_size)
{
    if (error && error_size) error[0] = 0;
    if (app.L) {
        if (error && error_size) snprintf(error, error_size, "session active");
        return false;
    }
    last_error[0] = 0;
    if (!parent || !script || !len || len > 65536) {
        snprintf(last_error, sizeof(last_error), "invalid parent or source length");
        goto fail;
    }
    app.host = host ? *host : (terminal_host_t){0};
    if (!app.host.resize) app.host.resize = default_resize;
    app.request = LUA_NOREF;
#if LUA_VERSION_NUM >= 505
    app.L = lua_newstate(vm_alloc, &app, luaL_makeseed(NULL));
#else
    app.L = lua_newstate(vm_alloc, &app);
#endif
    if (!app.L) goto oom;
    lv_obj_t *root = lv_obj_create(parent);
    if (!root) goto oom;
    app.widgets[0].obj = root;
    if (!lv_obj_add_event_cb(root, deleted, LV_EVENT_DELETE, &app.widgets[0])) goto oom;
    lv_obj_remove_style_all(root);
    lv_obj_set_style_text_font(root, lv_obj_get_style_text_font(parent, LV_PART_MAIN), 0);
    lv_obj_set_size(root, lv_pct(100), lv_pct(100));
    lv_obj_remove_flag(root, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(root, LV_OBJ_FLAG_HIDDEN);
    app.source = script; app.length = len;
    if (!invoke(boot)) goto fail;
    app.source = NULL;
    if (app.exit_requested) { terminal_bindings_stop(); return true; }
    app.timer = lv_timer_create(tick, 10, NULL);
    if (app.timer) return true;
oom:
    snprintf(last_error, sizeof(last_error), "Lua allocation failed");
fail:
    terminal_bindings_stop();
    if (error && error_size) snprintf(error, error_size, "%s", last_error);
    return false;
}
