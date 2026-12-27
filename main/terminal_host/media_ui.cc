#include "media_ui.h"
#include "media_policy.h"
#include "psa/crypto.h"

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
constexpr char kReminderFlags[] = "reminder_flags";
constexpr char kPolicy[] = "policy";
constexpr int64_t kSecond = 1000000;
using namespace media_policy;
std::atomic<uint16_t> preferences{Effective(0)};
std::mutex storage;
bool resetting = false;

bool ReadPeer(Peer& peer) {
    nvs_handle_t handle;
    if (nvs_open("metalio_link", NVS_READONLY, &handle) != ESP_OK) return false;
    uint8_t config[36]{}, digest[32]{};
    size_t size = sizeof(config), written = 0;
    auto rc = nvs_get_blob(handle, "config", config, &size);
    nvs_close(handle);
    uint8_t any = 0;
    for (size_t i = 4; i < sizeof(config); ++i) any |= config[i];
    bool ok = rc == ESP_OK && size == sizeof(config) && any && psa_crypto_init() == PSA_SUCCESS &&
              psa_hash_compute(PSA_ALG_SHA_256, config + 4, 32, digest, sizeof(digest), &written) == PSA_SUCCESS &&
              written == sizeof(digest);
    volatile uint8_t* bytes = config;
    for (size_t i = 0; i < sizeof(config); ++i) bytes[i] = 0;
    if (ok) for (size_t i = 0; i < peer.size(); ++i) peer[i] = digest[i];
    return ok && peer != Peer{};
}

// Serialize all NVS transactions with pairing. Publish only after both legacy
// keys are gone, so a rollback cannot restore an old automatic permission.
bool Save(uint16_t flags, const Peer& peer, bool rollback = false) {
    nvs_handle_t handle;
    if (nvs_open(kNamespace, NVS_READWRITE, &handle) != ESP_OK) return false;
    flags = Effective(flags);
    const Record record{1, uint8_t(flags), uint8_t(flags >> 8), 0, peer};
    // An old firmware edit is evidence against restoring the prior allows.
    // Persist that decision before deleting the evidence, even on power loss.
    esp_err_t rc = ESP_OK;
    if (rollback) {
        rc = nvs_set_blob(handle, kPolicy, &record, sizeof(record));
        if (rc == ESP_OK) rc = nvs_commit(handle);
    }
    for (auto key : {kFlags, kReminderFlags}) {
        if (rc != ESP_OK) break;
        rc = nvs_erase_key(handle, key);
        if (rc == ESP_ERR_NVS_NOT_FOUND) rc = ESP_OK;
    }
    if (rc == ESP_OK) rc = nvs_commit(handle);
    if (rc == ESP_OK && !rollback) {
        rc = nvs_set_blob(handle, kPolicy, &record, sizeof(record));
        if (rc == ESP_OK) rc = nvs_commit(handle);
    }
    nvs_close(handle);
    if (rc != ESP_OK) return false;
    preferences.store(flags);
    return true;
}

void LoadPolicy() {
    std::lock_guard lock(storage);
    Peer peer{};
    if (resetting || !ReadPeer(peer)) return;
    nvs_handle_t handle;
    if (nvs_open(kNamespace, NVS_READONLY, &handle) != ESP_OK) return;
    uint8_t capture = 0, reminder = 0;
    auto a = nvs_get_u8(handle, kFlags, &capture);
    auto b = nvs_get_u8(handle, kReminderFlags, &reminder);
    Record record{};
    size_t size = sizeof(record);
    auto rc = nvs_get_blob(handle, kPolicy, &record, &size);
    nvs_close(handle);
    const bool legacy = a != ESP_ERR_NVS_NOT_FOUND || b != ESP_ERR_NVS_NOT_FOUND;
    if (rc == ESP_ERR_NVS_NOT_FOUND) {
        if (legacy) Save(Migrate(a == ESP_OK ? capture : 0, b == ESP_OK ? reminder : 0), peer);
    } else if (rc == ESP_OK || rc == ESP_ERR_NVS_INVALID_LENGTH || rc == ESP_ERR_NVS_TYPE_MISMATCH) {
        auto flags = rc == ESP_OK && size == sizeof(record) ? Restore(record, peer, legacy) : 0;
        if (legacy || (record.peer != peer && record.peer != Peer{})) Save(flags, peer, legacy);
        else preferences.store(Effective(flags));
    }
}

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

struct SettingRow {
    uint8_t bit;
    lv_obj_t* hint;
    lv_obj_t* buttons[3];
};
SettingRow rows[4]{};
int displayed = -1;

void RefreshSettings() {
    displayed = preferences.load();
    for (auto& row : rows) {
        if (!row.hint) continue;
        auto choice = Get(displayed, row.bit);
        for (int i = 0; i < 3; ++i)
            if (row.buttons[i]) lv_obj_set_state(row.buttons[i], LV_STATE_CHECKED, Choice(i) == choice);
        const char* allowed = (row.bit & kReminderMask) ? "允许 · 立即执行" : "允许 · 2 秒后执行";
        lv_label_set_text(row.hint, choice == Choice::Allow ? allowed :
                                    choice == Choice::Ask ? "每次询问" : "直接拒绝");
        lv_obj_set_style_text_color(row.hint, lv_color_hex(Theme::Get().colors().muted), 0);
    }
}

void SelectChoice(lv_event_t* e) {
    if (!Touch(e) || !ready.load() || ui.root) return;
    auto& row = *static_cast<SettingRow*>(lv_event_get_user_data(e));
    const auto* button = lv_event_get_target_obj(e);
    auto choice = button == row.buttons[0] ? Choice::Deny : button == row.buttons[1] ? Choice::Ask : Choice::Allow;
    std::lock_guard lock(storage);
    if (resetting || displayed != preferences.load()) return;
    Peer peer{};
    bool paired = ReadPeer(peer);
    if (!paired || !Save(Set(displayed, row.bit, choice), peer)) {
        lv_label_set_text(row.hint, paired ? "保存失败，请重试" : "请先配对 NAS");
        lv_obj_set_style_text_color(row.hint, lv_color_hex(Theme::Get().colors().warning), 0);
        return;
    }
    RefreshSettings();
    PlayHaptic(HapticStrength::Light);
}

void Setting(lv_obj_t* page, int index, uint8_t bit, const char* icon, const char* name) {
    const auto& c = Theme::Get().colors();
    auto* row = lv_obj_create(page);
    StyleSurface(row);
    lv_obj_set_pos(row, 34, 164 + index * 110);
    lv_obj_set_size(row, 652, 98);
    Text(row, icon, 19, 32, fonts::IconLarge(), c.accent);
    Text(row, name, 76, 13, fonts::MediumBold(), c.text);
    auto& setting = rows[index];
    setting.bit = bit;
    setting.hint = Text(row, "", 76, 56, fonts::Small(), c.muted);
    lv_obj_null_on_delete(&setting.hint);
    const bool output = bit & kReminderMask;
    const char* glyphs[] = {FONT_AWESOME_XMARK, "?", FONT_AWESOME_CHECK};
    for (int i = 0; i < 3; ++i) {
        if (output && Choice(i) == Choice::Ask) {
            setting.buttons[i] = nullptr;
            continue;
        }
        auto* button = setting.buttons[i] = lv_button_create(row);
        StyleButton(button);
        lv_obj_set_style_bg_color(button, lv_color_hex(c.accent), LV_STATE_CHECKED);
        lv_obj_set_style_text_color(button, lv_color_hex(c.accent_ink), LV_STATE_CHECKED);
        const int column = output && Choice(i) == Choice::Deny ? 1 : i;
        lv_obj_set_pos(button, 284 + 119 * column, 13);
        lv_obj_set_size(button, 112, 70);
        auto* label = lv_label_create(button);
        lv_obj_set_style_text_font(label, Choice(i) == Choice::Ask ? fonts::MediumBold() : fonts::IconLarge(), 0);
        lv_label_set_text(label, glyphs[i]);
        lv_obj_center(label);
        lv_obj_add_event_cb(button, SelectChoice, LV_EVENT_CLICKED, &setting);
    }
}

// Called with the request mutex held. A lock transition is terminal even
// if the display subsequently wakes before the worker checks again.
void CheckDeadline() {
    if (!request.owner || request.result > 0) return;
    auto current = Get(preferences.load(), AutoBit(request.kind));
    if (current == Choice::Deny) request.result = 1;
    else if (request.automatic && current != Choice::Allow) request.result = 2;
    else if (Locked() || request.screen_off != StandbyView::ScreenOffGeneration()) request.result = 2;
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
    // Capture waits for this frame. Authorized playback runs independently.
    ui.live = true;
    ui.drawn = ui.flushed = ui.visible = false;
    if (ui.allow) lv_obj_add_flag(ui.allow, LV_OBJ_FLAG_HIDDEN);
    lv_obj_set_width(ui.stop, 524);
    lv_label_set_text(lv_obj_get_child(ui.stop, 0), "停止并取消");
    const char* detail = ui.kind == 4 ? "正在接收或播放音频，请保持屏幕解锁" :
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
                        FONT_AWESOME_VOLUME_HIGH;
    const char* title = r.kind == 1 ? "Agent 请求拍照" : r.kind == 2 ? "Agent 请求录音" :
                        "Agent 音频播放";
    auto* icon = Text(ui.root, glyph, 0, 0, fonts::IconLarge(), c.accent);
    lv_obj_align(icon, LV_ALIGN_TOP_MID, 0, 122);
    ui.title = Text(ui.root, title, 0, 0, fonts::LargeBold(), c.text);
    lv_obj_align(ui.title, LV_ALIGN_TOP_MID, 0, 188);
    auto* target = Text(ui.root, "", 0, 0, fonts::Medium(), c.text);
    switch (r.kind) {
        case 1: lv_label_set_text(target, "拍摄一张照片，发送至配对的 NAS"); break;
        case 2: lv_label_set_text_fmt(target, "录音 %u 秒，发送至配对的 NAS", unsigned(r.seconds)); break;
        case 4: lv_label_set_text_fmt(target, "播放配对 NAS 的音频，约 %u 秒", unsigned(r.seconds)); break;
    }
    lv_obj_align(target, LV_ALIGN_TOP_MID, 0, 297);
    ui.detail = Text(ui.root, "", 0, 0, fonts::Medium(), c.warning);
    lv_obj_align(ui.detail, LV_ALIGN_TOP_MID, 0, 373);
    lv_obj_add_event_cb(ui.detail, [](lv_event_t*) { ui.drawn = true; }, LV_EVENT_DRAW_POST_END, nullptr);
    ui.stop = Action(98, r.automatic ? 524 : 252, r.automatic ? "取消" : "拒绝", false);
    if (!r.automatic) ui.allow = Action(370, 252, "允许一次", true);
    ui.due = r.automatic ? 0 : r.deadline;
    if (r.kind == 4 && r.automatic) BeginOperation();
    // Tick checks visibility immediately, before the next refresh lays out the modal.
    lv_obj_update_layout(ui.root);
}

void Tick(lv_timer_t*) {
    if (rows[0].hint && displayed != preferences.load()) RefreshSettings();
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
    // Vibration is already running and needs no modal. Keep cancellation checks above.
    if (!r.owner || r.result > 0 || r.kind == 5) return;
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
    Text(page, "配对的 NAS 仅可在屏幕解锁时请求以下操作", 34, 124, fonts::Small(), c.muted);
    Setting(page, 0, kPhoto, FONT_AWESOME_CAMERA, "拍照");
    Setting(page, 1, kRecord, FONT_AWESOME_MICROPHONE, "录音");
    Setting(page, 2, kPlayback, FONT_AWESOME_VOLUME_HIGH, "播放音频");
    Setting(page, 3, kVibration, FONT_AWESOME_BELL, "振动");
    RefreshSettings();
}

uint16_t MediaPolicySnapshot() { return preferences.load(); }

bool ResetMediaPolicy() {
    std::lock_guard lock(storage);
    if (resetting || !Save(0, Peer{})) return false;
    resetting = true;
    std::lock_guard guard(mutex);
    if (request.owner) request.result = 2;
    return true;
}

void FinishMediaPolicyReset() {
    std::lock_guard lock(storage);
    resetting = false;
}

void InitMediaUi() {
    if (initialized.exchange(true) || !lv_display_get_default()) return;
    LoadPolicy();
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
        auto choice = Get(preferences.load(), bit);
        if (choice == Choice::Deny) return 1;
        if (request.owner) return 3;
        if (Locked()) return 2;
        if (++request.serial == 0) ++request.serial;
        request.owner = xTaskGetCurrentTaskHandle();
        request.kind = kind;
        request.seconds = seconds;
        request.automatic = choice == Choice::Allow;
        const bool immediate = request.automatic && (bit & kReminderMask);
        request.result = immediate ? 0 : -1;
        request.deadline = esp_timer_get_time() + (immediate ? 60 : 15) * kSecond;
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
