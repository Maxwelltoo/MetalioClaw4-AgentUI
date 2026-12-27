#include "playback_driver.h"

#include <algorithm>
#include <atomic>
#include <cstring>
#include <memory>

#include "application.h"
#include "audio_service.h"
#include "board.h"
#include "boards/common/audio_output_route.h"
#include "agent_ui/components/haptic_feedback.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "voice_audio.h"

namespace agent_ui::terminal {
namespace {
void WaitTick() {
    vTaskDelay(std::max<TickType_t>(1, pdMS_TO_TICKS(10)));
}
}  // namespace

int PlayReminder(const uint8_t* pcm, size_t bytes, bool (*cancelled)()) {
    constexpr size_t bytes_per_second = 16000 * sizeof(int16_t);
    if (!pcm || !bytes || bytes % sizeof(int16_t) || bytes > 30 * bytes_per_second) return 4;
    if (cancelled && cancelled()) return 2;
    auto& app = Application::GetInstance();
    auto& service = app.GetAudioService();
    auto* codec = Board::GetInstance().GetAudioCodec();
    if (!codec || !service.IsStarted() || codec->output_sample_rate() != 16000 ||
        codec->output_channels() != 1 || codec->output_volume() <= 0) return 4;
    if (!service.IsIdle() || service.IsAudioProcessorRunning() || service.IsWakeWordRunning() ||
        app.IsCodexVoiceCaptureActive() || AudioOutput_GetTarget() != AudioOutputTarget::LocalSpeaker) return 3;

    // The caller can release its transport buffer immediately on cancellation.
    // AudioOutputTask owns the second reference and checks the token every 20 ms.
    auto clip = std::make_shared<ReminderPcm>();
    clip->data.reset(static_cast<int16_t*>(heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)));
    if (!clip->data) return 4;
    std::memcpy(clip->data.get(), pcm, bytes);
    clip->count = bytes / sizeof(int16_t);
    if (cancelled && cancelled()) return 2;
    if (!VoicePlay({}, clip)) return 3;
    const auto deadline = esp_timer_get_time() + 3000000 + int64_t(bytes) * 1000000 / int64_t(bytes_per_second);
    while (service.LocalPlaying(clip->token)) {
        const bool stop = (cancelled && cancelled()) || app.IsLowPowerStandby() ||
                          codec->output_volume() <= 0 || AudioOutput_GetTarget() != AudioOutputTarget::LocalSpeaker;
        if (stop || esp_timer_get_time() >= deadline) {
            service.CancelLocalPlayback(clip->token);
            return stop ? 2 : 4;
        }
        WaitTick();
    }
    if (cancelled && cancelled()) return 2;
    if (clip->write_failed.load()) return 4;
    return clip->complete.load() ? 0 : 2;
}

int VibrateReminder(unsigned ms, bool (*cancelled)()) {
    if (ms < 50 || ms > 2000) return 4;
    if (cancelled && cancelled()) return 2;
    if (!StartReminderHaptic(ms)) return 4;
    const auto end = esp_timer_get_time() + int64_t(ms) * 1000;
    while (esp_timer_get_time() < end) {
        if (cancelled && cancelled()) {
            FinishReminderHaptic();
            return 2;
        }
        WaitTick();
    }
    if (!FinishReminderHaptic()) return 4;
    return cancelled && cancelled() ? 2 : 0;
}
}  // namespace agent_ui::terminal
