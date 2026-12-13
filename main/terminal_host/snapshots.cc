#include "snapshots.h"
#include "board.h"

namespace agent_ui::terminal {
namespace {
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
    static const terminal_capability_t providers[] = {{"battery.read", ReadBattery}};
    host.capabilities = providers;
    host.count = sizeof(providers) / sizeof(providers[0]);
}
}  // namespace agent_ui::terminal
