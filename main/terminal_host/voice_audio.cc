#include "voice_audio.h"
#include "application.h"
#include "audio_service.h"
#include "esp_heap_caps.h"
#include <algorithm>
#include <mutex>

namespace agent_ui::terminal {
namespace {
constexpr size_t kLimit = 16000 * 15;
constexpr int kFrame = 320;
enum class Mode { Idle, Armed, Recording, Ready };
struct Session {
    std::mutex mutex;
    Mode mode = Mode::Idle;
    uint32_t epoch = 0;
    uint32_t detector_epoch = 0;
    uint32_t reminder_token = 0;
    bool hit = false;
    // A one-shot host capture may temporarily take the input route while the
    // wake switch remains enabled. Restore Armed after finish/cancel; the
    // normal UI path disables Armed before calling VoiceRecord, so it keeps
    // the existing behavior.
    bool resume_armed = false;
    size_t target_samples = 0;
    int64_t deadline = 0;
    std::vector<int16_t> pcm;
} session;
AudioService* audio = nullptr;

bool Available() {
    return audio && audio->IsStarted() && !Application::GetInstance().IsLowPowerStandby();
}

// Only AudioInputTask starts/stops/feeds WakeNet. The idle barrier includes
// delivery of a local detection, so a late hit cannot belong to a new arm.
bool InputStep(AudioCodec* codec, WakeWord* detector) {
    static uint32_t active = 0;
    static uint32_t previous = 0;
    static size_t stale = 0;
    Mode mode;
    uint32_t epoch;
    {
        std::lock_guard lock(session.mutex);
        if (session.mode == Mode::Recording && esp_timer_get_time() >= session.deadline)
            session.mode = Mode::Ready;
        mode = session.mode;
        epoch = session.epoch;
    }
    if (active && (mode != Mode::Armed || active != epoch)) {
        detector->Stop();
        active = 0;
    }
    if (mode != Mode::Armed && mode != Mode::Recording) {
        if (codec->input_enabled()) codec->EnableInput(false);
        return false;
    }
    if (mode == Mode::Armed && !active) {
        detector->Start();
        active = epoch;
    }
    {
        std::lock_guard lock(session.mutex);
        if (epoch != session.epoch || mode != session.mode) return true;
        if (active) session.detector_epoch = active;
    }
    // The board keeps its duplex I2S clock running even with the logical
    // input disabled. Discard one RX ring on every change of ownership.
    if (previous != epoch) {
        stale = AUDIO_CODEC_DMA_DESC_NUM * AUDIO_CODEC_DMA_FRAME_NUM;
        previous = epoch;
    }
    std::vector<int16_t> frame;
    const size_t count = active ? detector->GetFeedSize() : kFrame;
    if (!count || !audio->ReadAudioData(frame, 16000, count)) {
        vTaskDelay(pdMS_TO_TICKS(20));
        return true;
    }
    if (stale) {
        stale -= std::min(stale, count);
        return true;
    }
    {
        std::lock_guard lock(session.mutex);
        if (epoch != session.epoch || mode != session.mode) return true;
        if (mode == Mode::Recording) {
            // MR input: first slot is mic, second is acoustic reference.
            const size_t stride = codec->input_channels();
            const size_t n = std::min(kLimit - session.pcm.size(), frame.size() / stride);
            const int64_t now = esp_timer_get_time();
            if (now <= session.deadline) {
                for (size_t i = 0; i < n; ++i) session.pcm.push_back(frame[i * stride]);
            }
            if ((session.target_samples && session.pcm.size() >= session.target_samples) ||
                (!session.target_samples && (now >= session.deadline || session.pcm.size() == kLimit)))
                session.mode = Mode::Ready;
            return true;
        }
    }
    detector->Feed(frame);
    return true;
}

void Detected() {
    std::lock_guard lock(session.mutex);
    if (session.mode != Mode::Armed || session.detector_epoch != session.epoch) return;
    session.hit = true;
    session.mode = Mode::Idle;
    audio->SignalLocalInput();
}
} // namespace

void VoiceInitialize(AudioService& service) {
    audio = &service;
    service.ConfigureLocalInput(InputStep, Detected);
}

bool VoiceRecord(std::size_t target_samples) {
    if (!Available() || !audio->IsIdle() || !audio->LocalInputAvailable()) return false;
    if (target_samples > kLimit) return false;
    if (heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) < kLimit * sizeof(int16_t)) return false;
    std::vector<int16_t> reserved;
    reserved.reserve(kLimit);
    std::lock_guard lock(session.mutex);
    if (!Available() || audio->LocalPlaying() || session.mode == Mode::Recording || session.mode == Mode::Ready) return false;
    session.resume_armed = session.mode == Mode::Armed;
    session.target_samples = target_samples;
    session.pcm.swap(reserved);
    ++session.epoch;
    session.hit = false;
    session.mode = Mode::Recording;
    const int64_t capture_us = target_samples
        ? static_cast<int64_t>((target_samples * 1000000ull + 15999) / 16000)
        : 15000000;
    // Allow the stale DMA ring to drain before declaring a bounded capture
    // ready; the normal foreground path keeps its historical 15s deadline.
    session.deadline = esp_timer_get_time() + capture_us + (target_samples ? 500000 : 0);
    audio->SignalLocalInput();
    return true;
}

bool VoiceReady() {
    std::lock_guard lock(session.mutex);
    return session.mode == Mode::Ready && Available();
}

bool VoiceFinish(std::vector<int16_t>& out) {
    out.clear();
    std::lock_guard lock(session.mutex);
    if (!Available() || (session.mode != Mode::Recording && session.mode != Mode::Ready)) return false;
    const bool resume_armed = session.resume_armed;
    session.target_samples = 0;
    session.mode = resume_armed ? Mode::Armed : Mode::Idle;
    ++session.epoch;
    out.swap(session.pcm);
    // Preserve the one-shot restoration marker if the capture completed with
    // no samples. The caller may then report failure and call VoiceCancel(true)
    // without accidentally disabling a wake switch that was armed before it.
    session.resume_armed = out.empty() ? resume_armed : false;
    audio->SignalLocalInput();
    return !out.empty();
}

bool VoiceArm(bool enabled) {
    if (!audio || (enabled && (!audio->LocalWakeAvailable() || !audio->IsIdle()))) return false;
    std::lock_guard lock(session.mutex);
    if (enabled && (!Available() || audio->LocalPlaying() || session.mode == Mode::Recording || session.mode == Mode::Ready)) return false;
    session.hit = false;
    if (!enabled && session.mode != Mode::Armed) return true;
    if (enabled && session.mode == Mode::Armed) return true;
    ++session.epoch;
    session.mode = enabled ? Mode::Armed : Mode::Idle;
    audio->SignalLocalInput();
    return true;
}

bool VoiceTriggered() {
    std::lock_guard lock(session.mutex);
    const bool hit = session.hit;
    session.hit = false;
    return hit && Available();
}

void VoiceCancel(bool restore_armed) {
    if (!audio) return;
    std::vector<int16_t> discarded;
    {
        std::lock_guard lock(session.mutex);
        ++session.epoch;
        // Application exit/standby uses the default false. A one-shot media
        // capture passes true so a previously armed wake switch is restored.
        const bool rearm = restore_armed && session.resume_armed;
        session.resume_armed = false;
        session.target_samples = 0;
        session.mode = rearm ? Mode::Armed : Mode::Idle;
        session.hit = false;
        session.pcm.swap(discarded);
        if (!audio->LocalPlaying(session.reminder_token)) audio->CancelLocalPlayback();
        audio->SignalLocalInput();
    }
}

bool VoicePlay(std::vector<int16_t>&& samples, std::shared_ptr<ReminderPcm> reminder) {
    if (!Available() || (samples.empty() && !reminder)) return false;
    std::lock_guard lock(session.mutex);
    if (!Available() || session.mode != Mode::Idle || session.hit) return false;
    if (!audio->PlayLocalPcm(std::move(samples), reminder)) return false;
    session.reminder_token = reminder ? reminder->token : 0;
    return true;
}

bool VoicePlaying() { return audio && audio->LocalPlaying(); }
} // namespace agent_ui::terminal
