#pragma once
#include <stddef.h>
#include <stdint.h>

namespace agent_ui {
struct TerminalResult {
    bool ok;
    char detail[96];
    uint8_t* rgb;  // snapshot only; caller frees packed 720x720 RGB565 LE
    size_t size;
};
// UI task only, single flight. Input and result remain valid through done().
void RunTerminalCommand(const char* op, const char* body, size_t len, int x, int y,
           TerminalResult* result, void (*done)());
void SetInitialScript(const char* body, size_t len);
void InvalidateSavedScript();
}  // namespace agent_ui
