#pragma once
#include "lvgl.h"
#include "terminal_host/catalog.h"
#include "esp_heap_caps.h"
#include <cstdlib>

namespace agent_ui {
class AppDrawer {
    lv_obj_t* page_ = nullptr;
    unsigned revision_ = 0;
    int selection_ = -1;
    int focused_ = -1;
    bool active_ = false;
    static void Style(lv_obj_t* obj, int x, int y, int w, int h, uint32_t color) {
        lv_obj_remove_style_all(obj);
        lv_obj_set_pos(obj,x,y);
        lv_obj_set_size(obj,w,h);
        lv_obj_remove_flag(obj,LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_set_style_bg_color(obj,lv_color_hex(color),0);
        lv_obj_set_style_bg_opa(obj,LV_OPA_COVER,0);
    }
    static void Label(lv_obj_t* parent, int x, int y, int w, const char* text, uint32_t color) {
        auto* l=lv_label_create(parent);
        lv_obj_set_pos(l,x,y);
        lv_obj_set_width(l,w);
        lv_label_set_long_mode(l,LV_LABEL_LONG_DOT);
        lv_obj_set_style_text_color(l,lv_color_hex(color),0);
        lv_label_set_text(l,text);
    }
    void Button(int id,int x,int y,int w,int h,const char* title,const char* detail,uint32_t accent) {
        auto* b=lv_button_create(page_);
        Style(b,x,y,w,h,focused_==id ? 0x223E50 : 0x182A3F);
        lv_obj_set_style_radius(b,20,0);
        lv_obj_set_style_bg_color(b,lv_color_hex(0x2C4A60),LV_STATE_PRESSED);
        lv_obj_set_user_data(b,reinterpret_cast<void*>(static_cast<intptr_t>(id)));
        lv_obj_add_event_cb(b,[](lv_event_t* event) {
            auto* self=static_cast<AppDrawer*>(lv_event_get_user_data(event));
            auto* btn=lv_event_get_target_obj(event);
            self->selection_=static_cast<int>(reinterpret_cast<intptr_t>(lv_obj_get_user_data(btn)));
        },LV_EVENT_CLICKED,this);
        Label(b,19,detail ? 23 : 19,w-38,title,0xF2F6FF);
        if (detail) Label(b,19,76,w-38,detail,accent);
    }
public:
    bool Visible() const { return page_!=nullptr; }
    bool Active() const { return active_; }
    bool Changed() const { return revision_!=catalog::Revision(); }
    int Take() { int id=selection_; selection_=-1; return id; }
    void Hide() { if (page_) lv_obj_delete(page_); page_=nullptr; }
    void Reset() { page_=nullptr; selection_=-1; active_=false; }
    void Show(lv_obj_t* parent,bool failed=false) {
        Hide();
        selection_=-1;
        active_=true;
        revision_=catalog::Revision();
        page_=lv_obj_create(parent);
        Style(page_,0,0,720,720,0x0D1827);
        Label(page_,32,72,600,failed ? "应用启动失败，请更新" : "应用   /   METALIO",failed ? 0xFFC578 : 0x71E2C3);
        auto* item=static_cast<catalog::Entry*>(heap_caps_malloc(sizeof(catalog::Entry),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
        int n=0;
        if (item) {
            for (int i=0;i<catalog::kSlots;++i) {
                if (!catalog::Copy(i,*item)) continue;
                Button(i,30+(n%3)*224,136+(n/3)*148,212,135,item->name,item->version,0x8EBDED);
                ++n;
            }
            free(item);
        }
        if (!n) Label(page_,32,200,655,"还没有安装应用",0xB2C3D6);
        Button(8,30,590,320,80,"开发预览",nullptr,0);
        Button(9,365,590,325,80,"返回主页",nullptr,0);
    }
    void Focus(int slot) { focused_=slot; }
};
}  // namespace agent_ui
