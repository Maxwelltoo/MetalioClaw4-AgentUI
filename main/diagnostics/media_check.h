#pragma once

namespace diagnostics {

// Explicit, synchronous calls from a worker after Application reaches Idle.
// Keep the board awake and exclude camera UI, route switches, calls and other
// media operations until return. Neither function starts at boot or saves data.
bool CheckCamera();  // First RGB preview frame only, no gallery capture.
bool CheckAudio();   // 10 s microphone, then 10 s local speaker at user volume.

}  // namespace diagnostics
