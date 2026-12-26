#pragma once
#include "lvgl.h"
#include "terminal_host/catalog.h"
#include "esp_heap_caps.h"
#include "agent_ui/components/haptic_feedback.h"
#include "agent_ui/core/fonts.h"
#include "agent_ui/core/theme.h"
#include <font_awesome.h>
#include <cstdlib>
#include <cstdio>
#include <ctime>
#include "terminal_host/daemon_link.h"
#include "terminal_host/media_ui.h"

namespace agent_ui {
class AppDrawer {
    lv_obj_t* page_ = nullptr;
    unsigned revision_ = 0;
    int selection_ = -1;
    int focused_ = -1;
    bool active_ = false;
    bool info_ = false;
    bool settings_ = false;
    lv_obj_t* status_ = nullptr;
    lv_obj_t* notice_ = nullptr;
    uint32_t tick_ = 0;
    void UpdateStatus() {
        tick_=lv_tick_get();
        const auto health=terminal::ReadHealth();
        const auto notices=terminal::ReadNotices();
        using State=terminal::ServiceState;
        const char* text="连接中";
        switch (health.state) {
            case State::Unpaired: text="未配对"; break;
            case State::NoNetwork: text="网络未连接"; break;
            case State::Online: text="已连接"; break;
            case State::Offline: text="服务离线"; break;
            case State::Connecting: break;
        }
        const auto& c=Theme::Get().colors();
        lv_obj_set_style_text_color(status_,lv_color_hex(health.state==State::Online?c.accent:c.warning),0);
        if (health.seen) lv_label_set_text_fmt(status_,"Linux 服务   %s    上次认证 %u 秒前",text,health.age);
        else lv_label_set_text_fmt(status_,"Linux 服务   %s",text);
        if (notice_ != nullptr) {
            const unsigned count = notices.waiting + notices.unread;
            lv_label_set_text_fmt(notice_, notices.available && count ? "任务提醒   %u" : "", count);
            lv_obj_set_style_text_color(notice_, lv_color_hex(notices.waiting ? c.warning : c.accent), 0);
        }
    }
    static lv_obj_t* Label(lv_obj_t* parent, int y, int w, const char* text, uint32_t color,
                      const lv_font_t* font, bool center=true,int x=34) {
        auto* l=lv_label_create(parent);
        lv_obj_set_pos(l,center ? 0 : x,y);
        lv_obj_set_size(l,w,44);
        lv_label_set_long_mode(l,LV_LABEL_LONG_DOT);
        lv_obj_set_style_text_align(l,center ? LV_TEXT_ALIGN_CENTER : LV_TEXT_ALIGN_LEFT,0);
        lv_obj_set_style_text_font(l,font,0);
        lv_obj_set_style_text_color(l,lv_color_hex(color),0);
        lv_label_set_text(l,text);
        return l;
    }
    static bool Icon(lv_obj_t* button,const catalog::Entry& item) {
        app_icon_t icon{};
        if (!app_assets_find(item.assets,item.assets_size,"icon",&icon) || icon.width>80 || icon.height>80) return false;
        const unsigned bytes=icon.width*icon.height*4;
        auto* image=static_cast<lv_image_dsc_t*>(heap_caps_calloc(1,sizeof(lv_image_dsc_t)+bytes,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
        if (!image) return false;
        auto* pixels=reinterpret_cast<uint8_t*>(image+1);
        if (!app_icon_runs(&icon,pixels)) { free(image);return false; }
        image->header.magic=LV_IMAGE_HEADER_MAGIC;
        image->header.cf=LV_COLOR_FORMAT_ARGB8888;
        image->header.w=icon.width;image->header.h=icon.height;image->header.stride=icon.width*4;
        image->data=pixels;image->data_size=bytes;
        auto* obj=lv_image_create(button);
        lv_image_set_src(obj,image);
        lv_obj_align(obj,LV_ALIGN_TOP_MID,0,(84-int(icon.height))/2);
        lv_obj_add_event_cb(obj,[](lv_event_t* e){
            auto* src=static_cast<lv_image_dsc_t*>(lv_event_get_user_data(e));
            lv_image_cache_drop(src);lv_image_header_cache_drop(src);free(src);
        },LV_EVENT_DELETE,image);
        return true;
    }
    void Button(int id,int x,int y,int w,int h,const char* title,const catalog::Entry* item=nullptr) {
        const auto& c=Theme::Get().colors();
        auto* b=lv_button_create(page_);
        if (id==9) {
            lv_obj_set_style_radius(b,14,0);
            lv_obj_set_style_shadow_width(b,0,0);
            lv_obj_set_style_bg_opa(b,LV_OPA_COVER,0);
            lv_obj_set_style_bg_opa(b,LV_OPA_70,LV_STATE_PRESSED);
        } else StyleButton(b);
        lv_obj_set_pos(b,x,y);lv_obj_set_size(b,w,h);
        lv_obj_set_style_pad_all(b,0,0);
        lv_obj_set_style_bg_color(b,lv_color_hex(item?c.surface:c.raised),0);
        // An inset outline keeps focused and unfocused content on the same grid.
        lv_obj_set_style_border_width(b,0,0);
        lv_obj_set_style_outline_width(b,id==focused_?2:0,0);
        lv_obj_set_style_outline_pad(b,-2,0);
        lv_obj_set_style_outline_color(b,lv_color_hex(c.accent),0);
        AttachButtonHaptic(b);
        lv_obj_set_user_data(b,reinterpret_cast<void*>(static_cast<intptr_t>(id)));
        lv_obj_add_event_cb(b,[](lv_event_t* event) {
            auto* self=static_cast<AppDrawer*>(lv_event_get_user_data(event));
            auto* btn=lv_event_get_target_obj(event);
            self->selection_=static_cast<int>(reinterpret_cast<intptr_t>(lv_obj_get_user_data(btn)));
        },LV_EVENT_CLICKED,this);
        if (item && !Icon(b,*item)) Label(b,23,w,FONT_AWESOME_STAR,c.accent,fonts::IconLarge());
        if (id==9) {
            auto* label=lv_label_create(b);
            lv_obj_set_style_text_font(label,fonts::IconLarge(),0);
            lv_obj_set_style_text_color(label,lv_color_hex(c.text),0);
            lv_label_set_text(label,title);
            lv_obj_center(label);
        } else Label(b,item?82:22,w,title,c.text,fonts::Medium());
    }
    void Row(int n,const catalog::Entry* item) {
        char size[24]{},date[20]="未知";
        if (item) {
            snprintf(size,sizeof(size),"%zu B",item->package_bytes);
            time_t t=item->installed_at;
            tm local{};
            if (t && localtime_r(&t,&local)) strftime(date,sizeof(date),"%Y-%m-%d",&local);
        }
        const auto& c=Theme::Get().colors();
        const auto color=item?c.text:c.muted;
        int y=167+48*n;
        Label(page_,y,164,item?item->name:"应用",color,fonts::Small(),false);
        Label(page_,y,134,item?item->version:"版本",color,fonts::Small(),false,202);
        Label(page_,y,146,item?size:"包大小",color,fonts::Small(),false,340);
        Label(page_,y,205,item?date:"安装日期",color,fonts::Small(),false,490);
    }
public:
    bool Navigate(lv_obj_t* parent,int id) {
        if (id!=8 && id!=10 && !((info_ || settings_) && id==9)) return false;
        info_=id==8;
        settings_=id==10;
        Show(parent);
        return true;
    }
    void Refresh(lv_obj_t* parent) {
        if (Changed()) Show(parent);
        else if (status_ && lv_tick_elaps(tick_)>=1000) UpdateStatus();
    }
    bool Visible() const { return page_!=nullptr; }
    bool Active() const { return active_; }
    bool Changed() const { return revision_!=catalog::Revision(); }
    int Take() { int id=selection_; selection_=-1; return id; }
    void Hide() { if (page_) lv_obj_delete(page_); page_=nullptr; }
    void Reset() { info_=settings_=false; status_=nullptr; notice_=nullptr; page_=nullptr; selection_=-1; active_=false; }
    void Show(lv_obj_t* parent,bool failed=false) {
        Hide();
        status_=nullptr;
        notice_=nullptr;
        selection_=-1;
        active_=true;
        revision_=catalog::Revision();
        page_=lv_obj_create(parent);
        StyleRoot(page_);
        const auto& c=Theme::Get().colors();
        if (settings_) {
            terminal::DrawMediaSettings(page_);
            Button(9,34,612,84,84,FONT_AWESOME_ARROW_LEFT);
            return;
        }
        if (info_) {
            Label(page_,72,652,"应用信息",c.text,fonts::MediumBold(),false);
            status_=Label(page_,119,660,"",c.muted,fonts::Small(),false);
            notice_=Label(page_,151,660,"",c.accent,fonts::Small(),false);
            UpdateStatus();
            Row(0,nullptr);
        } else Label(page_,80,652,failed ? "应用启动失败，请更新" : "应用",failed ? c.warning:c.text,fonts::MediumBold(),false);
        auto* item=static_cast<catalog::Entry*>(heap_caps_malloc(sizeof(catalog::Entry),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
        int n=0;
        if (item) {
            for (int i=0;i<catalog::kSlots;++i) {
                if (!catalog::Copy(i,*item)) continue;
                if (info_) Row(n+1,item);
                else Button(i,34+(n%3)*222,142+(n/3)*148,208,134,item->name,item);
                ++n;
            }
            free(item);
        }
        if (!n) Label(page_,235,720,"还没有安装应用",c.muted,fonts::Medium());
        Button(9,34,612,84,84,FONT_AWESOME_ARROW_LEFT);
        if (!info_) {
            Button(8,132,612,270,84,"应用信息");
            Button(10,416,612,270,84,"应用配置");
        }
    }
    void Focus(int slot) { focused_=slot; }
};
}  // namespace agent_ui
