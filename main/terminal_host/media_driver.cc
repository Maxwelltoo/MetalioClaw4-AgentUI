#include "media_driver.h"

#include "voice_audio.h"

#include <algorithm>
#include <cstring>
#include <mutex>
#include <vector>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_timer.h"

namespace agent_ui::terminal {
using Cancelled = bool (*)();
using Shutter = void (*)();

// Defined by the board camera backend. A weak declaration keeps host-only
// developer builds linkable while returning a bounded failure without camera.
extern bool CaptureStillJpeg(uint8_t* out, std::size_t capacity, std::size_t* written,
                             Cancelled cancelled, Shutter shutter) __attribute__((weak));

namespace {
constexpr int kOk = 0;
constexpr int kCancelled = 2;
constexpr int kBusy = 3;
constexpr int kFailed = 4;
constexpr uint8_t kCamera = 1;
constexpr uint8_t kAudio = 2;
constexpr std::size_t kPcmBytesPerSecond = 32000;
constexpr std::size_t kMaxPhoto = 512 * 1024;
constexpr uint8_t kMaxSeconds = 15;

// Implemented by the board camera backend. Keeping the declaration weak lets
// the host developer build without a camera board while preserving a bounded
// failure result instead of a link-time dependency.
std::mutex capture_mutex;

bool IsCancelled(Cancelled cancelled) {
    return cancelled != nullptr && cancelled();
}

int CaptureAudio(uint8_t seconds, uint8_t* out, std::size_t capacity,
                 std::size_t* written, Cancelled cancelled) {
    if (seconds < 1 || seconds > kMaxSeconds || capacity < seconds * kPcmBytesPerSecond)
        return kFailed;
    const std::size_t expected = seconds * kPcmBytesPerSecond;
    if (!VoiceRecord(seconds * 16000u)) return kBusy;

    const int64_t deadline = esp_timer_get_time() + static_cast<int64_t>(seconds + 2) * 1000000;
    while (esp_timer_get_time() < deadline && !VoiceReady()) {
        if (IsCancelled(cancelled)) {
            VoiceCancel(true);
            return kCancelled;
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
    if (IsCancelled(cancelled)) {
        VoiceCancel(true);
        return kCancelled;
    }
    if (!VoiceReady()) {
        VoiceCancel(true);
        return kFailed;
    }

    std::vector<int16_t> samples;
    if (!VoiceFinish(samples)) {
        // This also covers low-power/empty capture paths. VoiceFinish preserves
        // the armed marker when it already restored Armed, so this is safe and
        // releases any still-owned input session.
        VoiceCancel(true);
        return kFailed;
    }
    const std::size_t bytes = std::min(expected, samples.size() * sizeof(int16_t));
    if (bytes != expected) return kFailed;
    std::memcpy(out, samples.data(), bytes);
    *written = bytes;
    return kOk;
}

}  // namespace

int CaptureMedia(uint8_t kind, uint8_t seconds, uint8_t* out, std::size_t capacity,
                 std::size_t* written, bool (*cancelled)(), void (*shutter)()) {
    if (written == nullptr) return kFailed;
    *written = 0;
    if (out == nullptr || (kind != kCamera && kind != kAudio) ||
        (kind == kAudio && (seconds < 1 || seconds > kMaxSeconds))) return kFailed;
    std::unique_lock lock(capture_mutex, std::try_to_lock);
    if (!lock.owns_lock()) return kBusy;
    if (IsCancelled(cancelled)) return kCancelled;
    if (kind == kAudio)
        return CaptureAudio(seconds, out, capacity, written, cancelled);
    if (capacity == 0 || capacity > kMaxPhoto || CaptureStillJpeg == nullptr) return kFailed;
    if (CaptureStillJpeg(out, capacity, written, cancelled, shutter) &&
        *written > 0)
        return kOk;
    *written = 0;
    return IsCancelled(cancelled) ? kCancelled : kFailed;
}

}  // namespace agent_ui::terminal
