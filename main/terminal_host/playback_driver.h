#pragma once

#include <cstddef>
#include <cstdint>

namespace agent_ui::terminal {
// Called synchronously by the media worker, after permission. Returns
// 0 submitted, 2 cancelled, 3 occupied, 4 invalid/unavailable.
int PlayReminder(const uint8_t* pcm, size_t bytes, bool (*cancelled)());
int VibrateReminder(unsigned ms, bool (*cancelled)());
}  // namespace agent_ui::terminal
