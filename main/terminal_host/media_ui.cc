#include "media_ui.h"

#include <atomic>
#include <mutex>
#include <font_awesome.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs.h"
#include "agent_ui/apps/standby/standby_view.h"
#include "agent_ui/components/haptic_feedback.h"
#include "agent_ui/core/fonts.h"
#include "agent_ui/core/theme.h"

namespace agent_ui::terminal {
namespace {
constexpr char kNamespace[] = "metalio_media";
constexpr char kFlags[] = "auto_flags";
// Keep old firmware's 0..3 value intact on downgrade.
constexpr char kReminderFlags[] = "reminder_flags";
constexpr uint8_t kPhoto = 1, kRecord = 2, kPlayback = 1 << 4, kVibration = 1 << 5;
constexpr uint8_t kCaptureMask = kPhoto | kRecord;
constexpr uint8_t kReminderMask = kPlayback | kVibration;
constexpr int64_t kSecond = 1000000;

constexpr uint8_t AutoBit(uint8_t kind) {
    switch (kind) {
        case 1: return kPhoto;
        case 2: return kRecord;
        case 4: return kPlayback;
        case 5: return kVibration;
        default: return 0;
    }
}
std::atomic<uint8_t> preferences{0};
std::atomic<bool> ready{false};
std::atomic<bool> initialized{false};

// The worker owns the request until FinishMediaUi. Only the LVGL thread
// touches the overlay. A new request never inherits the previous buttons.
struct Request {
    TaskHandle_t owner = nullptr;
    unsigned serial = 0;
    uint8_t kind = 0;
    uint8_t seconds = 0;
    bool automatic = false;
    int result = -1;  // waiting, then the public return code
    int64_t deadline = 0;
    uint32_t screen_off = 0;
};
Request request;
std::mutex mutex;

struct Overlay {
    unsigned serial = 0;
    lv_obj_t* screen = nullptr;
    lv_obj_t* root = nullptr;
    lv_obj_t* title = nullptr;
    lv_obj_t* detail = nullptr;
    lv_obj_t* allow = nullptr;
    lv_obj_t* stop = nullptr;
    int64_t due = 0;
    int countdown = -1;
    uint8_t kind = 0;
    bool live = false;
    bool drawn = false;
    bool flushed = false;
    bool visible = false;
};
Overlay ui;

bool Locked() {
    return StandbyView::IsActive() || StandbyView::IsScreenOff();
}

// The development click endpoint sends LV_EVENT_CLICKED with a null param.
// Only accept a click during the actual pointer device's input dispatch.
bool Touch(lv_event_t* e) {
    auto* indev = lv_event_get_indev(e);
    return indev && indev == lv_indev_active() && lv_indev_get_type(indev) == LV_INDEV_TYPE_POINTER && !Locked();
}

lv_obj_t* Text(lv_obj_t* parent, const char* text, int x, int y, const lv_font_t* font, uint32_t color) {
    auto* label = lv_label_create(parent);
    lv_obj_set_style_text_font(label, font, 0);
    lv_obj_set_style_text_color(label, lv_color_hex(color), 0);
    lv_label_set_text(label, text);
    lv_obj_set_pos(label, x, y);
    return label;
}

const char* Hint(bool enabled) {
    return enabled ? "开启后倒计时 2 秒，可取消" : "每次请求都需手动允许";
}

void Toggle(lv_event_t* e) {
    if (!Touch(e) || !ready.load() || ui.root) return;
    auto* row = lv_event_get_target_obj(e);
    auto* hint = static_cast<lv_obj_t*>(lv_event_get_user_data(e));
    auto bit = static_cast<uint8_t>(reinterpret_cast<uintptr_t>(lv_obj_get_user_data(row)));
    uint8_t flags = preferences.load() ^ bit;
    nvs_handle_t handle;
    auto err = nvs_open(kNamespace, NVS_READWRITE, &handle);
    if (err == ESP_OK) {
        const bool reminder = (bit & kReminderMask) != 0;
        err = nvs_set_u8(handle, reminder ? kReminderFlags : kFlags,
                         flags & (reminder ? kReminderMask : kCaptureMask));
        if (err == ESP_OK) err = nvs_commit(handle);
        nvs_close(handle);
    }
    const auto& c = Theme::Get().colors();
    if (err != ESP_OK) {
        lv_label_set_text(hint, "保存失败，请重试");
        lv_obj_set_style_text_color(hint, lv_color_hex(c.warning), 0);
        return;
    }
    preferences.store(flags);
    lv_obj_set_state(lv_obj_get_child(row, -1), LV_STATE_CHECKED, (flags & bit) != 0);
    lv_label_set_text(hint, Hint((flags & bit) != 0));
    lv_obj_set_style_text_color(hint, lv_color_hex(c.accent), 0);
    PlayHaptic(HapticStrength::Light);
}

void Setting(lv_obj_t* page, int y, uint8_t bit, const char* icon, const char* name) {
    const auto& c = Theme::Get().colors();
    auto* row = lv_button_create(page);
    StyleSurface(row);
    lv_obj_set_pos(row, 34, y);
    lv_obj_set_size(row, 652, 98);
    Text(row, icon, 26, 32, fonts::IconLarge(), c.accent);
    Text(row, name, 90, 13, fonts::MediumBold(), c.text);
    auto* hint = Text(row, Hint((preferences.load() & bit) != 0), 90, 56, fonts::Small(), c.muted);
    // Parent receives all clicks. The switch is a read-only reflection of NVS.
    auto* toggle = lv_switch_create(row);
    lv_obj_remove_flag(toggle, static_cast<lv_obj_flag_t>(LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_CHECKABLE));
    lv_obj_set_size(toggle, 106, 58);
    lv_obj_align(toggle, LV_ALIGN_RIGHT_MID, -25, 0);
    lv_obj_set_style_bg_color(toggle, lv_color_hex(c.accent), LV_PART_INDICATOR | LV_STATE_CHECKED);
    lv_obj_set_state(toggle, LV_STATE_CHECKED, (preferences.load() & bit) != 0);
    lv_obj_set_user_data(row, reinterpret_cast<void*>(static_cast<uintptr_t>(bit)));
    lv_obj_add_event_cb(row, Toggle, LV_EVENT_CLICKED, hint);
}

// Called with the request mutex held. A lock transition is terminal even
// if the display subsequently wakes before the worker checks again.
void CheckDeadline() {
    if (!request.owner || request.result > 0) return;
    if (Locked() || request.screen_off != StandbyView::ScreenOffGeneration()) request.result = 2;
    else if (esp_timer_get_time() >= request.deadline) request.result = 5;
}

void Resolve(int result) {
    std::lock_guard guard(mutex);
    CheckDeadline();
    if (!request.owner || request.serial != ui.serial || request.result > 0) return;
    request.result = result;
    if (result == 0) request.deadline = esp_timer_get_time() + 60 * kSecond;
}

void Frame(lv_event_t* e) {
    if (!ui.root || !ui.drawn || ui.visible) return;
    if (lv_event_get_code(e) == LV_EVENT_FLUSH_FINISH) ui.flushed = true;
    if (lv_event_get_code(e) == LV_EVENT_REFR_READY && ui.flushed) ui.visible = true;
}

void BeginOperation() {
    // Do not unblock the worker until the new status actually reached a frame.
    ui.live = true;
    ui.drawn = ui.flushed = ui.visible = false;
    if (ui.allow) lv_obj_add_flag(ui.allow, LV_OBJ_FLAG_HIDDEN);
    lv_obj_set_width(ui.stop, 524);
    lv_label_set_text(lv_obj_get_child(ui.stop, 0), "停止并取消");
    const char* detail = ui.kind == 4 ? "正在接收或播放音频，请保持屏幕解锁" :
                         ui.kind == 5 ? "正在振动，请保持屏幕解锁" :
                                        "正在采集或传输，请保持屏幕解锁";
    lv_label_set_text(ui.detail, detail);
    lv_obj_set_style_text_color(ui.title, lv_color_hex(Theme::Get().colors().danger), 0);
    lv_obj_invalidate(ui.root);
}

void OnAction(lv_event_t* e) {
    if (!Touch(e) || !ui.root || lv_screen_active() != ui.screen) return;
    if (lv_event_get_target_obj(e) == ui.allow) {
        if (!ui.visible || ui.live) return;
        BeginOperation();
    } else {
        Resolve(ui.allow && !ui.live ? 1 : 2);
    }
}

lv_obj_t* Action(int x, int width, const char* label, bool accent) {
    auto* button = lv_button_create(ui.root);
    StyleButton(button, accent);
    lv_obj_set_pos(button, x, 475);
    lv_obj_set_size(button, width, 92);
    auto* text = lv_label_create(button);
    lv_label_set_text(text, label);
    lv_obj_center(text);
    lv_obj_add_event_cb(button, OnAction, LV_EVENT_CLICKED, nullptr);
    return button;
}

void Show(const Request& r) {
    ui.serial = r.serial;
    ui.screen = lv_screen_active();
    ui.root = lv_obj_create(lv_layer_top());
    lv_obj_null_on_delete(&ui.root);
    StyleRoot(ui.root);
    lv_obj_add_flag(ui.root, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_remove_flag(ui.root, LV_OBJ_FLAG_GESTURE_BUBBLE);
    const auto& c = Theme::Get().colors();
    ui.kind = r.kind;
    const char* glyph = r.kind == 1 ? FONT_AWESOME_CAMERA : r.kind == 2 ? FONT_AWESOME_MICROPHONE :
                        r.kind == 4 ? FONT_AWESOME_VOLUME_HIGH : FONT_AWESOME_BELL;
    const char* title = r.kind == 1 ? "Agent 请求拍照" : r.kind == 2 ? "Agent 请求录音" :
                        r.kind == 4 ? "Agent 请求播放音频" : "Agent 请求振动";
    auto* icon = Text(ui.root, glyph, 0, 0, fonts::IconLarge(), c.accent);
    lv_obj_align(icon, LV_ALIGN_TOP_MID, 0, 122);
    ui.title = Text(ui.root, title, 0, 0, fonts::LargeBold(), c.text);
    lv_obj_align(ui.title, LV_ALIGN_TOP_MID, 0, 188);
    auto* target = Text(ui.root, "", 0, 0, fonts::Medium(), c.text);
    switch (r.kind) {
        case 1: lv_label_set_text(target, "拍摄一张照片，发送至配对的 NAS"); break;
        case 2: lv_label_set_text_fmt(target, "录音 %u 秒，发送至配对的 NAS", unsigned(r.seconds)); break;
        case 4: lv_label_set_text_fmt(target, "播放配对 NAS 的音频，约 %u 秒", unsigned(r.seconds)); break;
        case 5: lv_label_set_text(target, "设备将振动一次"); break;
    }
    lv_obj_align(target, LV_ALIGN_TOP_MID, 0, 297);
    ui.detail = Text(ui.root, "", 0, 0, fonts::Medium(), c.warning);
    lv_obj_align(ui.detail, LV_ALIGN_TOP_MID, 0, 373);
    lv_obj_add_event_cb(ui.detail, [](lv_event_t*) { ui.drawn = true; }, LV_EVENT_DRAW_POST_END, nullptr);
    ui.stop = Action(98, r.automatic ? 524 : 252, r.automatic ? "取消" : "拒绝", false);
    if (!r.automatic) ui.allow = Action(370, 252, "允许一次", true);
    ui.due = r.automatic ? 0 : r.deadline;
    // Tick checks visibility immediately, before the next refresh lays out the modal.
    lv_obj_update_layout(ui.root);
}

void Tick(lv_timer_t*) {
    Request r;
    {
        std::lock_guard guard(mutex);
        CheckDeadline();
        r = request;
    }
    if (ui.serial && (!r.owner || r.serial != ui.serial || r.result > 0)) {
        if (ui.root) lv_obj_delete(ui.root);
        ui = {};
    }
    if (!r.owner || r.result > 0) return;
    if (!ui.serial) Show(r);
    if (!ui.root || ui.screen != lv_screen_active() || Locked() || !lv_obj_is_visible(ui.root) ||
        lv_obj_get_child(lv_layer_top(), -1) != ui.root) {
        Resolve(2);
        return;
    }
    if (ui.live) {
        if (ui.visible && r.result < 0) Resolve(0);
        return;
    }
    const int64_t now = esp_timer_get_time();
    if (r.automatic && ui.visible && !ui.due) ui.due = now + 2 * kSecond;
    if (ui.due && now >= ui.due) {
        if (r.automatic) BeginOperation();
        else Resolve(5);
        return;
    }
    int remaining = ui.due ? int((ui.due - now + kSecond - 1) / kSecond) : 2;
    if (remaining != ui.countdown) {
        ui.countdown = remaining;
        lv_label_set_text_fmt(ui.detail, r.automatic ? "%d 秒后自动开始" : "%d 秒后自动拒绝", remaining);
    }
}
}  // namespace

void DrawMediaSettings(lv_obj_t* page) {
    const auto& c = Theme::Get().colors();
    Text(page, "应用配置", 34, 76, fonts::MediumBold(), c.text);
    Text(page, "配对的 Agent 仅可在屏幕解锁时请求以下操作", 34, 124, fonts::Small(), c.muted);
    Setting(page, 164, kPhoto, FONT_AWESOME_CAMERA, "自动拍照");
    Setting(page, 274, kRecord, FONT_AWESOME_MICROPHONE, "自动录音");
    Setting(page, 384, kPlayback, FONT_AWESOME_VOLUME_HIGH, "自动播放音频");
    Setting(page, 494, kVibration, FONT_AWESOME_BELL, "自动振动");
}

void InitMediaUi() {
    if (initialized.exchange(true) || !lv_display_get_default()) return;
    nvs_handle_t handle;
    if (nvs_open(kNamespace, NVS_READONLY, &handle) == ESP_OK) {
        uint8_t flags = 0;
        uint8_t saved = 0;
        if (nvs_get_u8(handle, kFlags, &flags) == ESP_OK && !(flags & ~kCaptureMask)) saved = flags;
        if (nvs_get_u8(handle, kReminderFlags, &flags) == ESP_OK && !(flags & ~kReminderMask)) saved |= flags;
        preferences.store(saved);
        nvs_close(handle);
    }
    if (!lv_timer_create(Tick, 40, nullptr)) {
        initialized.store(false);
        return;
    }
    lv_display_add_event_cb(lv_display_get_default(), Frame, LV_EVENT_FLUSH_FINISH, nullptr);
    lv_display_add_event_cb(lv_display_get_default(), Frame, LV_EVENT_REFR_READY, nullptr);
    ready.store(true);
}

uint8_t MediaAutoFlags() { return preferences.load() & kCaptureMask; }
uint8_t ReminderFlags() { return preferences.load() & kReminderMask; }

int AwaitMediaPermission(uint8_t kind, uint8_t seconds) {
    const uint8_t bit = AutoBit(kind);
    if (!ready.load() || !bit || (kind == 2 && (!seconds || seconds > 15)) ||
        (kind == 4 && (!seconds || seconds > 30))) return 4;
    {
        std::lock_guard guard(mutex);
        if (request.owner) return 3;
        if (Locked()) return 2;
        if (++request.serial == 0) ++request.serial;
        request.owner = xTaskGetCurrentTaskHandle();
        request.kind = kind;
        request.seconds = seconds;
        request.automatic = (preferences.load() & bit) != 0;
        request.result = -1;
        request.deadline = esp_timer_get_time() + 15 * kSecond;
        request.screen_off = StandbyView::ScreenOffGeneration();
    }
    for (;;) {
        {
            std::lock_guard guard(mutex);
            CheckDeadline();
            if (request.result >= 0) {
                if (request.result != 0) request.owner = nullptr;
                return request.result;
            }
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

bool MediaUiCancelled() {
    std::lock_guard guard(mutex);
    CheckDeadline();
    return !request.owner || request.result > 0;
}

void FinishMediaUi() {
    std::lock_guard guard(mutex);
    if (request.owner == xTaskGetCurrentTaskHandle()) request.owner = nullptr;
}

}  // namespace agent_ui::terminal
