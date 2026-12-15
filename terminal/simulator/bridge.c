// Add board operations missing from the pinned ESP-Claw browser LVGL binding.
// Included by the simulator build only, never linked into device firmware.
#include "lua_lvgl_private.h"

static lv_obj_t *widget(lua_State *L, lua_lvgl_obj_type_t type) {
    return lua_lvgl_lock_widget(L, lua_lvgl_check_ud(L, 1), type);
}

static int measure(lua_State *L) {
    lv_obj_t *o = widget(L, LUA_LVGL_OBJ_LABEL);
    lv_obj_update_layout(o);
    int height = lv_obj_get_height(o);
    lua_lvgl_unlock();
    lua_pushinteger(L, height);
    return 1;
}

static int auto_height(lua_State *L) {
    int width = luaL_checkinteger(L, 2);
    lv_obj_t *o = widget(L, LUA_LVGL_OBJ_LABEL);
    lv_obj_set_size(o, width, LV_SIZE_CONTENT);
    lua_lvgl_unlock();
    return 0;
}

static int scroll(lua_State *L) {
    const char *cmd = luaL_checkstring(L, 2);
    int y = luaL_optinteger(L, 3, 0);
    lv_obj_t *o = widget(L, LUA_LVGL_OBJ_CONTAINER);
    lv_obj_update_layout(o);
    int top = lv_obj_get_scroll_y(o);
    int end = LV_MAX(0, top + lv_obj_get_scroll_bottom(o));
    if (!strcmp(cmd, "scrolling")) lua_pushboolean(L, lv_obj_is_scrolling(o));
    else if (!strcmp(cmd, "scroll_y")) lua_pushinteger(L, LV_MAX(0, top));
    else if (!strcmp(cmd, "scroll_remaining")) lua_pushinteger(L, LV_MAX(0, end - top));
    else if (!strcmp(cmd, "content_height")) lua_pushinteger(L, end + lv_obj_get_content_height(o));
    else {
        lv_obj_scroll_to_y(o, !strcmp(cmd,"scroll_to_bottom") ? end : LV_CLAMP(0,y,end), LV_ANIM_OFF);
        lua_pushboolean(L, 1);
    }
    lua_lvgl_unlock();
    return 1;
}

static int input_text(lua_State *L) {
    lv_obj_t *o = widget(L, LUA_LVGL_OBJ_TEXTAREA);
    lua_pushstring(L, lv_textarea_get_text(o));
    lua_lvgl_unlock();
    return 1;
}

static int progress(lua_State *L) {
    int color = luaL_checkinteger(L, 2);
    lv_obj_t *o = widget(L, LUA_LVGL_OBJ_BAR);
    lv_obj_set_style_bg_color(o, lv_color_hex(color), LV_PART_INDICATOR);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, LV_PART_INDICATOR);
    lua_lvgl_unlock();
    return 0;
}

static int symbol(lua_State *L) {
    const char *name = luaL_checkstring(L, 2);
    static const struct { const char *key, *glyph; } icons[] = {
        {"@back", LV_SYMBOL_LEFT}, {"@mic", LV_SYMBOL_AUDIO}, {"@send", LV_SYMBOL_UP},
        {"@list", LV_SYMBOL_LIST}, {"@stop", LV_SYMBOL_STOP}, {"@down", LV_SYMBOL_DOWN},
        {"@play", LV_SYMBOL_PLAY}, {"@plus", LV_SYMBOL_PLUS}, {NULL,NULL}
    };
    const char *glyph = NULL;
    for (int i=0; icons[i].key; i++) if (!strcmp(icons[i].key,name)) glyph=icons[i].glyph;
    lv_obj_t *o = widget(L, LUA_LVGL_OBJ_BUTTON);
    lv_obj_t *label = lv_obj_get_child(o,0);
    if (label) {
        if (glyph) lv_obj_set_style_text_font(label,&lv_font_montserrat_28,0);
        else lv_obj_remove_local_style_prop(label,LV_STYLE_TEXT_FONT,0);
        lv_label_set_text(label,glyph ? glyph : name);
    }
    lua_lvgl_unlock();
    return 0;
}

void metalio_bridge(lua_State *L) {
    static const luaL_Reg methods[] = {
        {"_measure",measure},{"_auto",auto_height},{"_scroll",scroll},
        {"_input",input_text},{"_progress",progress},{"_symbol",symbol},{NULL,NULL}
    };
    luaL_setfuncs(L, methods, 0);
}
