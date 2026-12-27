#pragma once

#include "standby_log.h"
#include "board.h"
#include "esp_app_desc.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include <mutex>
#include <new>

namespace standby_log {
inline std::mutex lock;
inline Log* history = nullptr;
inline Phase current = Phase::Awake;

inline Clock Now() {
    const auto stats = Board::GetInstance().GetStandbySleepStats();
    return {esp_timer_get_time()/1000, static_cast<int64_t>(stats.slept_us), stats.entries, stats.rejected};
}
inline void Start() {
    void* memory = heap_caps_malloc(sizeof(Log), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!memory) return;  // Optional diagnostics must never prevent startup.
    std::lock_guard guard(lock);
    history = new (memory) Log{};
    history->Change(current, Now());
}
inline void Mark(Phase phase) {
    std::lock_guard guard(lock);
    current = phase;
    if (history) history->Change(phase, Now());
}
struct Ticket {
    unsigned seq = 0;
    bool direct = false;
};
inline Ticket Poll() {
    std::lock_guard guard(lock);
    Ticket t;
    if (history) t.seq = history->Due(esp_timer_get_time()/1000, t.direct);
    return t;
}
inline void Sample(Ticket t, const BatterySnapshot& b, bool fresh, int status) {
    if (!t.seq) return;
    BatteryPowerReading p{};
    bool ok;
    if (t.direct) {
        // This path shares the board's gauge mutex and does not advance SOC.
        ok = Board::GetInstance().ReadBatteryPower(p);
    } else {
        ok = fresh && b.age_ms <= 2000 && b.voltage_valid && b.current_valid &&
             b.current_sample_fresh && b.external_power_valid;
        p = {b.voltage_mv, b.current_ma, b.external_power};
    }
    std::lock_guard guard(lock);
    history->Accept(t.seq, Now(), {ok, p.external_power, p.voltage_mv, p.current_ma, status});
}
inline size_t Report(char* dst, size_t size, Log& snapshot) {
    {
        std::lock_guard guard(lock);
        if (!history) return 0;
        history->Update(Now());
        snapshot = *history;
    }
    const auto* app = esp_app_get_description();
    char elf[17];
    for (int i = 0; i < 8; ++i) snprintf(elf+2*i, 3, "%02x", unsigned(app->app_elf_sha256[i]));
    return snapshot.Report(dst, size, elf);
}
}  // namespace standby_log
