#pragma once
#include <cstddef>
#include <cstdint>

namespace agent_ui::terminal::clock_sync {
constexpr uint8_t kOp = 9;
constexpr int64_t kRetryUs = 60000000LL;
constexpr int64_t kRefreshUs = 3600000000LL;
constexpr int64_t kLegacyUs = 300000000LL;
// Unlike the vendor provisioning path, keep the system epoch in UTC. POSIX TZ
// has the opposite sign to minutes east of UTC. Taipei observes no DST.
constexpr char kTimezone[] = "CST-8";

// Only called on authenticated v1 replies bound to the fresh request nonce.
inline bool Decode(const uint8_t* data, size_t size, int64_t round_trip_us, int64_t& utc_us) {
    if (size != 144 || data[0] != 1 || data[1] != kOp || data[2] != 0 || data[3] != 10 ||
        round_trip_us < 0 || round_trip_us > 1000000) return false;
    unsigned long long ms = 0;
    for (int i = 4; i < 12; ++i) ms = (ms << 8) | data[i];
    if (ms < 1735689600000ULL || ms >= 4102444800000ULL ||
        (data[12] * 256 + data[13]) != 480) return false;
    for (size_t i = 14; i < size; ++i) if (data[i]) return false;
    utc_us = static_cast<int64_t>(ms) * 1000 + round_trip_us / 2;
    return true;
}

// Separate schedule from telemetry and application requests. Only probe after
// an ordinary authenticated exchange, so an unreachable NAS costs no extra I/O.
struct Schedule {
    int64_t due = 0;
    bool connected = false;
    void Reset() { connected = false; due = 0; }
    bool Ready(int64_t now) const { return connected && now >= due; }
    void Snooze(int64_t now, bool synced, bool legacy) {
        due = now + (synced ? kRefreshUs : legacy ? kLegacyUs : kRetryUs);
    }
};
}  // namespace agent_ui::terminal::clock_sync
