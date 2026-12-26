#pragma once

#include <cstddef>
#include <cstdint>

namespace agent_ui::terminal {

// Capture one bounded media item for the authenticated daemon worker.
// kind 1 is a JPEG still; kind 2 is 16 kHz mono signed little-endian PCM.
// Returns 0 on success, 2 when cancelled, 3 when the audio/camera resource is
// busy, and 4 for invalid input or a capture/encoding failure.
int CaptureMedia(uint8_t kind, uint8_t seconds, uint8_t* out, std::size_t capacity,
                 std::size_t* written, bool (*cancelled)(), void (*shutter)());

}  // namespace agent_ui::terminal
