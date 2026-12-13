#pragma once
#include "terminal_bindings.h"
#include <cstdint>
#include <atomic>
namespace agent_ui::terminal {
void StartLink(const std::atomic<uint32_t>* station_ip);
bool ConfigureLink(const uint8_t* config);
extern const terminal_remote_t remote;
}
