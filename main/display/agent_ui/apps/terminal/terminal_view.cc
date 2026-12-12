#include "terminal_view.h"
#include "esp_heap_caps.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "terminal_bindings.h"
#include "agent_ui/core/fonts.h"
#include "agent_ui/core/navigation.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace agent_ui {
namespace {
extern const uint8_t script_start[] asm("_binary_main_lua_start");
extern const uint8_t script_end[] asm("_binary_main_lua_end");
constexpr char tag[] = "M1Terminal";
lv_obj_t* owner = nullptr;
lv_timer_t* monitor = nullptr;

void Release() {
    if (monitor) lv_timer_delete(monitor);
    monitor = nullptr;
    owner = nullptr;
    terminal_bindings_stop();
}

void CheckExit(lv_timer_t*) {
    if (terminal_bindings_alive()) return;
    const bool current = Navigation::Get().current() == ScreenId::Terminal;
    Release();
    ESP_LOGI(tag, "M1_EXIT stack_free=%u", (unsigned)uxTaskGetStackHighWaterMark(nullptr));
    if (current) Navigation::Get().Back();
}

void OnDelete(lv_event_t* event) {
    if (lv_event_get_target(event) == owner) Release();
}
}  // namespace

lv_obj_t* CreateTerminalView() {
    // Navigation may rebuild a view before the outgoing animation deletes it.
    Release();
    auto* root = lv_obj_create(nullptr);
    if (!root) return nullptr;
    owner = root;
    lv_obj_remove_flag(root, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_pad_all(root, 0, 0);
    lv_obj_set_style_text_font(root, fonts::Medium(), 0);
    lv_obj_set_style_bg_color(root, lv_color_hex(0x101827), 0);
    lv_obj_set_style_text_color(root, lv_color_hex(0xF3F7FF), 0);
    if (!lv_obj_add_event_cb(root, OnDelete, LV_EVENT_DELETE, nullptr)) {
        Release();
        lv_obj_delete(root);
        return nullptr;
    }
    monitor = lv_timer_create(CheckExit, 50, nullptr);
    if (!monitor || !terminal_bindings_start(root, reinterpret_cast<const char*>(script_start),
                                             script_end - script_start, nullptr, 0)) {
        ESP_LOGE(tag, "M1 startup failed");
        Release();
        lv_obj_delete(root);
        return nullptr;
    }
    ESP_LOGI(tag, "M1_READY stack_free=%u", (unsigned)uxTaskGetStackHighWaterMark(nullptr));
    return root;
}
#ifdef METALIO_M1_OFFLINE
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
