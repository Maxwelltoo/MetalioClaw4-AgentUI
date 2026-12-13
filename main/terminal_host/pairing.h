#pragma once

#include <cstdint>

namespace agent_ui::terminal {

// Call once from Application::Start after NVS and the default event loop are
// available, instead of Board::StartNetwork(). Select Wi-Fi before Board init.
// With no saved network use Settings > Network > Wi-Fi > Scan on the device.
// A successful manual connection saves the network and reboots the board.
void StartPairingWifi();

// RAM only. Set over physical USB by the development client after reboot:
// M2PAIR1:<64 hex digits>\n. M2IP?\n only queries the current station address.
// Both successful commands reply M2_IP=<IPv4> (0.0.0.0 while disconnected).
// Called from task context. Zero the caller's copy immediately after use.
// A false result must never be treated as a valid all-zero key.
bool CopySessionKey(uint8_t out[32]);

}  // namespace agent_ui::terminal
