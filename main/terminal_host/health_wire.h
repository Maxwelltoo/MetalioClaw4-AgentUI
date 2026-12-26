#pragma once

#include <cstdint>
#include <cstring>
#include "battery_snapshot.h"
#include "esp_app_desc.h"
#include "esp_heap_caps.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"

namespace agent_ui::terminal {
// Version 1. Network order, 72-byte snapshot and four oldest-first 14-byte events.
// No additional I/O. Only call from task context. Counters wrap modulo 2^32.
constexpr uint8_t kHealthBytes = 128;
enum HealthCode : uint8_t {
    kHealthLanFailure = 1, kHealthLanRecovery, kHealthMediaFailure,
    kHealthMediaStale, kHealthPlaybackFailure, kHealthCameraFailure,
    kHealthWifiDown, kHealthWifiUp
};
namespace health_detail {
struct Event { uint32_t seq, at, value; uint8_t code; };
struct History {
    Event events[4]{};
    uint32_t seq = 0, failures = 0, recoveries = 0;
    unsigned next = 0, used = 0;
};
inline portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
inline History history;
inline uint32_t Seconds() { return uint32_t(esp_timer_get_time() / 1000000); }
inline uint8_t Stage(const char* name) {
    static constexpr const char* names[] = {"unknown", "startup", "load", "session", "sensors",
        "exchange", "parse", "idle", "magnetic", "permission", "report", "release", "capture",
        "upload", "download", "playback", "vibrate", "play", "output"};
    if (name) for (unsigned i = 1; i < sizeof(names)/sizeof(names[0]); ++i)
        if (!std::strcmp(name, names[i])) return uint8_t(i);
    return 0;  // Never export arbitrary strings.
}
}  // namespace health_detail

// value is a count, numeric result, or duration. Never supply network addresses or identifiers.
inline void HealthEvent(uint8_t code, uint32_t value) {
    using namespace health_detail;
    if (!code || code > kHealthWifiUp) return;
    portENTER_CRITICAL(&mux);
    auto& h = history;
    if (code == kHealthLanFailure) ++h.failures;
    if (code == kHealthLanRecovery) ++h.recoveries;
    if (++h.seq == 0) ++h.seq;  // zero marks an unused slot
    h.events[h.next] = {h.seq, Seconds(), value, code};
    h.next = (h.next + 1) % 4;
    if (h.used < 4) ++h.used;
    portEXIT_CRITICAL(&mux);
}

// dst must have kHealthBytes available. Pass UINT32_MAX until first good media poll.
inline uint8_t HealthSample(uint8_t* dst, unsigned media_age, const char* media_stage,
                            const BatterySnapshot& b = {}) {
    using namespace health_detail;
    if (!dst) return 0;
    static const uint32_t boot = esp_random();
    portENTER_CRITICAL(&mux);
    const History h = history;
    portEXIT_CRITICAL(&mux);
    std::memset(dst, 0, kHealthBytes);
    uint8_t* p = dst;
    auto put16 = [&p](uint16_t v) { *p++ = uint8_t(v >> 8); *p++ = uint8_t(v); };
    auto put32 = [&put16](uint32_t v) { put16(uint16_t(v >> 16)); put16(uint16_t(v)); };
    const bool fresh = b.has_data && b.fresh && b.level >= 0 && b.level <= 100;
    const bool voltage = fresh && b.voltage_valid;
    const bool current = fresh && b.current_valid && b.current_sample_fresh;
    const bool external = fresh && b.external_power_valid;
    *p++ = 1;
    *p++ = uint8_t(esp_reset_reason());
    *p++ = Stage(media_stage);
    *p++ = fresh ? (1 | (b.charging ? 2 : 0) | (b.discharging ? 4 : 0) |
                    (voltage ? 8 : 0) | (current ? 16 : 0) | (external ? 32 : 0) |
                    (external && b.external_power ? 64 : 0)) : 0;
    put32(boot);
    put32(Seconds());
    auto heap = [&](uint32_t caps) {
        put32(heap_caps_get_free_size(caps));
        put32(heap_caps_get_largest_free_block(caps));
        put32(heap_caps_get_minimum_free_size(caps));
    };
    constexpr uint32_t internal = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    heap(internal);
    heap(MALLOC_CAP_SPIRAM);
    put32(heap_caps_get_largest_free_block(internal | MALLOC_CAP_DMA));
    put32(media_age);
    put32(h.failures);
    put32(h.recoveries);
    std::memcpy(p, esp_app_get_description()->app_elf_sha256, 8);
    p += 8;
    *p++ = fresh ? uint8_t(b.level) : 255;
    ++p;  // reserved
    put16(voltage ? b.voltage_mv : 0);
    put16(current ? uint16_t(b.current_ma) : 0);
    p += 2;  // reserved
    put32(b.has_data ? b.age_ms : UINT32_MAX);
    for (unsigned i = 0; i < h.used; ++i) {
        const auto& e = h.events[(h.next + 4 - h.used + i) % 4];
        put32(e.seq); put32(e.at); *p++ = e.code; ++p; put32(e.value);
    }
    return kHealthBytes;
}
}  // namespace agent_ui::terminal
