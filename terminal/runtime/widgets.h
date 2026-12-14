#pragma once
#include "lvgl.h"
#include "lua.h"

bool widgets_attach(lv_obj_t *parent, void (*enqueue)(int), void (*on_delete)(void));
void widgets_keyboard(void (*keyboard)(lv_obj_t *, bool));
void widgets_register(lua_State *L);
bool widgets_loaded(void);
void widgets_detach(void);
