#pragma once
#include "terminal_bindings.h"
#include <cstdint>
#include <atomic>
namespace agent_ui::terminal {
const char* SpeechControl(const char*,const char*,const char**);
void StartLink(const std::atomic<uint32_t>* station_ip);
bool ConfigureLink(const uint8_t* config);
extern const terminal_remote_t remote;
}
