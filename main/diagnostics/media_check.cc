#include "media_check.h"

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <memory>
#include <mutex>
#include <vector>

#include "ai/ai_availability.h"
#include "application.h"
#include "audio/audio_codec.h"
#include "boards/common/audio_output_route.h"
#include "display/agent_ui/apps/camera/camera_capture_backend.h"
#include "display/agent_ui/apps/external_apps/external_media_service.h"
#include "display/agent_ui/apps/external_apps/external_recording_service.h"
#include "display/agent_ui/apps/external_apps/external_synth_service.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace diagnostics {
namespace {
namespace camera = agent_ui::camera;
namespace external = agent_ui::external_apps;
std::mutex check_mutex;

bool Idle() {
    auto& app = Application::GetInstance();
    return app.GetDeviceState() == kDeviceStateIdle && !app.IsLowPowerStandby() &&
           !app.IsCodexVoiceCaptureActive();
}

struct FrameStats {
    std::atomic<bool> done{false};
    int width = 0;
    int height = 0;
    bool nonzero = false;
};

bool Preview(FrameStats& result) {
    // The worker owns the backend until CSI teardown and CAM_PWDN. Stop() alone
    // emits PreviewStopped immediately, so wait for the sink to be destroyed.
    static std::weak_ptr<FrameStats> previous;
    if (!previous.expired()) return false;
    auto stats = std::make_shared<FrameStats>();
    previous = stats;
    {
        camera::CaptureBackend backend;
        if (!backend.PrepareBuffers()) return false;
        backend.SetEventSink([stats](const camera::Event& event) {
            if (stats->done.load()) return;
            if (event.status_code == camera::StatusCode::CameraStartupFailed) {
                stats->done.store(true);
                return;
            }
            if (event.type != camera::EventType::PreviewFrameReady) return;
            const auto& frame = event.frame;
            if (frame && frame->data && frame->width > 0 && frame->height > 0) {
                stats->width = frame->width;
                stats->height = frame->height;
                const size_t bytes = static_cast<size_t>(frame->width) * frame->height * 3;
                stats->nonzero = std::any_of(frame->data, frame->data + bytes,
                                             [](uint8_t b) { return b != 0; });
            }
            stats->done.store(true);
        });
        backend.Start(1);
        const auto deadline = esp_timer_get_time() + 8000000;
        while (!stats->done.load() && Idle() && esp_timer_get_time() < deadline) {
            vTaskDelay(pdMS_TO_TICKS(20));
        }
        backend.Stop();
    }
    if (stats->done.load()) {
        result.width = stats->width;
        result.height = stats->height;
        result.nonzero = stats->nonzero;
    }
    stats.reset();
    const auto deadline = esp_timer_get_time() + 3000000;
    while (!previous.expired() && esp_timer_get_time() < deadline) {
        vTaskDelay(pdMS_TO_TICKS(20));
    }
    return previous.expired() && result.nonzero && Idle();
}

class AudioFocus {
public:
    bool Acquire() {
        auto& policy = ai::Availability::Get();
        auto* recorder = external::RecordingService::Existing();
        auto* synth = external::SynthService::Existing();
        auto* media = external::MediaService::Existing();
        if (!policy.IsAvailable() || (recorder && recorder->IsActive()) ||
            (synth && synth->IsActive()) || (media && media->HasAssistantInteraction())) {
            return false;
        }
        token_ = policy.AcquireBlock("diagnostics.audio", "Local audio check");
        if (!token_) return false;
        if (media) {
            auto state = std::make_shared<std::atomic<int>>(0);
            if (media->BeginAssistantInteraction([state](bool ready) {
                    state->store(ready ? 1 : -1);
                })) {
                media_ = media;
                const auto deadline = esp_timer_get_time() + 6000000;
                while (!state->load() && esp_timer_get_time() < deadline) {
                    vTaskDelay(pdMS_TO_TICKS(20));
                }
                if (state->load() != 1) return false;
            } else if (media->HasAssistantInteraction()) {
                return false;
            }
        }
        return Idle();
    }

    ~AudioFocus() {
        if (media_) media_->EndAssistantInteraction(true);
        if (token_) {
            ai::Availability::Get().ReleaseBlock(token_);
            Application::GetInstance().GetAudioService().RefreshInputRoutes();
        }
    }

private:
    ai::Availability::Token token_ = 0;
    external::MediaService* media_ = nullptr;
};

constexpr int kRate = 16000;
constexpr int kChunk = 320;
constexpr int kSamples = 10 * kRate;
struct AudioStats {
    int recorded = 0;
    int submitted = 0;
    int peak = 0;
    int play_ms = 0;
};

// The P4 slave I2S driver retries writes indefinitely if the external clock
// disappears. Close its software gate on timeout and reopen it after Write exits.
struct OutputDeadline {
    AudioCodec* codec;
    std::atomic<bool> fired{false};
    static void Timeout(void* arg) {
        auto* guard = static_cast<OutputDeadline*>(arg);
        guard->codec->SetOutputTransportEnabled(false);
        guard->fired.store(true);
    }
};

bool Loopback(AudioCodec& codec, AudioService& audio, AudioStats& stats) {
    // Read the mic slot directly. The normal AFE recording tap also feeds the
    // network encoder, and ReadAudioData can feed the network audio debugger.
    std::unique_ptr<int16_t, decltype(&heap_caps_free)> pcm(
        static_cast<int16_t*>(heap_caps_malloc(kSamples * sizeof(int16_t),
                                              MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)),
        heap_caps_free);
    if (!pcm) return false;
    std::vector<int16_t> chunk(kChunk * 2);
    const auto ready = [&] {
        return Idle() && audio.IsStarted() && !audio.IsAudioProcessorRunning() &&
               !audio.IsWakeWordRunning() && AudioOutput_GetTarget() == AudioOutputTarget::LocalSpeaker;
    };
    const auto start = esp_timer_get_time();
    while (stats.recorded < kSamples) {
        if (!ready() || esp_timer_get_time() - start > 13000000) return false;
        if (!codec.input_enabled()) codec.EnableInput(true);
        std::fill(chunk.begin(), chunk.end(), 0);
        if (!codec.InputData(chunk)) return false;
        for (int i = 0; i < kChunk; ++i) {
            const int sample = chunk[i * 2];  // odd slot is the echo reference
            pcm.get()[stats.recorded++] = static_cast<int16_t>(sample);
            stats.peak = std::max(stats.peak, sample < 0 ? -sample : sample);
        }
    }
    if (!stats.peak || !ready() || esp_timer_get_time() - start < 9000000) return false;
    OutputDeadline guard{&codec};
    esp_timer_create_args_t args{};
    args.callback = OutputDeadline::Timeout;
    args.arg = &guard;
    args.name = "check_audio";
    esp_timer_handle_t timer = nullptr;
    if (esp_timer_create(&args, &timer) != ESP_OK) return false;
    if (esp_timer_start_once(timer, 13000000) != ESP_OK) {
        esp_timer_delete(timer);
        return false;
    }
    codec.EnableOutput(true);
    chunk.resize(kChunk);
    const auto playing = esp_timer_get_time();
    while (stats.submitted < kSamples && ready() && !guard.fired.load()) {
        std::copy_n(pcm.get() + stats.submitted, kChunk, chunk.begin());
        codec.OutputData(chunk);
        stats.submitted += kChunk;
    }
    stats.play_ms = static_cast<int>((esp_timer_get_time() - playing) / 1000);
    if (esp_timer_stop(timer) != ESP_OK) {
        // Expiry removes the timer before invoking the callback. Keep its
        // argument alive and wait for the gate operation to finish.
        while (!guard.fired.load()) vTaskDelay(1);
        codec.SetOutputTransportEnabled(true);
    }
    esp_timer_delete(timer);
    if (guard.fired.load() || stats.submitted != kSamples || stats.play_ms < 9000) return false;
    vTaskDelay(pdMS_TO_TICKS(120));  // drain six 240-frame DMA descriptors
    return ready();
}

bool RunAudio(AudioStats& stats) {
    auto& audio = Application::GetInstance().GetAudioService();
    auto* codec = Board::GetInstance().GetAudioCodec();
    if (!codec || !audio.IsStarted() || !audio.IsIdle() || audio.IsAudioProcessorRunning() ||
        codec->input_sample_rate() != kRate || codec->output_sample_rate() != kRate ||
        codec->input_channels() != 2 || !codec->input_reference() ||
        codec->output_channels() != 1 || codec->output_volume() <= 0 ||
        AudioOutput_GetTarget() != AudioOutputTarget::LocalSpeaker) return false;
    AudioFocus focus;
    if (!focus.Acquire() || !audio.IsIdle() || audio.IsAudioProcessorRunning()) return false;
    const bool input = codec->input_enabled();
    const bool output = codec->output_enabled();
    audio.SetExternalPlaybackActive(true);  // suspend wake input and hold local output
    const bool ok = Loopback(*codec, audio, stats);
    codec->EnableInput(input);
    codec->EnableOutput(output);
    audio.SetExternalPlaybackActive(false);
    return ok;
}
}  // namespace

bool CheckCamera() {
    std::unique_lock<std::mutex> lock(check_mutex, std::try_to_lock);
    FrameStats frame;
    const bool ok = lock.owns_lock() && Idle() && Preview(frame);
    ESP_LOGI("BoardCheck", "camera ok=%d width=%d height=%d nonzero=%d",
             ok, frame.width, frame.height, frame.nonzero);
    return ok;
}

bool CheckAudio() {
    std::unique_lock<std::mutex> lock(check_mutex, std::try_to_lock);
    AudioStats stats;
    const bool ok = lock.owns_lock() && Idle() && RunAudio(stats);
    ESP_LOGI("BoardCheck", "audio ok=%d samples=%d peak=%d submitted=%d play_ms=%d",
             ok, stats.recorded, stats.peak, stats.submitted, stats.play_ms);
    return ok;
}
}  // namespace diagnostics
