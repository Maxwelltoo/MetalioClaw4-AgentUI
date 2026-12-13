#pragma once
#include "capabilities.h"
#include <cstdint>
#include <cstring>

namespace agent_ui::terminal {
// All access runs on the UI dispatcher. The NAS cannot provide executable content.
class NasSnapshot {
    static constexpr const char* keys[] = {"cpu", "memory", "vol1", "vol2", "hours",
                                           "running", "total", "unhealthy", "failed", "jobs"};
    static constexpr uint16_t missing = UINT16_MAX;
    terminal_snapshot_t cached{};
    int64_t received = 0;
public:
    bool Accept(const uint8_t* bytes, size_t length, int64_t now) {
        if (length != 21 || bytes[0] != 1) return false;
        terminal_snapshot_t next{};
        for (size_t i = 0; i < 10; ++i) {
            uint16_t n = (bytes[1 + 2*i] << 8) | bytes[2 + 2*i];
            if (i >= 2 && n == missing) continue;
            if (i < 4 && n > 100) return false;
            next.fields[next.count++] = {keys[i], n, TERMINAL_INTEGER};
        }
        cached = next;
        received = now;
        return true;
    }
    const char* Read(terminal_snapshot_t* out, int64_t now) const {
        if (!cached.count) return "offline";
        const auto age = (now - received) / 1000000;
        if (age >= 45 || age < 0) return "stale";
        *out = cached;
        out->fields[out->count++] = {"age_s", age, TERMINAL_INTEGER};
        return nullptr;
    }
};
inline NasSnapshot nas;
}  // namespace agent_ui::terminal
