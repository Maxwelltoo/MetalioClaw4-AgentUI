#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <new>

#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

// Shared by the camera worker, the media task and the authenticated dev server.
// Keep only the latest capture, and never retain pixel buffers or raw logs.
namespace photo_trace {
struct Point {
    char step[20];
    unsigned ms;
    int value;
    unsigned internal, largest, psram, largest_ext, stack_low;
};
constexpr size_t kCapacity = 28;
struct Buffer {
    int64_t start_us;
    size_t count;
    Point points[kCapacity];
};
inline std::mutex mutex;

inline Buffer* Storage() {
    // Allocate once outside the camera's internal heap. Missing diagnostics
    // must not prevent a capture if external RAM is exhausted.
    static Buffer* const storage = []() -> Buffer* {
        void* ptr = heap_caps_malloc(sizeof(Buffer), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        return ptr ? new (ptr) Buffer{} : nullptr;
    }();
    return storage;
}

inline size_t Append(char* out, size_t capacity) {
    auto* buffer = Storage();
    if (!buffer) return 0;
    size_t used = 0;
    std::lock_guard guard(mutex);
    for (size_t i = 0; i < buffer->count; ++i) {
        const auto& p = buffer->points[i];
        const int n = std::snprintf(out + used, capacity - used,
            "photo %s %u %d %u %u %u %u %u\n", p.step, p.ms, p.value,
            p.internal, p.largest, p.psram, p.largest_ext, p.stack_low);
        if (n <= 0 || static_cast<size_t>(n) >= capacity - used) break;
        used += static_cast<size_t>(n);
    }
    return used;
}
}  // namespace photo_trace

inline void PhotoTraceReset() {
    auto* buffer = photo_trace::Storage();
    if (!buffer) return;
    std::lock_guard guard(photo_trace::mutex);
    buffer->count = 0;
    buffer->start_us = esp_timer_get_time();
}

inline void PhotoTrace(const char* step, int value = -1) {
    auto* buffer = photo_trace::Storage();
    if (!buffer || !step || !*step) return;
    photo_trace::Point p{};
    for (size_t i = 0; step[i] && i + 1 < sizeof(p.step); ++i) {
        const char c = step[i];
        if (!(c >= 'a' && c <= 'z') && !(c >= 'A' && c <= 'Z') &&
            !(c >= '0' && c <= '9') && c != '_' && c != '-') return;
        p.step[i] = c;
    }
    p.value = value;
    constexpr auto internal = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    p.internal = heap_caps_get_free_size(internal);
    p.largest = heap_caps_get_largest_free_block(internal);
    p.psram = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    p.largest_ext = heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
    p.stack_low = uxTaskGetStackHighWaterMark(nullptr);
    std::lock_guard guard(photo_trace::mutex);
    p.ms = static_cast<unsigned>((esp_timer_get_time() - buffer->start_us) / 1000);
    // If a slow capture overruns the budget, preserve startup and final state.
    if (buffer->count < photo_trace::kCapacity) ++buffer->count;
    buffer->points[buffer->count - 1] = p;
}
