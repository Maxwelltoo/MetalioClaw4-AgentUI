/* SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
 * SPDX-License-Identifier: Apache-2.0
 * Adaptation of ESP-Claw lua_lvgl_core_widgets.c (label/button text and
 * alignment), lua_lvgl_methods.c (method names) at 9b23c15. The host owns
 * the LVGL thread. Events are queued by the session.
 */
#include "widgets.h"
#include "terminal_bindings.h"
#include "lauxlib.h"
#include <string.h>
#include <stdlib.h>
#include "app_assets.h"
#ifdef ESP_PLATFORM
#include "esp_heap_caps.h"
#endif

extern const uint8_t *terminal_assets(size_t *size);
extern void terminal_style_button(lv_obj_t *obj);
extern const lv_font_t *terminal_icon_font(void);
extern const lv_font_t *terminal_font(int index);

#define OBJ_META "terminal.widget"
enum { MAX_WIDGETS = 160 };
typedef enum { SCREEN, LABEL, BUTTON, TEXTAREA, CONTAINER, IMAGE, BAR, ARC, SLIDER, SWITCH } kind_t;
typedef struct {
    lv_obj_t *obj, *text;
    kind_t kind;
    int click, preview;
    uint8_t initial;
    bool tracking, vertical;
    lv_point_t press;
    bool icon;
    const char *icon_name;  /* Static token, never a borrowed Lua string. */
    const lv_font_t *plain_font;
    lv_image_dsc_t *image;
    const uint8_t *runs;
} widget_t;

static struct {
    widget_t *widgets;
    unsigned count;
    size_t image_bytes;
    bool initialized, loaded, expired;
    int left, right;
    void (*keyboard)(lv_obj_t *, bool);
    widget_enqueue_t enqueue;
    void (*on_delete)(void);
} ui;

static void release_image(widget_t *w)
{
    if (!w->image) return;
    lv_image_cache_drop(w->image);
    lv_image_header_cache_drop(w->image);
    ui.image_bytes -= w->image->data_size;
    free(w->image);
    w->image = NULL;
    w->runs = NULL;
}

static void deleted(lv_event_t *event)
{
    widget_t *w = lv_event_get_user_data(event);
    if (w->kind == TEXTAREA && ui.keyboard) ui.keyboard(w->obj, false);
    release_image(w);
    w->obj = NULL;
    w->text = NULL;
    ui.expired = true;
    ui.on_delete();
}

static void clicked(lv_event_t *event)
{
    widget_t *w = lv_event_get_user_data(event);
    if (!ui.expired && ui.loaded && w->click != LUA_NOREF) ui.enqueue(w->click, UI_SIGNAL, 0);
}

static void swipe(lv_event_t *e)
{
    lv_indev_t *dev = lv_event_get_indev(e);
    if (!dev || ui.expired || !ui.loaded) return;
    lv_dir_t dir = lv_indev_get_gesture_dir(dev);
    int ref = dir == LV_DIR_LEFT ? ui.left : dir == LV_DIR_RIGHT ? ui.right : 0;
    if (ref) {
        lv_indev_wait_release(dev);
        ui.enqueue(ref, UI_SIGNAL, 0);
    }
}
static void scrolled(lv_event_t *e)
{
    widget_t *w = lv_event_get_user_data(e);
    if (!ui.expired && ui.loaded) ui.enqueue(-w->click, UI_SIGNAL, 0);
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
    if (v < (dimension ? 1 : -1048576) || v > 1048576) luaL_error(L, "invalid coordinate");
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
static void caption(widget_t *w, const char *text)
{
    /* The board's FontAwesome subset and LVGL have different arrow codepoints. */
    static const struct { const char *name, *board, *symbol, *fallback; uint32_t code, alt; } icons[] = {
        {"@back", "\xef\x81\xa0", LV_SYMBOL_LEFT, "<", 0xf060, 0xf053},
        {"@mic", "\xef\x84\xb0", LV_SYMBOL_AUDIO, "听写", 0xf130, 0xf001},
        {"@send", "\xef\x81\xa2", LV_SYMBOL_UP, "发送", 0xf062, 0xf077},
        {"@list", LV_SYMBOL_LIST, LV_SYMBOL_LIST, "列表", 0xf00b, 0xf00b},
        {"@stop", LV_SYMBOL_STOP, LV_SYMBOL_STOP, "停止", 0xf04d, 0xf04d},
        {"@down", "\xef\x84\x87", LV_SYMBOL_DOWN, "收起", 0xf107, 0xf078},
        {"@play", LV_SYMBOL_PLAY, LV_SYMBOL_PLAY, "朗读", 0xf04b, 0xf04b},
        {"@plus", LV_SYMBOL_PLUS, LV_SYMBOL_PLUS, "+", 0xf067, 0xf067},
        {"@tool", "\xef\x80\x93", LV_SYMBOL_SETTINGS, "工具", 0xf013, 0xf013},
        {"@check", "\xef\x80\x8c", LV_SYMBOL_OK, "完成", 0xf00c, 0xf00c},
        {"@latest", "\xef\x84\x83", LV_SYMBOL_DOWN, "最新", 0xf103, 0xf078},
        {"@prev", "\xef\x84\x84", LV_SYMBOL_LEFT, "<", 0xf104, 0xf053},
        {"@next", "\xef\x84\x85", LV_SYMBOL_RIGHT, ">", 0xf105, 0xf054},
        {"@keyboard", LV_SYMBOL_KEYBOARD, LV_SYMBOL_KEYBOARD, "键盘", 0xf11c, 0xf11c},
        {"@wake", "\xef\x80\xa5", LV_SYMBOL_BELL, "唤醒", 0xf025, 0xf0f3},
        {"@wakeoff", "\xef\x84\xb1", LV_SYMBOL_MUTE, "关闭", 0xf131, 0xf026},
        {"@cancel", LV_SYMBOL_CLOSE, LV_SYMBOL_CLOSE, "取消", 0xf00d, 0xf00d},
        {"@trash", "\xef\x87\xb8", LV_SYMBOL_TRASH, "清空", 0xf1f8, 0xf2ed},
        {"@edit", "\xef\x81\x84", LV_SYMBOL_EDIT, "编辑", 0xf044, 0xf304},
        {"@retry", LV_SYMBOL_REFRESH, LV_SYMBOL_REFRESH, "重试", 0xf021, 0xf021},
        {"@upload", "\xef\x83\xae", LV_SYMBOL_UPLOAD, "上传", 0xf0ee, 0xf093},
        {"@speaker", LV_SYMBOL_VOLUME_MAX, LV_SYMBOL_VOLUME_MAX, "朗读", 0xf028, 0xf028},
    };
    const lv_font_t *font = w->plain_font;
    w->icon_name = NULL;
    if (w->icon && *text == '@') for (unsigned i=0; i<sizeof(icons)/sizeof(icons[0]); ++i) {
        if (strcmp(text, icons[i].name)) continue;
        w->icon_name = icons[i].name;
        const lv_font_t *icon_font = terminal_icon_font();
        lv_font_glyph_dsc_t glyph = {0};
        if (icon_font && lv_font_get_glyph_dsc(icon_font, &glyph, icons[i].code, 0) && !glyph.is_placeholder) {
            text = icons[i].board;
            font = icon_font;
        } else if (lv_font_get_glyph_dsc(LV_FONT_DEFAULT, &glyph, icons[i].alt, 0) && !glyph.is_placeholder) {
            text = icons[i].symbol;
            font = LV_FONT_DEFAULT;
        } else text = icons[i].fallback;
        break;
    }
    /* The board has a keyboard only in Montserrat 14. Scale its centered
       button caption, then restore normal size when a button is reused. */
    if (w->kind == BUTTON) {
        bool keyboard = font == LV_FONT_DEFAULT && font->line_height < 24 &&
                        w->icon_name && !strcmp(w->icon_name, "@keyboard");
        int32_t scale = keyboard ? LV_SCALE_NONE * 2 : LV_SCALE_NONE;
        if (lv_obj_get_style_transform_scale_x(w->text, 0) != scale) {
            lv_obj_set_style_transform_pivot_x(w->text, lv_pct(50), 0);
            lv_obj_set_style_transform_pivot_y(w->text, lv_pct(50), 0);
            lv_obj_set_style_transform_scale(w->text, scale, 0);
        }
    }
    if (font != lv_obj_get_style_text_font(w->text, LV_PART_MAIN)) lv_obj_set_style_text_font(w->text, font, 0);
    if (strcmp(lv_label_get_text(w->text), text)) lv_label_set_text(w->text, text);
}

static void image_source(lua_State *L, widget_t *w, const char *name)
{
    size_t size = 0;
    const uint8_t *section = terminal_assets(&size);
    app_icon_t icon = {0};
    if (!app_assets_find(section, size, name, &icon)) luaL_error(L, "missing or invalid app image");
    if (icon.runs == w->runs) return;
    size_t bytes = icon.width * icon.height * 4;
    size_t old = w->image ? w->image->data_size : 0;
    if (ui.image_bytes - old + bytes > 288 * 1024) luaL_error(L, "image budget exceeded");
#ifdef ESP_PLATFORM
    lv_image_dsc_t *image = heap_caps_malloc(sizeof(*image)+bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
#else
    lv_image_dsc_t *image = malloc(sizeof(*image)+bytes);
#endif
    if (!image) luaL_error(L, "image allocation failed");
    uint8_t *data = (uint8_t *)(image + 1);
    if (!app_icon_runs(&icon, data)) { free(image); luaL_error(L, "invalid image data"); }
    *image = (lv_image_dsc_t){
        .header = {.magic=LV_IMAGE_HEADER_MAGIC, .cf=LV_COLOR_FORMAT_ARGB8888,
                   .w=icon.width, .h=icon.height, .stride=icon.width*4},
        .data_size=bytes, .data=data,
    };
    lv_image_set_src(w->obj, image);
    if (lv_image_get_src(w->obj) != image) { free(image); luaL_error(L, "image source failed"); }
    release_image(w);
    w->image = image;
    w->runs = icon.runs;
    ui.image_bytes += bytes;
}

static int set_src(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind != IMAGE) return luaL_error(L,"expected image");
    image_source(L, w, text_arg(L,2));
    return ok(L);
}
static int progress(lua_State *L, int index)
{
    lua_Integer value = luaL_checkinteger(L,index);
    if (value < 0 || value > 100) return luaL_error(L,"expected progress 0..100");
    return (int)value;
}
static int control_value(lua_State *L, kind_t kind, int pos)
{
    if (kind == SWITCH) {
        luaL_checktype(L, pos, LUA_TBOOLEAN);
        return lua_toboolean(L, pos);
    }
    if (!lua_isinteger(L, pos)) return luaL_error(L, "expected integer progress");
    return progress(L, pos);
}

static int set_value(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind==SLIDER || w->kind==SWITCH) {
        int value=control_value(L,w->kind,2);
        if (w->tracking) { lua_pushboolean(L,0); return 1; }
        if (w->kind==SLIDER) lv_slider_set_value(w->obj,value,LV_ANIM_OFF);
        else if (value) lv_obj_add_state(w->obj,LV_STATE_CHECKED);
        else lv_obj_remove_state(w->obj,LV_STATE_CHECKED);
        return ok(L);
    }
    if (w->kind == ARC) { lv_arc_set_value(w->obj,progress(L,2)); return ok(L); }
    if (w->kind != BAR) return luaL_error(L,"expected bar");
    lv_bar_set_value(w->obj, progress(L,2), LV_ANIM_OFF);
    return ok(L);
}
/* LVGL updates the knob before its pointer driver picks the scroll target.
 * Give a mostly vertical first sample to the viewport, even if dx alone
 * crosses the slider threshold. Once dragging, the slider owns the press. */
static void scroll_control(lv_event_t *event)
{
    widget_t *w=lv_event_get_user_data(event);
    lv_event_code_t code=lv_event_get_code(event);
    if (code!=LV_EVENT_PRESSED && code!=LV_EVENT_PRESSING && code!=LV_EVENT_RELEASED) return;
    lv_indev_t *dev=lv_event_get_indev(event);
    if (!dev || lv_indev_get_type(dev)!=LV_INDEV_TYPE_POINTER) return;
    if (code==LV_EVENT_PRESSED) {
        lv_indev_get_point(dev,&w->press);
        w->vertical=false;
        return;
    }
    if (w->kind==SLIDER && lv_slider_is_dragged(w->obj)) return;
    lv_point_t point;
    lv_indev_get_point(dev,&point);
    int dy=abs(point.y-w->press.y);
    if (lv_indev_get_scroll_obj(dev) || (dy>=10 && dy>abs(point.x-w->press.x))) w->vertical=true;
    if (w->vertical && code==LV_EVENT_PRESSING) lv_event_stop_processing(event);
}

static void control_event(lv_event_t *event)
{
    widget_t *w=lv_event_get_user_data(event);
    if (ui.expired || !ui.loaded || !w->obj) return;
    lv_event_code_t code=lv_event_get_code(event);
    if (w->kind==SWITCH) {
        if (code==LV_EVENT_PRESSED) w->initial=lv_obj_has_state(w->obj,LV_STATE_CHECKED);
        if (code==LV_EVENT_VALUE_CHANGED && w->vertical) {
            lv_obj_set_state(w->obj,LV_STATE_CHECKED,w->initial);
            return;
        }
        if (code==LV_EVENT_RELEASED || code==LV_EVENT_PRESS_LOST) w->vertical=false;
        if (code==LV_EVENT_VALUE_CHANGED && w->click!=LUA_NOREF)
            ui.enqueue(w->click,UI_BOOLEAN,lv_obj_has_state(w->obj,LV_STATE_CHECKED));
        return;
    }
    if (code==LV_EVENT_PRESSED) {
        w->tracking=true;
        w->initial=(uint8_t)lv_slider_get_value(w->obj);
    } else if (w->tracking && !w->vertical && code==LV_EVENT_VALUE_CHANGED && w->preview!=LUA_NOREF) {
        ui.enqueue(-w->preview,UI_NUMBER,lv_slider_get_value(w->obj));
    } else if (w->tracking && (code==LV_EVENT_RELEASED || code==LV_EVENT_PRESS_LOST)) {
        w->tracking=false;
        int value=lv_slider_get_value(w->obj);
        if (w->vertical || code==LV_EVENT_PRESS_LOST || lv_obj_has_flag(w->obj,LV_OBJ_FLAG_HIDDEN)) {
            w->vertical=false;
            lv_slider_set_value(w->obj,w->initial,LV_ANIM_OFF);
            if (w->preview!=LUA_NOREF) ui.enqueue(-w->preview,UI_NUMBER,w->initial);
        } else if (w->click!=LUA_NOREF && value!=w->initial) {
            ui.enqueue(w->click,UI_NUMBER,value);
        }
    }
}

bool terminal_bindings_tap_slider(lv_obj_t *slider, int x, int y)
{
    if (!ui.loaded || ui.expired || !slider) return false;
    for (unsigned i=1;i<ui.count;i++) {
        widget_t *w=&ui.widgets[i];
        if (w->obj!=slider || w->kind!=SLIDER || w->tracking) continue;
        lv_area_t area;
        lv_obj_get_coords(slider,&area);
        if (x<area.x1 || x>area.x2 || y<area.y1 || y>area.y2) return false;
        int width=lv_area_get_width(&area), height=lv_area_get_height(&area);
        int span=width>=height ? width : height;
        int pos=width>=height ? x-area.x1 : area.y2-y;
        int value=(pos*100+span/2)/span;
        if (value!=lv_slider_get_value(slider)) {
            lv_slider_set_value(slider,value,LV_ANIM_OFF);
            if (w->preview!=LUA_NOREF) ui.enqueue(-w->preview,UI_NUMBER,value);
            if (w->click!=LUA_NOREF) ui.enqueue(w->click,UI_NUMBER,value);
        }
        return true;
    }
    return false;
}

static int make_widget(lua_State *L, kind_t kind)
{
    widget_t *parent = check(L);
    bool child = parent->kind == CONTAINER && (kind == LABEL || kind == BUTTON || kind == IMAGE || kind == BAR ||
                                                 kind == SLIDER || kind == SWITCH);
    if ((!child && parent->kind != SCREEN) || ui.count >= MAX_WIDGETS)
        return luaL_error(L, "invalid widget parent or no available slot");
    if (lua_isnoneornil(L, 2)) { lua_settop(L, 1); lua_newtable(L); }
    luaL_checktype(L, 2, LUA_TTABLE);
    int32_t xywh[] = {0, 0, LV_SIZE_CONTENT, LV_SIZE_CONTENT};
    const char *keys[] = {"x", "y", "w", "h"};
    for (int i = 0; i < 4; i++) {
        lua_getfield(L, 2, keys[i]);
        if (!lua_isnil(L, -1)) xywh[i] = pixel(L, -1, i >= 2);
        lua_pop(L, 1);
    }
    if (kind == CONTAINER) {
        lua_getfield(L, 2, "scroll");
        if (strcmp(text_arg(L, -1), "vertical") || xywh[2] == LV_SIZE_CONTENT || xywh[3] == LV_SIZE_CONTENT)
            return luaL_error(L, "expected vertical viewport with width and height");
        lua_pop(L, 1);
    }
    int value = 0;
    if (kind == SLIDER || kind == SWITCH) {
        if (xywh[2]==LV_SIZE_CONTENT || xywh[3]==LV_SIZE_CONTENT)
            return luaL_error(L,"control requires width and height");
        lua_getfield(L,2,"value");
        if (!lua_isnil(L,-1)) value=control_value(L,kind,-1);
        lua_pop(L,1);
    }
    if (kind == BAR || kind == ARC) {
        if (xywh[2] == LV_SIZE_CONTENT || xywh[3] == LV_SIZE_CONTENT)
            return luaL_error(L,"bar requires width and height");
        lua_getfield(L,2,"value");
        if (!lua_isnil(L,-1)) value = progress(L,-1);
        lua_pop(L,1);
    }
    if (kind == IMAGE && (xywh[2]!=LV_SIZE_CONTENT || xywh[3]!=LV_SIZE_CONTENT))
        return luaL_error(L,"app images use natural size");
    lua_getfield(L, 2, kind == IMAGE ? "src" : "text");
    const char *text = lua_isnil(L, -1) ? "" : text_arg(L, -1);
    widget_t *w = &ui.widgets[ui.count++];
    *(widget_t **)lua_newuserdatauv(L, sizeof(widget_t *), 0) = w;
    luaL_setmetatable(L, OBJ_META);
    w->kind = kind;
    w->click = w->preview = LUA_NOREF;
    lv_obj_t *obj = kind == CONTAINER ? lv_obj_create(parent->obj) :
                    kind == IMAGE ? lv_image_create(parent->obj) :
                    kind == BAR ? lv_bar_create(parent->obj) :
                    kind == SLIDER ? lv_slider_create(parent->obj) :
                    kind == SWITCH ? lv_switch_create(parent->obj) :
                    kind == ARC ? lv_arc_create(parent->obj) :
                    kind == TEXTAREA ? lv_textarea_create(parent->obj) :
                    kind == BUTTON ? lv_button_create(parent->obj) : lv_label_create(parent->obj);
    if (!obj) return luaL_error(L, "widget allocation failed");
    w->obj = obj;
    if (!lv_obj_add_event_cb(obj, deleted, LV_EVENT_DELETE, w))
        return luaL_error(L, "delete listener allocation failed");
    if (kind == CONTAINER) {
        lv_obj_set_style_pad_all(obj, 0, 0);
        lv_obj_set_style_border_width(obj, 0, 0);
        lv_obj_set_style_radius(obj, 0, 0);
        lv_obj_set_style_bg_opa(obj, LV_OPA_TRANSP, 0);
        lv_obj_add_flag(obj, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_SCROLL_MOMENTUM);
        lv_obj_set_scroll_dir(obj, LV_DIR_VER);
        lv_obj_set_scrollbar_mode(obj, LV_SCROLLBAR_MODE_ACTIVE);
    }
    if (kind == BUTTON) terminal_style_button(obj);
    if (kind == LABEL || kind == BAR || kind == ARC || kind == IMAGE)
        lv_obj_remove_flag(obj, LV_OBJ_FLAG_CLICKABLE);
    if (kind == BUTTON || kind == CONTAINER) lv_obj_add_flag(obj, LV_OBJ_FLAG_GESTURE_BUBBLE);
    lv_obj_set_style_text_font(obj, lv_obj_get_style_text_font(parent->obj, LV_PART_MAIN), 0);
    lv_obj_set_pos(obj, xywh[0], xywh[1]);
    lv_obj_set_size(obj, xywh[2], xywh[3]);
    if (kind == LABEL || kind == BUTTON) {
        w->plain_font = lv_obj_get_style_text_font(obj, LV_PART_MAIN);
        w->icon = kind == BUTTON;
    }
    if (kind == CONTAINER) return 1;
    if (kind==SLIDER || kind==SWITCH) {
        lv_obj_remove_flag(obj,LV_OBJ_FLAG_GESTURE_BUBBLE);
        lv_obj_set_ext_click_area(obj,kind==SLIDER ? 20 : 8);
        if (kind==SLIDER) {
            lv_slider_set_range(obj,0,100);
            lv_slider_set_value(obj,value,LV_ANIM_OFF);
        } else if (value) lv_obj_add_state(obj,LV_STATE_CHECKED);
        if (child && !lv_obj_add_event_cb(obj,scroll_control,LV_EVENT_ALL | LV_EVENT_PREPROCESS,w))
            return luaL_error(L,"scroll listener allocation failed");
        if (!lv_obj_add_event_cb(obj,control_event,LV_EVENT_ALL,w))
            return luaL_error(L,"control listener allocation failed");
        return 1;
    }
    if (kind == ARC) {
        lv_obj_remove_style(obj,NULL,LV_PART_KNOB);
        lv_arc_set_rotation(obj,135);
        lv_arc_set_bg_angles(obj,0,270);
        lv_arc_set_range(obj,0,100);
        lv_arc_set_value(obj,value);
        lv_obj_set_style_arc_width(obj,12,LV_PART_MAIN);
        lv_obj_set_style_arc_width(obj,12,LV_PART_INDICATOR);
        lv_obj_set_style_pad_all(obj,0,LV_PART_INDICATOR);
        return 1;
    }
    if (kind == IMAGE) { image_source(L,w,text); return 1; }
    if (kind == BAR) {
        lv_bar_set_range(obj,0,100);
        lv_bar_set_value(obj,value,LV_ANIM_OFF);
        lv_obj_set_style_bg_opa(obj,LV_OPA_COVER,LV_PART_MAIN);
        lv_obj_set_style_bg_opa(obj,LV_OPA_COVER,LV_PART_INDICATOR);
        return 1;
    }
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
        w->text = label;
        caption(w,text);
        lv_obj_align(label, LV_ALIGN_CENTER, 0, 0);
    }
    return 1;
}
static int slider_new(lua_State *L) { return make_widget(L, SLIDER); }
static int switch_new(lua_State *L) { return make_widget(L, SWITCH); }
static int get_value(lua_State *L)
{
    widget_t *w=check(L);
    if (w->kind==SLIDER) lua_pushinteger(L,lv_slider_get_value(w->obj));
    else if (w->kind==SWITCH) lua_pushboolean(L,lv_obj_has_state(w->obj,LV_STATE_CHECKED));
    else return luaL_error(L,"expected slider or switch");
    return 1;
}
static int arc_new(lua_State *L) { return make_widget(L, ARC); }
static int show(lua_State *L)
{
    widget_t *w=check(L);
    if (w->kind==SCREEN) return luaL_error(L,"use screen:load");
    luaL_checktype(L,2,LUA_TBOOLEAN);
    if (!lua_toboolean(L,2) && w->tracking) {
        w->tracking=false;
        lv_slider_set_value(w->obj,w->initial,LV_ANIM_OFF);
    }
    if (lua_toboolean(L,2)) lv_obj_remove_flag(w->obj,LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(w->obj,LV_OBJ_FLAG_HIDDEN);
    return ok(L);
}
static int scale_image(lua_State *L)
{
    widget_t *w=check(L);
    lua_Integer scale=luaL_checkinteger(L,2);
    if (w->kind!=IMAGE || scale<32 || scale>1024) return luaL_error(L,"invalid image scale");
    lv_image_set_pivot(w->obj,0,0);
    lv_image_set_scale(w->obj,(uint32_t)scale);
    return ok(L);
}
static int image_new(lua_State *L) { return make_widget(L, IMAGE); }
static int bar_new(lua_State *L) { return make_widget(L, BAR); }
static int container_new(lua_State *L) { return make_widget(L, CONTAINER); }
static int textarea_new(lua_State *L) { return make_widget(L, TEXTAREA); }
static int label_new(lua_State *L) { return make_widget(L, LABEL); }
static int button_new(lua_State *L) { return make_widget(L, BUTTON); }
static int set_text(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind == TEXTAREA) { lv_textarea_set_text(w->obj, text_arg(L, 2)); return ok(L); }
    if (!w->text) return luaL_error(L, "expected text widget");
    const char *text = text_arg(L, 2);
    caption(w,text);
    return ok(L);
}
static int text_width(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind != LABEL) return luaL_error(L, "expected label");
    lv_point_t size = {0};
    lv_text_get_size(&size, lv_label_get_text(w->obj),
                     lv_obj_get_style_text_font(w->obj, LV_PART_MAIN),
                     lv_obj_get_style_text_letter_space(w->obj, LV_PART_MAIN),
                     lv_obj_get_style_text_line_space(w->obj, LV_PART_MAIN),
                     LV_COORD_MAX, LV_TEXT_FLAG_NONE);
    lua_pushinteger(L, size.x);
    return 1;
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
    if (w->kind == IMAGE) return luaL_error(L,"app images use natural size");
    bool automatic = w->kind == LABEL && lua_type(L, 3) == LUA_TSTRING && !strcmp(text_arg(L, 3), "auto");
    lv_obj_set_size(w->obj, pixel(L, 2, true), automatic ? LV_SIZE_CONTENT : pixel(L, 3, true));
    return ok(L);
}
static int height(lua_State *L)
{
    lv_obj_t *obj = check(L)->obj;
    lv_obj_update_layout(obj);
    lua_pushinteger(L, lv_obj_get_height(obj));
    return 1;
}
static lv_obj_t *viewport(lua_State *L)
{
    widget_t *w = check(L);
    if (w->kind != CONTAINER) luaL_error(L, "expected container");
    lv_obj_update_layout(w->obj);
    return w->obj;
}
static int scrolling(lua_State *L)
{
    lua_pushboolean(L, lv_obj_is_scrolling(viewport(L)));
    return 1;
}
static int scroll_y(lua_State *L)
{
    lua_pushinteger(L, lv_obj_get_scroll_y(viewport(L)));
    return 1;
}
static int scroll_remaining(lua_State *L)
{
    int32_t bottom = lv_obj_get_scroll_bottom(viewport(L));
    lua_pushinteger(L, LV_MAX(0, bottom));
    return 1;
}
static int content_height(lua_State *L)
{
    lv_obj_t *obj = viewport(L);
    /* LVGL's content height is the viewport. The signed bottom gap also
       accounts for empty space when the children are shorter than it. */
    lua_pushinteger(L, lv_obj_get_content_height(obj) + lv_obj_get_scroll_y(obj) + lv_obj_get_scroll_bottom(obj));
    return 1;
}
static int scroll_position(lua_State *L, bool bottom)
{
    lv_obj_t *obj = viewport(L);
    int32_t y = lv_obj_get_scroll_y(obj);
    int32_t end = y + lv_obj_get_scroll_bottom(obj);
    if (end < 0) end = 0;
    lua_Integer requested = bottom ? end : luaL_checkinteger(L, 2);
    int32_t target = requested < 0 ? 0 : requested > end ? end : (int32_t)requested;
    /* A polling callback must never cancel an active drag or throw. */
    if (lv_obj_is_scrolling(obj)) { lua_pushboolean(L, 0); return 1; }
    if (y != target) {
        lv_obj_scroll_to_y(obj, target, LV_ANIM_OFF);
        lv_obj_update_layout(obj);
    }
    lua_pushboolean(L, lv_obj_get_scroll_y(obj) == target);
    return 1;
}
static int scroll_to(lua_State *L) { return scroll_position(L, false); }
static int scroll_to_bottom(lua_State *L) { return scroll_position(L, true); }
static int on(lua_State *L)
{
    widget_t *w = check(L);
    const char *event=luaL_checkstring(L,2);
    if (w->kind==SCREEN && (!strcmp(event,"left") || !strcmp(event,"right"))) {
        int *ref = !strcmp(event,"left") ? &ui.left : &ui.right;
        if (*ref) return luaL_error(L,"duplicate gesture");
        luaL_checktype(L,3,LUA_TFUNCTION);
        if (!ui.left && !ui.right) {
            lv_obj_remove_flag(w->obj,LV_OBJ_FLAG_GESTURE_BUBBLE);
            if (!lv_obj_add_event_cb(w->obj,swipe,LV_EVENT_GESTURE,NULL)) return luaL_error(L,"gesture allocation failed");
        }
        lua_pushvalue(L,3);
        *ref=luaL_ref(L,LUA_REGISTRYINDEX);
        lua_pushinteger(L,*ref); return 1;
    }
    if (w->kind==SWITCH || w->kind==SLIDER) {
        int *ref = !strcmp(event,"commit") ? &w->click :
            (w->kind==SLIDER && !strcmp(event,"preview")) ? &w->preview : NULL;
        if (!ref || *ref!=LUA_NOREF) return luaL_error(L,"invalid or duplicate control event");
        luaL_checktype(L,3,LUA_TFUNCTION);
        lua_pushvalue(L,3);
        *ref=luaL_ref(L,LUA_REGISTRYINDEX);
        lua_pushinteger(L,*ref); return 1;
    }
    bool scroll=w->kind==CONTAINER && !strcmp(event,"scroll");
    if ((!scroll && (strcmp(event,"clicked") || w->kind!=BUTTON)) || w->click!=LUA_NOREF)
        return luaL_error(L,"invalid or duplicate event");
    luaL_checktype(L, 3, LUA_TFUNCTION);
    lua_pushvalue(L, 3);
    w->click = luaL_ref(L, LUA_REGISTRYINDEX);
    if (!lv_obj_add_event_cb(w->obj, scroll ? scrolled : clicked, scroll ? LV_EVENT_SCROLL : LV_EVENT_CLICKED, w))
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
            if (w->kind==ARC && i<2) {
                lv_obj_set_style_arc_color(w->obj,lv_color_hex(v),i ? LV_PART_INDICATOR : LV_PART_MAIN);
                lua_pop(L,1); continue;
            }
            if (i == 0) lv_obj_set_style_bg_color(w->obj, lv_color_hex(v), 0);
            if (i==1 && w->kind==SWITCH) lv_obj_set_style_bg_color(w->obj,lv_color_hex(v),LV_PART_INDICATOR|LV_STATE_CHECKED);
            else if (i==1 && (w->kind==SLIDER || w->kind==BAR)) {
                lv_obj_set_style_bg_color(w->obj,lv_color_hex(v),LV_PART_INDICATOR);
                if (w->kind==SLIDER) lv_obj_set_style_bg_color(w->obj,lv_color_hex(v),LV_PART_KNOB);
            }
            else if (i == 1) lv_obj_set_style_text_color(w->text ? w->text : w->obj, lv_color_hex(v), 0);
            if (i == 2) lv_obj_set_style_bg_opa(w->obj, v, 0);
            if (i == 3) lv_obj_set_style_radius(w->obj, v, 0);
            if (i == 3 && w->kind == BAR) lv_obj_set_style_radius(w->obj,v,LV_PART_INDICATOR);
        }
        lua_pop(L, 1);
    }
    if (w->kind==LABEL) {
        lua_getfield(L,2,"align");
        if (!lua_isnil(L,-1)) {
            static const char *const align[]={"left","center","right",NULL};
            const lv_text_align_t values[]={LV_TEXT_ALIGN_LEFT,LV_TEXT_ALIGN_CENTER,LV_TEXT_ALIGN_RIGHT};
            lv_obj_set_style_text_align(w->obj,values[luaL_checkoption(L,-1,NULL,align)],0);
        }
        lua_pop(L,1);
        lua_getfield(L,2,"ellipsis");
        if (!lua_isnil(L,-1)) lv_label_set_long_mode(w->obj,lua_toboolean(L,-1) ? LV_LABEL_LONG_MODE_DOTS : LV_LABEL_LONG_MODE_WRAP);
        lua_pop(L,1);
    }
    bool refresh = false;
    lua_getfield(L,2,"icon");
    if (!lua_isnil(L,-1)) {
        if (w->kind != LABEL) return luaL_error(L, "icon style requires label");
        luaL_checktype(L,-1,LUA_TBOOLEAN);
        bool icon = lua_toboolean(L,-1);
        refresh = w->icon != icon;
        w->icon = icon;
    }
    lua_pop(L,1);
    lua_getfield(L,2,"font");
    if (!lua_isnil(L,-1)) {
        static const char *const fonts[] = {"small","body","title","large","number",NULL};
        const lv_font_t *font = terminal_font(luaL_checkoption(L,-1,NULL,fonts));
        if (font) {
            if (w->kind != LABEL) lv_obj_set_style_text_font(w->obj,font,0);
            if (w->text) {
                w->plain_font = font;
                refresh = true;
            }
        }
    }
    lua_pop(L,1);
    if (refresh) caption(w, w->icon_name ? w->icon_name : lv_label_get_text(w->text));
    return ok(L);
}
static const luaL_Reg methods[] = {
    {"get_value",get_value}, {"show",show}, {"scale",scale_image}, {"set_value", set_value}, {"set_src", set_src},
    {"set_style", set_style}, {"get_text", get_text}, {"focus", focus},
    {"set_pos", set_pos}, {"set_size", set_size}, {"set_text", set_text},
    {"text_width", text_width}, {"height", height}, {"content_height", content_height}, {"scrolling", scrolling},
    {"scroll_to", scroll_to}, {"scroll_to_bottom", scroll_to_bottom},
    {"scroll_y", scroll_y}, {"scroll_remaining", scroll_remaining},
    {"load", load_screen}, {"on", on}, {NULL, NULL}
};
static const luaL_Reg ui_api[] = {
    {"slider",slider_new}, {"switch",switch_new}, {"arc",arc_new}, {"image", image_new}, {"bar", bar_new},
    {"init", init}, {"create_screen", create_screen}, {"label", label_new},
    {"button", button_new}, {"textarea", textarea_new}, {"container", container_new}, {NULL, NULL}
};
void widgets_register(lua_State *L)
{
    luaL_newmetatable(L, OBJ_META);
    luaL_newlib(L, methods); lua_setfield(L, -2, "__index");
    lua_pushboolean(L, 0); lua_setfield(L, -2, "__metatable"); lua_pop(L, 1);
    luaL_newlib(L, ui_api);
    lua_pushboolean(L, 1); lua_setfield(L, -2, "scroll_controls");
    lua_setfield(L, LUA_REGISTRYINDEX, "lvgl");
}
bool widgets_loaded(void) { return ui.loaded; }
void widgets_detach(void)
{
    if (ui.widgets && ui.widgets[0].obj) lv_obj_delete(ui.widgets[0].obj);
    free(ui.widgets);
    memset(&ui, 0, sizeof(ui));
}
bool widgets_attach(lv_obj_t *parent, widget_enqueue_t enqueue, void (*on_delete)(void))
{
#ifdef ESP_PLATFORM
    ui.widgets = heap_caps_calloc(MAX_WIDGETS,sizeof(widget_t),MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
#else
    ui.widgets = calloc(MAX_WIDGETS,sizeof(widget_t));
#endif
    if (!ui.widgets) return false;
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
