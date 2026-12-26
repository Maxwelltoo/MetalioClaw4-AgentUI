#pragma once
#include "terminal_bindings.h"
#include <cstdint>
#include <atomic>
namespace agent_ui::terminal {
const char* SpeechControl(const char*,const char*,const char**);
enum class ServiceState { Unpaired, NoNetwork, Connecting, Online, Offline };
struct LinkHealth { ServiceState state; unsigned age; bool seen; };
struct NoticeState {
    unsigned waiting = 0;
    unsigned running = 0;
    unsigned unread = 0;
    uint64_t revision = 0;
    bool available = false;
};
LinkHealth ReadHealth();
NoticeState ReadNotices();
void InvalidateMediaSession();
void StartLink(const std::atomic<uint32_t>* station_ip);
void SetActionAppId(const char* app_id);
bool ConfigureLink(const uint8_t* config);
extern const terminal_remote_t remote;
}
