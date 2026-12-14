/* SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
 * SPDX-License-Identifier: Apache-2.0
 * Adaptation of ESP-Claw lua_lvgl_core_widgets.c (label/button text and
 * alignment), lua_lvgl_methods.c (method names) at 9b23c15. The host owns
 * the LVGL thread. Events are queued by the session.
 */
#include "widgets.h"
#include "lauxlib.h"
#include <string.h>

#define OBJ_META "terminal.widget"
enum { MAX_WIDGETS = 32 };
typedef enum { SCREEN, LABEL, BUTTON, TEXTAREA } kind_t;
typedef struct {
    lv_obj_t *obj, *text;
    kind_t kind;
    int click;
} widget_t;

static struct {
    widget_t widgets[MAX_WIDGETS];
    unsigned count;
    bool initialized, loaded, expired;
    void (*keyboard)(lv_obj_t *, bool);
    void (*enqueue)(int);
    void (*on_delete)(void);
} ui;

static void deleted(lv_event_t *event)
{
    widget_t *w = lv_event_get_user_data(event);
    if (w->kind == TEXTAREA && ui.keyboard) ui.keyboard(w->obj, false);
    w->obj = NULL;
    w->text = NULL;
    ui.expired = true;
    ui.on_delete();
}

static void clicked(lv_event_t *event)
{
    widget_t *w = lv_event_get_user_data(event);
    if (!ui.expired && ui.loaded && w->click != LUA_NOREF) ui.enqueue(w->click);
}

static widget_t *check(lua_State *L)
{
    widget_t *w = *(widget_t **)luaL_checkudata(L, 1, OBJ_META);
    if (!w->obj || ui.expired) luaL_error(L, "expired widget");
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
static int init(lua_State *L) { ui.initialized = true; return ok(L); }
static int create_screen(lua_State *L)
{
    if (!ui.initialized || ui.count != 0) return luaL_error(L, "init first; one screen only");
    *(widget_t **)lua_newuserdatauv(L, sizeof(widget_t *), 0) = &ui.widgets[0];
    luaL_setmetatable(L, OBJ_META);
    ui.count = 1;
    return 1;
}
static int load_screen(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind != SCREEN) return luaL_error(L, "load requires a screen");
    lv_obj_remove_flag(w->obj, LV_OBJ_FLAG_HIDDEN);
    ui.loaded = true;
    return ok(L);
}

void widgets_keyboard(void (*keyboard)(lv_obj_t *, bool)) { ui.keyboard = keyboard; }
static void edit_text(lv_event_t *event)
{
    if (ui.loaded && !ui.expired && ui.keyboard) ui.keyboard(lv_event_get_target_obj(event), true);
}
static int focus(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind != TEXTAREA) return luaL_error(L, "expected textarea");
    bool show = lua_toboolean(L, 2);
    if (ui.keyboard && ui.loaded) ui.keyboard(w->obj, show);
    lua_pushboolean(L, ui.keyboard && ui.loaded);
    return 1;
}
static int get_text(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind != TEXTAREA) return luaL_error(L, "expected textarea");
    lua_pushstring(L, lv_textarea_get_text(w->obj));
    return 1;
}
static int make_widget(lua_State *L, kind_t kind)
{
    widget_t *parent = check(L);
    if (parent->kind != SCREEN || ui.count >= MAX_WIDGETS)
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
    widget_t *w = &ui.widgets[ui.count++];
    *(widget_t **)lua_newuserdatauv(L, sizeof(widget_t *), 0) = w;
    luaL_setmetatable(L, OBJ_META);
    w->kind = kind;
    w->click = LUA_NOREF;
    lv_obj_t *obj = kind == TEXTAREA ? lv_textarea_create(parent->obj) : kind == BUTTON ? lv_button_create(parent->obj) : lv_label_create(parent->obj);
    if (!obj) return luaL_error(L, "widget allocation failed");
    w->obj = obj;
    if (!lv_obj_add_event_cb(obj, deleted, LV_EVENT_DELETE, w))
        return luaL_error(L, "delete listener allocation failed");
    lv_obj_set_style_text_font(obj, lv_obj_get_style_text_font(parent->obj, LV_PART_MAIN), 0);
    lv_obj_set_pos(obj, xywh[0], xywh[1]);
    lv_obj_set_size(obj, xywh[2], xywh[3]);
    /* Adapted from ESP-Claw lua_lvgl_core_widgets.c:262-269. */
    if (kind == TEXTAREA) {
        lv_textarea_set_max_length(obj, 256);
        lv_textarea_set_text(obj, text);
        lv_obj_set_style_pad_all(obj, 12, 0);
        lv_obj_set_style_text_color(obj, lv_color_hex(0x72dfcc), LV_PART_CURSOR);
        lv_obj_set_style_border_color(obj, lv_color_hex(0x72dfcc), LV_PART_CURSOR);
        if (!lv_obj_add_event_cb(obj, edit_text, LV_EVENT_CLICKED, w))
            return luaL_error(L, "input listener allocation failed");
    } else if (kind == LABEL) {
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
static int textarea_new(lua_State *L) { return make_widget(L, TEXTAREA); }
static int label_new(lua_State *L) { return make_widget(L, LABEL); }
static int button_new(lua_State *L) { return make_widget(L, BUTTON); }
static int set_text(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind == TEXTAREA) { lv_textarea_set_text(w->obj, text_arg(L, 2)); return ok(L); }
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

static int set_style(lua_State *L)
{
    widget_t *w = check(L);
    luaL_checktype(L, 2, LUA_TTABLE);
    const char *keys[] = {"bg_color", "text_color", "bg_opa", "radius"};
    for (int i = 0; i < 4; ++i) {
        lua_getfield(L, 2, keys[i]);
        if (!lua_isnil(L, -1)) {
            lua_Integer v = luaL_checkinteger(L, -1);
            if (v < 0 || v > (i < 2 ? 0xffffff : 255)) return luaL_error(L, "style range");
            if (i == 0) lv_obj_set_style_bg_color(w->obj, lv_color_hex(v), 0);
            if (i == 1) lv_obj_set_style_text_color(w->text ? w->text : w->obj, lv_color_hex(v), 0);
            if (i == 2) lv_obj_set_style_bg_opa(w->obj, v, 0);
            if (i == 3) lv_obj_set_style_radius(w->obj, v, 0);
        }
        lua_pop(L, 1);
    }
    return ok(L);
}
static const luaL_Reg methods[] = {
    {"set_style", set_style}, {"get_text", get_text}, {"focus", focus},
    {"set_pos", set_pos}, {"set_size", set_size}, {"set_text", set_text},
    {"load", load_screen}, {"on", on}, {NULL, NULL}
};
static const luaL_Reg ui_api[] = {
    {"init", init}, {"create_screen", create_screen}, {"label", label_new},
    {"button", button_new}, {"textarea", textarea_new}, {NULL, NULL}
};
void widgets_register(lua_State *L)
{
    luaL_newmetatable(L, OBJ_META);
    luaL_newlib(L, methods); lua_setfield(L, -2, "__index");
    lua_pushboolean(L, 0); lua_setfield(L, -2, "__metatable"); lua_pop(L, 1);
    luaL_newlib(L, ui_api); lua_setfield(L, LUA_REGISTRYINDEX, "lvgl");
}
bool widgets_loaded(void) { return ui.loaded; }
void widgets_detach(void)
{
    if (ui.widgets[0].obj) lv_obj_delete(ui.widgets[0].obj);
    memset(&ui, 0, sizeof(ui));
}
bool widgets_attach(lv_obj_t *parent, void (*enqueue)(int), void (*on_delete)(void))
{
    ui.enqueue = enqueue;
    ui.on_delete = on_delete;
    lv_obj_t *root = lv_obj_create(parent);
    if (!root) return false;
    ui.widgets[0].obj = root;
    if (!lv_obj_add_event_cb(root, deleted, LV_EVENT_DELETE, &ui.widgets[0])) return false;
    lv_obj_remove_style_all(root);
    lv_obj_set_style_text_font(root, lv_obj_get_style_text_font(parent, LV_PART_MAIN), 0);
    lv_obj_set_size(root, lv_pct(100), lv_pct(100));
    lv_obj_remove_flag(root, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(root, LV_OBJ_FLAG_HIDDEN);
    return true;
}
