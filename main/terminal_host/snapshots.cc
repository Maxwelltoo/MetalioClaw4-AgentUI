#include "snapshots.h"
#ifdef METALIO_DEV_SERVER
#include "daemon_link.h"
#endif
#include "nas_snapshot.h"
#include "esp_timer.h"
#include "board.h"
#include "SdCardManager.hpp"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <atomic>
#include <new>

namespace agent_ui::terminal {
namespace {
const char* ReadDevice(terminal_snapshot_t* out) {
    auto* display = lv_display_get_default();
    if (!display) return "unavailable";
    out->fields[out->count++] = {"width", lv_display_get_horizontal_resolution(display), TERMINAL_INTEGER};
    out->fields[out->count++] = {"height", lv_display_get_vertical_resolution(display), TERMINAL_INTEGER};
    out->fields[out->count++] = {"battery", Board::GetInstance().SupportsCachedBatterySnapshot(), TERMINAL_BOOLEAN};
    out->fields[out->count++] = {"storage", 1, TERMINAL_BOOLEAN};
    return nullptr;
}

// A detached worker may outlive the Lua session. It owns one reference and
// never sees a Lua state, UI object or pointer to the session.
struct VolumeJob {
    std::atomic<unsigned> refs{2};
    std::atomic<bool> ready{false};
    uint_least64_t total = 0, available = 0;
    esp_err_t status = ESP_FAIL;
};
std::atomic_flag reading = ATOMIC_FLAG_INIT;
void ReleaseVolume(void* context) {
    auto* job = static_cast<VolumeJob*>(context);
    if (job->refs.fetch_sub(1) == 1) delete job;
}
void ReadVolume(void* context) {
    auto* job = static_cast<VolumeJob*>(context);
    job->status = SdCardManager::GetInstance().VolumeInfo(job->total, job->available);
    job->ready.store(true);
    reading.clear();
    ReleaseVolume(job);
    vTaskDelete(nullptr);
}
void* BeginVolume() {
    if (reading.test_and_set()) return nullptr;
    auto* job = new (std::nothrow) VolumeJob;
    if (job && xTaskCreate(ReadVolume, "volume_info", 6144, job, 3, nullptr) == pdPASS) return job;
    delete job;
    reading.clear();
    return nullptr;
}
bool PollVolume(void* context, terminal_snapshot_t* out, const char** error) {
    auto* job = static_cast<VolumeJob*>(context);
    if (!job->ready.load()) return false;
    if (job->status == ESP_ERR_INVALID_STATE) *error = "unavailable";
    else if (job->status != ESP_OK) *error = "io_error";
    else {
        out->fields[out->count++] = {"total_kib", static_cast<int64_t>(job->total / 1024), TERMINAL_INTEGER};
        out->fields[out->count++] = {"free_kib", static_cast<int64_t>(job->available / 1024), TERMINAL_INTEGER};
    }
    return true;
}
const terminal_async_t volume_ops = {BeginVolume, PollVolume, ReleaseVolume};

const char* ReadBattery(terminal_snapshot_t* out) {
    auto& board = Board::GetInstance();
    if (!board.SupportsCachedBatterySnapshot()) return "unsupported";
    BatterySnapshot sample{};
    if (!board.GetBatterySnapshot(sample) || !sample.has_data) return "unavailable";
    if (!sample.fresh) return "stale";
    out->fields[out->count++] = {"level", sample.level, TERMINAL_INTEGER};
    out->fields[out->count++] = {"charging", sample.charging, TERMINAL_BOOLEAN};
    out->fields[out->count++] = {"age_ms", sample.age_ms, TERMINAL_INTEGER};
    if (sample.voltage_valid)
        out->fields[out->count++] = {"voltage_mv", sample.voltage_mv, TERMINAL_INTEGER};
    if (sample.current_valid && sample.current_sample_fresh)
        out->fields[out->count++] = {"current_ma", sample.current_ma, TERMINAL_INTEGER};
    if (sample.external_power_valid)
        out->fields[out->count++] = {"external_power", sample.external_power, TERMINAL_BOOLEAN};
    return nullptr;
}
}

void RegisterSnapshots(terminal_host_t& host) {
    static const terminal_capability_t providers[] = {
        {"nas.status", [](terminal_snapshot_t* out) { return nas.Read(out, esp_timer_get_time()); }, nullptr},
        {"battery.read", ReadBattery, nullptr},
        {"device.info", ReadDevice, nullptr},
        {"storage.info", nullptr, &volume_ops},
    };
#ifdef METALIO_DEV_SERVER
    host.remote = &remote;
#endif
    host.capabilities = providers;
    host.count = sizeof(providers) / sizeof(providers[0]);
}
}  // namespace agent_ui::terminal
