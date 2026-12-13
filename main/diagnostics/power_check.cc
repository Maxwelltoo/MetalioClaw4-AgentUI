#include "power_check.h"

#include <atomic>
#include <cstdint>

#include "agent_ui/apps/external_apps/external_power_service.h"
#include "agent_ui/apps/standby/standby_view.h"
#include "board.h"
#include "display.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "ui_dispatcher.h"

namespace diagnostics {
namespace {
using agent_ui::StandbyView;
using agent_ui::external_apps::PowerService;
constexpr int kRounds = 20;
constexpr unsigned kBlackMs = 15000;
constexpr int kSamples = 10;
std::atomic_flag busy = ATOMIC_FLAG_INIT;
// The service retains its owner across calls. Never give it a worker stack address.
char owner;
enum class Reply { Pending, Failed, Passed };
std::atomic<Reply> reply{Reply::Failed};

bool PanelUp() {
    auto* display = Board::GetInstance().GetDisplay();
    return display && display->IsPanelPresent() && !display->IsPowerSaveActive() &&
           !StandbyView::IsScreenOff();
}

struct Frame {
    bool flushed = false;
    bool ready = false;
};

void Observe(lv_event_t* event) {
    auto* frame = static_cast<Frame*>(lv_event_get_user_data(event));
    if (lv_event_get_code(event) == LV_EVENT_FLUSH_FINISH) frame->flushed = true;
    if (lv_event_get_code(event) == LV_EVENT_REFR_READY && frame->flushed) frame->ready = true;
}

// Entire registration lifetime is inside one UI callback, including on timeout
// of the calling worker. REFR_READY alone can also mean an empty refresh.
bool VerifyFrame() {
    auto* display = lv_display_get_default();
    if (!display || !StandbyView::IsActive() || !PanelUp()) return false;
    auto* screen = lv_display_get_screen_active(display);
    if (!screen) return false;
    Frame frame;
    lv_display_add_event_cb(display, Observe, LV_EVENT_ALL, &frame);
    lv_obj_invalidate(screen);
    lv_refr_now(display);
    lv_display_remove_event_cb_with_user_data(display, Observe, &frame);
    if (!frame.ready || !PanelUp()) return false;
    // A valid frame can still have an invisible hit target above the thumb.
    if (!StandbyView::SliderHitTest()) {
        ESP_LOGE("BoardCheck", "wake slider hit test failed");
        return false;
    }
    return true;
}

// Single flight. If a callback stalls, reject subsequent diagnostics until it
// returns. An expired queued request must not initiate a late screen-off.
bool OnUi(bool start, uint32_t generation) {
    const int64_t deadline = esp_timer_get_time() + 5000000;
    reply.store(Reply::Pending);
    if (!UiDispatcher::Post([start, generation, deadline] {
            bool ok = false;
            if (esp_timer_get_time() < deadline && PanelUp() &&
                StandbyView::ScreenOffGeneration() == generation) {
                ok = start ? PowerService::Get().Start(&owner, kBlackMs) == METALIO_APP_POWER_OK
                           : VerifyFrame();
            }
            reply.store(ok ? Reply::Passed : Reply::Failed);
        })) {
        reply.store(Reply::Failed);
        return false;
    }
    while (esp_timer_get_time() < deadline) {
        const auto state = reply.load();
        if (state != Reply::Pending) return state == Reply::Passed;
        vTaskDelay(pdMS_TO_TICKS(20) + 1);
    }
    return false;
}

bool RunRound() {
    const auto before = StandbyView::ScreenOffGeneration();
    if (!OnUi(true, before)) return false;
    auto& service = PowerService::Get();
    const int64_t deadline = esp_timer_get_time() + 45000000;
    uint32_t black = 0;
    while (esp_timer_get_time() < deadline) {
        metalio_app_standby_result_t result{};
        if (service.GetResult(&owner, &result) != METALIO_APP_POWER_OK) break;
        if (result.state == METALIO_APP_STANDBY_MEASURING) {
            auto* display = Board::GetInstance().GetDisplay();
            if (display && StandbyView::IsScreenOff() && !display->IsPanelPresent() &&
                display->IsPowerSaveActive()) {
                black = StandbyView::ScreenOffGeneration();
            }
        } else if (result.state == METALIO_APP_STANDBY_COMPLETED) {
            return black != 0 && black != before && result.woke_to_lock_screen &&
                   result.elapsed_ms >= kBlackMs && OnUi(false, black);
        } else if (result.state != METALIO_APP_STANDBY_WAITING &&
                   result.state != METALIO_APP_STANDBY_WAKING) {
            return false;
        }
        vTaskDelay(pdMS_TO_TICKS(100) + 1);
    }
    // Invalidate queued wake callbacks before a later power transition.
    service.Cancel(&owner);
    return false;
}
}  // namespace

bool CheckSleep() {
    const bool acquired = !busy.test_and_set();
    int passed = 0;
    if (acquired && reply.load() != Reply::Pending && !StandbyView::IsActive() && PanelUp()) {
        while (passed < kRounds && RunRound()) {
            ++passed;
            ESP_LOGI("BoardCheck", "awake round=%d", passed);
            // Let the power worker finish its peripheral callbacks between cycles.
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }
    ESP_LOGI("BoardCheck", "sleep ok=%d panel_and_frame=%d/%d busy=%d screen_off=%d",
             passed == kRounds, passed, kRounds, !acquired, StandbyView::IsScreenOff());
    if (acquired) busy.clear();
    return passed == kRounds;
}

static char last_reading[192] = "no samples";
void ReportBattery() { ESP_LOGI("BoardCheck", "%s", last_reading); }
bool CheckBattery() {
    const bool acquired = !busy.test_and_set();
    int count = 0;
    int64_t mv = 0, ma = 0, uw = 0;
    bool usb = false, mixed = false;
    const int64_t start = esp_timer_get_time();
    int64_t last = start + 2000000;  // Settle, then require distinct new gauge conversions.
    while (acquired && reply.load() != Reply::Pending && count < kSamples &&
           esp_timer_get_time() - start < 20000000 && !StandbyView::IsActive() && PanelUp()) {
        BatterySnapshot sample{};
        if (Board::GetInstance().GetBatterySnapshot(sample) && sample.fresh &&
            sample.sampled_at_us > last && sample.external_power_valid &&
            sample.voltage_valid && sample.voltage_mv && sample.current_valid &&
            sample.current_sample_fresh) {
            if (count && usb != sample.external_power) {
                mixed = true;
                break;
            }
            usb = sample.external_power;
            last = sample.sampled_at_us;
            mv += sample.voltage_mv;
            ma += sample.current_ma;
            uw += static_cast<int64_t>(sample.voltage_mv) * sample.current_ma;
            ++count;
        }
        if (count < kSamples) vTaskDelay(pdMS_TO_TICKS(200) + 1);
    }
    // BQ27220 is positive into the cell. Only battery-only discharge indicates
    // system draw. On USB, report signed battery flow without estimating input.
    const bool ok = count == kSamples && (usb || ma < 0);
    const int divisor = count ? count : 1;
    snprintf(last_reading, sizeof(last_reading), "idle ok=%d source=%s samples=%d battery_mV=%d battery_mA=%d "
             "battery_net_mW=%d draw_mW=%d (-1=unavailable)", ok,
             mixed ? "mixed" : !count ? "unknown" : usb ? "USB/VBUS" : "battery", count,
             static_cast<int>(mv / divisor), static_cast<int>(ma / divisor),
             static_cast<int>(uw / (1000 * divisor)),
             ok && !usb ? static_cast<int>(-uw / (1000 * divisor)) : -1);
    ReportBattery();
    if (acquired) busy.clear();
    return ok;
}
}  // namespace diagnostics
