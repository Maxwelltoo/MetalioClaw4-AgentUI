#include "terminal_view.h"
#include "agent_ui/components/haptic_feedback.h"
#include "agent_ui/core/status_bar.h"
#include "agent_ui/core/theme.h"
#include "agent_ui/apps/codex/codex_status_ring.h"
#include "agent_ui/components/system_keyboard.h"
#ifdef METALIO_DEV_SERVER
#include "drawer.h"
#include "terminal_host/daemon_link.h"
#endif
#include "agent_ui/apps/standby/standby_view.h"
#include "terminal_host/view_api.h"
#include "esp_heap_caps.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "terminal_host/snapshots.h"
#include "agent_ui/core/fonts.h"
#include "agent_ui/core/navigation.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace agent_ui {
namespace {
extern const uint8_t script_start[] asm("_binary_main_lua_start");
extern const uint8_t script_end[] asm("_binary_main_lua_end");
constexpr char tag[] = "TerminalView";
lv_obj_t* owner = nullptr;
lv_timer_t* monitor = nullptr;

struct Script {
    char* data = nullptr;  // nullptr selects the embedded script
    size_t len = 0;
    bool Copy(const char* bytes, size_t n) {
        if (!bytes || !n || n > 65536) return false;
        auto* p = static_cast<char*>(heap_caps_malloc(n, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
        if (!p) return false;
        memcpy(p, bytes, n);
        Clear();
        data = p;
        len = n;
        return true;
    }
    void Clear() { free(data); data = nullptr; len = 0; }
};
Script active;
Script candidate;
enum class Phase { Idle, Opening, Switching, Frame, Click, Closing };
struct Operation {
    Phase phase = Phase::Idle;
    lv_timer_t* timer = nullptr;
    lv_display_t* display = nullptr;
    lv_obj_t* target = nullptr;
    TerminalResult* result = nullptr;
    void (*done)() = nullptr;
    uint32_t started = 0;
    bool flushed = false;
    bool ready = false;
    bool replacing = false;
    bool callback_failed = false;
};
Operation pending;
#ifdef METALIO_DEV_SERVER
AppDrawer drawer;
// Keep the immutable package snapshot alive even when an update replaces its slot.
catalog::Entry* package = nullptr;
bool show_drawer = false;
#endif

const char* DemoReply(unsigned sequence) {
    return (sequence & 1) ? "NAS CPU  54%" : "NAS CPU  37%";
}

lv_obj_t* ring = nullptr;
int requested_ring = 0;
void RenderRing(int mode) {
    if (!mode && !ring) return;
    if (!ring) {
        if (!owner || !lv_obj_get_child_count(owner)) return;
        ring=codex_status_ring::Create(lv_obj_get_child(owner,0));
        lv_obj_add_event_cb(ring, [](lv_event_t*) {ring=nullptr;}, LV_EVENT_DELETE,nullptr);
    }
    const auto& c=Theme::Get().colors();
    const uint32_t color=mode==4 ? c.danger : mode==3 ? c.warning : mode==2 ? 0x2FAE7A : c.accent;
    codex_status_ring::Update(ring, mode!=0, mode!=0 && mode!=4, color);
}

bool Start(const Script& script, bool inbox=false) {
    terminal_host_t host = {
#ifdef METALIO_COMPACT
        [](void* ptr, size_t bytes) -> void* {
            if (!bytes) { heap_caps_free(ptr); return nullptr; }
            return heap_caps_realloc(ptr, bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        },
#else
        nullptr,
#endif
        DemoReply, nullptr, 0, nullptr, 0,
    };
    terminal::RegisterSnapshots(host);
    host.inbox=inbox;
    host.foreground=[] {
        return owner && !StandbyView::IsActive() && Navigation::Get().current()==ScreenId::Terminal &&
               lv_screen_active()==owner;
    };
    const auto& c=Theme::Get().colors();
    static uint32_t palette[10];
    const uint32_t colors[]={c.background,c.surface,c.raised,c.text,c.muted,c.accent,c.accent_ink,c.warning,c.danger,
        Theme::Get().appearance_mode()==AppearanceMode::Dark ? 0x5BDBA0u : 0x13764Fu};
    memcpy(palette,colors,sizeof(palette));
    host.palette=palette;
    host.icon_font=fonts::IconLarge();
    host.font=[](int index) {
        switch (index) {
            case 0: return fonts::Small();
            case 2: return fonts::MediumBold();
            case 3: case 4: return fonts::LargeBold();
            default: return fonts::Medium();
        }
    };
    host.keyboard_visible=[] {return Keyboard::Get().visible();};
    host.button=[](lv_obj_t* obj) {
        AttachButtonHaptic(obj);
        lv_obj_set_style_bg_opa(obj,LV_OPA_70,LV_STATE_PRESSED);
        lv_obj_set_style_shadow_width(obj,0,0);
    };
    host.ring=[](int mode) {
        requested_ring=mode;
        RenderRing(StandbyView::IsActive()?0:mode);
    };
#ifdef METALIO_DEV_SERVER
    static const char* action_refs[8];
    terminal::SetActionAppId(package ? package->id : nullptr);
    if (package) {
        host.assets=package->assets; host.assets_size=package->assets_size;
        for (unsigned i=0; i<package->action_count; ++i) action_refs[i]=package->actions[i];
        host.actions=action_refs; host.action_count=package->action_count;
    }
    if (inbox) host.voice=[](const char* action,const char* value,const char** text) {
        if (StandbyView::IsActive() || !owner || Navigation::Get().current()!=ScreenId::Terminal || lv_screen_active()!=owner) action="cancel";
        return terminal::SpeechControl(action,value,text);
    };
#endif
    host.keyboard=[](lv_obj_t* field, bool show) {
        auto& keyboard=Keyboard::Get();
        if (show) {
            if (!keyboard.Targets(field) || !keyboard.visible()) keyboard.Show(field);
        } else if (keyboard.Targets(field)) keyboard.Hide();
    };
    if (!owner) return false;
    const char* src = script.data ? script.data : reinterpret_cast<const char*>(script_start);
    size_t size = script.data ? script.len : static_cast<size_t>(script_end - script_start);
    return terminal_bindings_start(owner, src, size, &host, nullptr, 0) && terminal_bindings_alive();
}

bool Restore() {
    terminal_bindings_stop();
    if (Start(active)) return true;
    if (!active.data) return false;
    active.Clear();
#ifdef METALIO_DEV_SERVER
    InvalidateSavedScript();
#endif
    terminal_bindings_stop();
    return Start(active);
}

bool Present() {
#ifdef METALIO_DEV_SERVER
    if (drawer.Visible()) return true;
#endif
    return terminal_bindings_alive();
}

bool Visible() {
    return owner && Navigation::Get().current() == ScreenId::Terminal &&
           lv_screen_active() == owner && !lv_display_get_screen_prev(lv_obj_get_display(owner));
}

const char* Status() {
    if (!owner || Navigation::Get().current() != ScreenId::Terminal) {
        return Navigation::Get().current() == ScreenId::Home ? "HOME" : "OTHER";
    }
#ifdef METALIO_DEV_SERVER
    if (drawer.Visible()) return "DRAWER";
#endif
    auto* page = lv_obj_get_child(owner, 0);
    if (!page || !terminal_bindings_alive()) return "STOPPED";
    for (uint32_t i = 0; i < lv_obj_get_child_count(page); ++i) {
        auto* obj = lv_obj_get_child(page, i);
        if (lv_obj_check_type(obj, &lv_label_class)) {
            const char* text = lv_label_get_text(obj);
            if (text && strstr(text, "CPU")) return text;
        }
    }
    return "TERMINAL";
}

void OnFrame(lv_event_t* e) {
    if (pending.phase != Phase::Frame || owner != pending.target || !Visible()) return;
    // REFR_READY is sent even for an empty refresh. Require a real flush first.
    if (lv_event_get_code(e) == LV_EVENT_FLUSH_FINISH) pending.flushed = true;
    if (lv_event_get_code(e) == LV_EVENT_REFR_READY && pending.flushed) pending.ready = true;
}

void Finish(bool ok, const char* detail) {
    if (pending.display) lv_display_remove_event_cb_with_user_data(pending.display, OnFrame, &pending);
    if (pending.timer) lv_timer_delete(pending.timer);
    auto* result = pending.result;
    const auto done = pending.done;
    result->ok = ok;
    snprintf(result->detail, sizeof(result->detail), "%s", detail);
    pending = {};
    candidate.Clear();
    done();
}

void AbortFrame() {
    if (pending.replacing && owner && pending.target == owner) Restore();
    Finish(false, "candidate not presented");
}

void Poll(lv_timer_t*) {
    const uint32_t age = lv_tick_elaps(pending.started);
    if (pending.callback_failed) return Finish(false, "callback failed; fallback");
    if (age >= 3000) {
        if (pending.phase == Phase::Frame) return AbortFrame();
        return Finish(false, "UI timeout");
    }
    switch (pending.phase) {
        case Phase::Opening:
        case Phase::Switching:
            if (!owner || pending.target != owner) return Finish(false, "view closed");
            if (!Visible()) return;
            pending.replacing = pending.phase == Phase::Switching;
            if (pending.replacing) {
                terminal_bindings_stop();
                if (!Start(candidate)) {
                    bool restored = Restore();
                    return Finish(false, restored ? "candidate failed; restored" : "restore failed");
                }
            }
            pending.phase = Phase::Frame;
            pending.display = lv_obj_get_display(owner);
            lv_display_add_event_cb(pending.display, OnFrame, LV_EVENT_FLUSH_FINISH, &pending);
            lv_display_add_event_cb(pending.display, OnFrame, LV_EVENT_REFR_READY, &pending);
            lv_obj_invalidate(owner);
            return;
        case Phase::Frame:
            if (!Visible() || pending.target != owner || !Present()) return AbortFrame();
            if (!pending.ready) return;
            if (pending.replacing) {
                active.Clear();
                active = candidate;
                candidate = {};
            }
            return Finish(true, Status());
        case Phase::Click:
            if (age < 400) return;
            if (owner && !Present()) return; // allow CheckExit to restore or navigate
            if (lv_display_get_screen_prev(lv_display_get_default())) return;
            return Finish(true, Status());
        case Phase::Closing:
            if (owner || lv_display_get_screen_prev(lv_display_get_default())) return;
            return Finish(true, Status());
        default: return;
    }
}

void Snapshot(bool include_bar) {
    if (!Visible()) return Finish(false, "open terminal first");
    lv_obj_update_layout(owner);
    constexpr size_t bytes = 720 * 720 * 2;
    constexpr auto format = LV_COLOR_FORMAT_RGB565;
    auto* pixels = static_cast<uint8_t*>(heap_caps_aligned_alloc(64, bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (!pixels) return Finish(false, "no PSRAM for snapshot");
    lv_draw_buf_t buf{};
    if (lv_draw_buf_init(&buf, 720, 720, format, 1440, pixels, bytes) != LV_RESULT_OK ||
        lv_snapshot_take_to_draw_buf(owner, format, &buf) != LV_RESULT_OK ||
        buf.header.w != 720 || buf.header.h != 720 || buf.header.stride != 1440) {
        free(pixels);
        return Finish(false, "snapshot failed");
    }
#ifdef METALIO_DEV_SERVER
    if (include_bar) {
        auto* bar=StatusBar::Get().DebugRoot();
        if (bar && !lv_obj_has_flag(bar,LV_OBJ_FLAG_HIDDEN)) {
            lv_obj_update_layout(bar);
            auto* top=lv_snapshot_take(bar,format);
            if (!top || top->header.w!=720 || top->header.h!=metrics::kStatusBarHeight || top->header.stride!=1440) {
                if (top) lv_draw_buf_destroy(top);
                free(pixels);return Finish(false,"status snapshot failed");
            }
            memcpy(pixels,top->data,1440*metrics::kStatusBarHeight);
            lv_draw_buf_destroy(top);
        }
    }
    if (auto* overlay=Keyboard::Get().OverlayFor(owner)) {
        lv_obj_update_layout(overlay);
        auto* kb=lv_snapshot_take(overlay,format);
        if (!kb || kb->header.w!=720 || kb->header.h!=320 || kb->header.stride!=1440) {
            if (kb) lv_draw_buf_destroy(kb);
            free(pixels);
            return Finish(false,"keyboard snapshot failed");
        }
        memcpy(pixels+400*1440,kb->data,320*1440);
        lv_draw_buf_destroy(kb);
    }
#endif
    pending.result->rgb = pixels;
    pending.result->size = bytes;
    Finish(true, "RGB565LE");
}

static lv_obj_t* ButtonAt(lv_obj_t* parent, const lv_point_t& pt) {
    for (int i=static_cast<int>(lv_obj_get_child_count(parent))-1;i>=0;--i) {
        auto* obj=lv_obj_get_child(parent,i);
        if (lv_obj_has_flag(obj,LV_OBJ_FLAG_HIDDEN) || lv_obj_has_state(obj,LV_STATE_DISABLED)) continue;
        lv_area_t bounds;
        lv_obj_get_coords(obj,&bounds);
        if (pt.x<bounds.x1 || pt.x>bounds.x2 || pt.y<bounds.y1 || pt.y>bounds.y2) continue;
        if (lv_obj_check_type(obj,&lv_slider_class) || lv_obj_check_type(obj,&lv_switch_class) ||
            lv_obj_check_type(obj,&lv_button_class) || lv_obj_check_type(obj,&lv_textarea_class)) {
            if (lv_obj_hit_test(obj,&pt)) return obj;
        } else if (auto* hit=ButtonAt(obj,pt)) return hit;
    }
    return nullptr;
}

bool Click(int x, int y) {
    if (!Visible() || !Present() || x < 0 || y < 0 || x >= 720 || y >= 720) return false;
    lv_obj_update_layout(owner);
#ifdef METALIO_DEV_SERVER
    if (y>=400 && Keyboard::Get().OverlayFor(owner)) return Keyboard::Get().ClickKey(owner,x,y);
#endif
    lv_point_t pt{x, y};
    auto* page = lv_obj_get_child(owner, 0);
    if (!page) return false;
    auto* button=ButtonAt(page,pt);
    if (!button) return false;
    if (lv_obj_check_type(button,&lv_switch_class)) {
        lv_obj_set_state(button,LV_STATE_CHECKED,!lv_obj_has_state(button,LV_STATE_CHECKED));
        return lv_obj_send_event(button,LV_EVENT_VALUE_CHANGED,nullptr)==LV_RESULT_OK;
    }
    // Synthetic slider taps must not send RELEASED without a real lv_indev.
    if (lv_obj_check_type(button,&lv_slider_class)) return terminal_bindings_tap_slider(button,x,y);
    return lv_obj_send_event(button,LV_EVENT_CLICKED,nullptr)==LV_RESULT_OK;
}

void Release() {
#ifdef METALIO_DEV_SERVER
    drawer.Reset();
#endif
    if (monitor) lv_timer_delete(monitor);
    monitor = nullptr;
    owner = nullptr;
    terminal_bindings_stop();
#ifdef METALIO_DEV_SERVER
    free(package);package=nullptr;
#endif
}

void CheckExit(lv_timer_t*) {
    if (requested_ring && owner && ring) {
        bool paused=StandbyView::IsActive() || lv_screen_active()!=owner;
        if (paused!=lv_obj_has_flag(ring,LV_OBJ_FLAG_HIDDEN)) RenderRing(paused?0:requested_ring);
    }
#ifdef METALIO_DEV_SERVER
    if (drawer.Active()) {
        if (StandbyView::IsActive() || Navigation::Get().current()!=ScreenId::Terminal || lv_screen_active()!=owner) {
            terminal::SpeechControl("cancel",nullptr,nullptr);
            return;
        }
        if (terminal_bindings_alive()) {
            terminal::SpeechControl("tick",nullptr,nullptr);
            return;
        }
        if (!drawer.Visible()) {
            bool failed=*terminal_bindings_error();
            terminal_bindings_stop();
            free(package);package=nullptr;
            drawer.Show(owner,failed);
            return;
        }
        int id=drawer.Take();
        if (id<0) {
            drawer.Refresh(owner);
            return;
        }
        if (drawer.Navigate(owner,id)) return;
        if (id==9) { Navigation::Get().Back(); return; }
        drawer.Focus(id);
        drawer.Hide();
        bool ok=false;
        {
            auto* entry=static_cast<catalog::Entry*>(heap_caps_malloc(sizeof(catalog::Entry),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
            if (entry && catalog::Copy(id,*entry)) {
                Script selected{entry->script,strlen(entry->script)};
                package=entry;
                ok=Start(selected,!strcmp(entry->id,"io.metalio.inbox"));
                entry=nullptr;
            }
            free(entry);
        }
        if (!ok) { terminal_bindings_stop(); free(package);package=nullptr; drawer.Show(owner,true); }
        return;
    }
#endif
    if (terminal_bindings_alive()) return;
    const bool current = Navigation::Get().current() == ScreenId::Terminal;
    if (pending.phase == Phase::Frame && pending.replacing && pending.target == owner) return;
    if (*terminal_bindings_error()) {
        ESP_LOGE(tag, "Lua callback failed");
        if (pending.phase != Phase::Idle) pending.callback_failed = true;
        if (active.data) {
            active.Clear();
#ifdef METALIO_DEV_SERVER
            InvalidateSavedScript();
#endif
            if (current && Restore()) return;
        }
    }
    Release();
    ESP_LOGI(tag, "M1_EXIT stack_free=%u", (unsigned)uxTaskGetStackHighWaterMark(nullptr));
    if (current) Navigation::Get().Back();
}

void OnDelete(lv_event_t* event) {
    if (lv_event_get_target(event) == owner) Release();
}
}  // namespace

void SetInitialScript(const char* body, size_t len) {
    if (owner || pending.phase != Phase::Idle) return;
    active.Clear();
    if (body && len) active.Copy(body, len);
}

void RunTerminalCommand(const char* op, const char* body, size_t len, int x, int y,
           TerminalResult* result, void (*done)()) {
    *result = {};
    if (pending.result) {
        snprintf(result->detail, sizeof(result->detail), "busy");
        return done();
    }
    pending.result = result;
    pending.done = done;
    if (!op) return Finish(false, "missing operation");
    if (!strcmp(op, "status")) {
        // Navigation retains the underlying screen throughout standby.
        if (StandbyView::IsScreenOff()) return Finish(true, "SCREEN_OFF");
        if (StandbyView::IsActive()) {
            return Finish(true, StandbyView::SliderHitTest() ? "LOCKED" : "LOCKED_HIT_MISS");
        }
        return Finish(true, Status());
    }
    if (StandbyView::IsActive()) return Finish(false,"unlock first");
    if (!strcmp(op, "snapshot")) return Snapshot(x==1);
    auto& nav = Navigation::Get();
    const bool closing = !strcmp(op, "close");
    const bool clicking = !strcmp(op, "click");
    const bool deploy = !strcmp(op, "deploy");
    const bool reset = !strcmp(op, "reset");
    const bool menu=!strcmp(op,"drawer");
    if (!closing && !clicking && !deploy && !reset && !menu && strcmp(op, "open"))
        return Finish(false, "unknown operation");
    if (nav.current() != ScreenId::Terminal && nav.current() != ScreenId::Home)
        return Finish(false, "return home first");
#ifdef METALIO_DEV_SERVER
    if (drawer.Active() && !(closing || clicking || (menu && drawer.Visible()))) return Finish(false,"close drawer first");
    if (menu && nav.current()!=ScreenId::Home && !drawer.Visible()) return Finish(false,"close app first");
    show_drawer=menu;
#endif
    if (deploy && !candidate.Copy(body, len)) return Finish(false, "invalid script or no PSRAM");
    pending.started = lv_tick_get();
    pending.timer = lv_timer_create(Poll, 20, nullptr);
    if (!pending.timer) return Finish(false, "timer allocation failed");
    if (closing) {
        pending.phase = Phase::Closing;
        if (nav.current() == ScreenId::Terminal) nav.Back();
        return;
    }
    if (clicking) {
        pending.phase = Phase::Click;
        if (!Click(x, y)) return Finish(false, "no button at position");
        return;
    }
    pending.phase = (deploy || reset) ? Phase::Switching : Phase::Opening;
    if (nav.current() == ScreenId::Home) nav.Open(ScreenId::Terminal);
    pending.target = owner;
    if (!owner) return Finish(false, "cannot open terminal");
}

lv_obj_t* CreateTerminalView() {
    // Navigation may rebuild a view before the outgoing animation deletes it.
    Release();
    auto* root = lv_obj_create(nullptr);
    if (!root) return nullptr;
    owner = root;
    lv_obj_remove_flag(root, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_pad_all(root, 0, 0);
    lv_obj_set_style_text_font(root, fonts::Medium(), 0);
    lv_obj_set_style_bg_color(root, lv_color_hex(Theme::Get().colors().background), 0);
    lv_obj_set_style_text_color(root, lv_color_hex(Theme::Get().colors().text), 0);
    if (!lv_obj_add_event_cb(root, OnDelete, LV_EVENT_DELETE, nullptr)) {
        Release();
        lv_obj_delete(root);
        return nullptr;
    }
    monitor = lv_timer_create(CheckExit, 50, nullptr);
#ifdef METALIO_DEV_SERVER
    if (monitor && (pending.phase==Phase::Idle || show_drawer)) {
        show_drawer=false;
        drawer.Show(owner);
        return root;
    }
#endif
    if (!monitor || !Restore()) {
        ESP_LOGE(tag, "M1 startup failed");
        Release();
        lv_obj_delete(root);
        return nullptr;
    }
    ESP_LOGI(tag, "M1_READY stack_free=%u", (unsigned)uxTaskGetStackHighWaterMark(nullptr));
    return root;
}
#ifdef METALIO_OFFLINE_SMOKE
// Once per bench boot. Exercise actual LVGL click callbacks, not the touch controller.
void StartTerminalSmokeTest() {
    static unsigned step = 0;
    step = 0;
    lv_timer_create([](lv_timer_t* timer) {
        auto& nav = Navigation::Get();
        auto fail = [&]() {
            ESP_LOGE(tag, "M1_SMOKE_FAIL step=%u", step);
            lv_timer_delete(timer);
        };
        if (step == 0 || step == 4) {
            if (nav.current() != ScreenId::Home || owner || terminal_bindings_alive()) return fail();
            nav.Open(ScreenId::Terminal);
        } else {
            if (nav.current() != ScreenId::Terminal || !owner || owner != lv_screen_active() ||
                !terminal_bindings_alive()) return fail();
            auto* page = lv_obj_get_child(owner, 0);
            if (!page || lv_obj_get_child_count(page) != 6) return fail();
            auto* value = lv_obj_get_child(page, 2);
            const char* expected = step == 2 ? "NAS CPU  37%" : step == 3 ? "NAS CPU  54%" : "NAS CPU  --%";
            if (!lv_obj_check_type(value, &lv_label_class) || strcmp(lv_label_get_text(value), expected)) return fail();
            ESP_LOGI(tag, "M1_CHECK step=%u value=%s", step, expected);
            if (step == 5) {
                ESP_LOGI(tag, "M1_SMOKE_PASS");
                lv_timer_delete(timer);
                return;
            }
            lv_obj_send_event(lv_obj_get_child(page, step == 3 ? 5 : 4), LV_EVENT_CLICKED, nullptr);
        }
        ++step;
    }, 1300, nullptr);
}
#endif
}  // namespace agent_ui
