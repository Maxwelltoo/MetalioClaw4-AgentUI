#include "audio_output_route.h"

#include <mutex>
#include "IOExpander.hpp"
#include "esp_log.h"
#include "esp_timer.h"
#include "settings.h"

namespace {
constexpr const char* TAG = "AudioRoute";
constexpr const char* kNamespace = "audio";
constexpr const char* kTargetKey = "output_target";
// Six 240-frame DMA buffers at 16 kHz drain in 90 ms. Keep a small margin
// across adjacent PCM writes without holding the PA for the codec idle timeout.
constexpr int64_t kDrainUs = 140000;
std::mutex route_lock;
bool s_loaded = false;
bool s_codec_enabled = false;
bool s_standby = false;
bool s_muted = false;
bool s_transport = true;
bool s_pa = false;
bool s_writing = false;
int64_t s_deadline = 0;
esp_timer_handle_t s_timer = nullptr;
bool s_armed = false;
AudioOutputTarget s_target = AudioOutputTarget::LocalSpeaker;
AudioOutputVolumeChangeHandler s_volume_change_handler = nullptr;
void* s_volume_change_context = nullptr;
AudioOutputCodecChangeHandler s_codec_change_handler = nullptr;
void* s_codec_change_context = nullptr;

void EnsureLoaded() {
    if (s_loaded) return;
    Settings settings(kNamespace, false);
    if (settings.GetInt(kTargetKey, 0) == static_cast<int>(AudioOutputTarget::BluetoothSpeaker))
        s_target = AudioOutputTarget::BluetoothSpeaker;
    s_loaded = true;
}

bool SetPa(bool enable) {
    if (s_pa == enable) return true;
    if (IOExpander::getInstance().setLevel(IOExpander::Pin::PA, enable) != ESP_OK) {
        ESP_LOGW(TAG, "PA write failed: %d", enable);
        return false;
    }
    s_pa = enable;
    ESP_LOGI(TAG, "target=%s codec=%d standby=%d pa=%d",
             s_target == AudioOutputTarget::LocalSpeaker ? "local" : "bluetooth",
             s_codec_enabled ? 1 : 0, s_standby ? 1 : 0, enable ? 1 : 0);
    return true;
}

bool Arm(int64_t delay_us) {
    if (!s_armed) s_armed = esp_timer_start_once(s_timer, delay_us) == ESP_OK;
    return s_armed;
}

void ClosePa() {
    s_writing = false;
    s_deadline = 0;
    if (!SetPa(false)) Arm(500000); // retry a transient I2C failure
}

void Drain(void*) {
    std::lock_guard lock(route_lock);
    s_armed = false;
    if (!s_pa || s_writing) return;
    const int64_t remaining = s_deadline - esp_timer_get_time();
    if (remaining > 0 && Arm(remaining)) return;
    ClosePa();
}
}  // namespace

AudioOutputTarget AudioOutput_GetTarget() {
    std::lock_guard lock(route_lock);
    EnsureLoaded();
    return s_target;
}

void AudioOutput_SetTarget(AudioOutputTarget target, bool persist) {
    std::lock_guard lock(route_lock);
    EnsureLoaded();
    if (target != s_target) ClosePa();
    s_target = target;
    if (persist) {
        Settings settings(kNamespace, true);
        settings.SetInt(kTargetKey, static_cast<int>(target));
    }
}

void AudioOutput_SetCodecEnabled(bool enabled) {
    std::unique_lock lock(route_lock);
    EnsureLoaded();
    s_codec_enabled = enabled;
    if (!enabled) ClosePa();
    const auto handler = s_codec_change_handler;
    auto* context = s_codec_change_context;
    const auto target = s_target;
    lock.unlock(); // The Bluetooth handler may re-enter routing or the codec.
    if (handler) handler(enabled, target, context);
}

void AudioOutput_SetStandby(bool standby) {
    std::lock_guard lock(route_lock);
    s_standby = standby;
    if (standby) ClosePa();
}

void AudioOutput_SetTransport(bool enabled) {
    std::lock_guard lock(route_lock);
    s_transport = enabled;
    if (!enabled) ClosePa();
}

bool AudioOutput_BeginWrite(int volume, bool& warmup) {
    std::lock_guard lock(route_lock);
    warmup = false;
    EnsureLoaded();
    if (s_target != AudioOutputTarget::LocalSpeaker || volume <= 0 || s_muted) return true;
    if (!s_codec_enabled || s_standby || !s_transport) return false;
    if (!s_timer) {
        esp_timer_create_args_t args{};
        args.callback = Drain;
        args.name = "pa_drain";
        if (esp_timer_create(&args, &s_timer) != ESP_OK) return false;
    }
    warmup = !s_pa;
    if (!SetPa(true)) return false;
    s_writing = true;
    return true;
}

void AudioOutput_EndWrite() {
    std::lock_guard lock(route_lock);
    if (!s_writing) return; // muted, routed away, or already shut down
    s_writing = false;
    s_deadline = esp_timer_get_time() + kDrainUs;
    if (!Arm(kDrainUs)) ClosePa();
}

void AudioOutput_SetVolumeChangeHandler(AudioOutputVolumeChangeHandler handler,
                                        void* context) {
    std::lock_guard lock(route_lock);
    s_volume_change_handler = handler;
    s_volume_change_context = context;
}

void AudioOutput_SetCodecChangeHandler(AudioOutputCodecChangeHandler handler,
                                       void* context) {
    std::lock_guard lock(route_lock);
    s_codec_change_handler = handler;
    s_codec_change_context = context;
}

void AudioOutput_NotifyVolumeChanged(int volume) {
    std::unique_lock lock(route_lock);
    s_muted = volume <= 0;
    if (s_muted) ClosePa();
    const auto handler = s_volume_change_handler;
    auto* context = s_volume_change_context;
    lock.unlock();
    if (handler) handler(volume, context);
}
