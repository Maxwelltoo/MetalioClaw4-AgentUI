#pragma once
#include "terminal_bindings.h"
#include <cstdint>
#include <atomic>
namespace agent_ui::terminal {
const char* SpeechControl(const char*,const char*,const char**);
enum class ServiceState { Unpaired, NoNetwork, Connecting, Online, Offline };
struct LinkHealth { ServiceState state; unsigned age; bool seen; };
LinkHealth ReadHealth();
void StartLink(const std::atomic<uint32_t>* station_ip);
void SetActionAppId(const char* app_id);
bool ConfigureLink(const uint8_t* config);
extern const terminal_remote_t remote;
}
