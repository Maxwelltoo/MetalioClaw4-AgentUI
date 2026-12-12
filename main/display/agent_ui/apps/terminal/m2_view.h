#pragma once
#include <stddef.h>
#include <stdint.h>

namespace agent_ui {
struct M2Result {
    bool ok;
    char detail[96];
    uint8_t* rgb;  // snapshot only; caller frees packed 720x720 RGB565 LE
    size_t size;
};
// UI task only, single flight. Input and result remain valid through done().
void M2Run(const char* op, const char* body, size_t len, int x, int y,
           M2Result* result, void (*done)());
void M2SetInitial(const char* body, size_t len);
void M2InvalidateSaved();
}  // namespace agent_ui
