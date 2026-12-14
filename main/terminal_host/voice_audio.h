#pragma once
#include <cstdint>
#include <vector>

class AudioService;
namespace agent_ui::terminal {
// Application startup only, before AudioService::Start. Does not start capture.
void VoiceInitialize(AudioService& service);
// Foreground UI owns the lease. Cancel on every exit, lock or loss of focus.
bool VoiceRecord();
bool VoiceFinish(std::vector<int16_t>& out);
bool VoicePlay(std::vector<int16_t>&& samples);
bool VoicePlaying();
void VoiceCancel();
bool VoiceArm(bool enabled);
bool VoiceTriggered();
} // namespace agent_ui::terminal
