#pragma once
#include "lvgl.h"
#include "lua.h"

typedef enum { UI_SIGNAL, UI_NUMBER, UI_BOOLEAN } widget_arg_t;
typedef void (*widget_enqueue_t)(int ref, widget_arg_t arg, int value);
bool widgets_attach(lv_obj_t *parent, widget_enqueue_t enqueue, void (*on_delete)(void));
void widgets_keyboard(void (*keyboard)(lv_obj_t *, bool));
void widgets_register(lua_State *L);
bool widgets_loaded(void);
void widgets_detach(void);
