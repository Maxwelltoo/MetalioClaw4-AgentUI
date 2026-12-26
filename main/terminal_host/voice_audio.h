#pragma once
#include <cstdint>
#include <cstddef>
#include <vector>
#include <memory>

class AudioService;
struct ReminderPcm;
namespace agent_ui::terminal {
// Application startup only, before AudioService::Start. Does not start capture.
void VoiceInitialize(AudioService& service);
// Foreground UI owns the lease. Cancel on every exit, lock or loss of focus.
// target_samples is for bounded host capture; zero retains the foreground timer behavior.
bool VoiceRecord(std::size_t target_samples = 0);
bool VoiceReady();
bool VoiceFinish(std::vector<int16_t>& out);
bool VoicePlay(std::vector<int16_t>&& samples, std::shared_ptr<ReminderPcm> reminder = {});
bool VoicePlaying();
// Cancel the foreground recording. `restore_armed` is used by one-shot media
// capture to return the wake switch to its previous armed state.
void VoiceCancel(bool restore_armed = false);
bool VoiceArm(bool enabled);
bool VoiceTriggered();
} // namespace agent_ui::terminal
