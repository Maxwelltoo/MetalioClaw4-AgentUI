#pragma once

#include <cstdint>
#include "lvgl.h"

namespace agent_ui::terminal {

// LVGL owner only. Initialize once with a mounted display.
void InitMediaUi();
void DrawMediaSettings(lv_obj_t* page);

// Low byte: automatic bits 0/1/4/5. High byte: deny bits 0..3 in the same order.
uint16_t MediaPolicySnapshot();
// On success, call FinishMediaPolicyReset after writing or abandoning the new pairing.
bool ResetMediaPolicy();
void FinishMediaPolicyReset();

// Persisted device preferences. Bit 0: photos, bit 1: microphone.
uint8_t MediaAutoFlags();
// Bit 4: speaker, bit 5: vibration. Both default to denied.
uint8_t ReminderFlags();

// One worker owns the transaction. kind = 1 (photo), 2 (recording),
// 4 (playback, rounded up to whole seconds), or 5 (one vibration).
// Returns 0 on grant (capture waits for a visible indicator), 1 denied, 2 cancelled,
// 3 busy, 4 unavailable, 5 timed out. Poll throughout capture and upload.
int AwaitMediaPermission(uint8_t kind, uint8_t seconds);
bool MediaUiCancelled();
void FinishMediaUi();

}  // namespace agent_ui::terminal
