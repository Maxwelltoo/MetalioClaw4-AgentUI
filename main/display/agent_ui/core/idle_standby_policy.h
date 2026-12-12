#pragma once

#include <cstdint>

namespace agent_ui {

// External-power fact for the automatic idle-standby decision. It is derived
// only from a cached BatterySnapshot; kUnknown means "not measured", never
// "no power".
enum class ExternalPowerState : uint8_t {
    kUnknown = 0,
    kPresent,
    kDisconnected,
};

// A snapshot only tells the truth while it is fresh and its charger/VBUS read
// succeeded. Anything else keeps the previous, safe answer: unknown.
constexpr ExternalPowerState ClassifyExternalPower(bool snapshot_available, bool fresh,
                                                   bool external_power_valid,
                                                   bool external_power) {
    if (!snapshot_available || !fresh || !external_power_valid) {
        return ExternalPowerState::kUnknown;
    }
    return external_power ? ExternalPowerState::kPresent
                          : ExternalPowerState::kDisconnected;
}

// Automatic standby is permitted only when the timeout expired *and* a current
// measurement positively established that no external supply is attached.
constexpr bool ShouldEnterAutomaticStandby(bool timeout_expired,
                                          ExternalPowerState state) {
    return timeout_expired && state == ExternalPowerState::kDisconnected;
}

// While a supply is attached (or its state cannot be established) the idle
// clock is held back, which also keeps the development loop awake.
constexpr bool ShouldHoldAwakeForExternalPower(ExternalPowerState state) {
    return state != ExternalPowerState::kDisconnected;
}

static_assert(!ShouldEnterAutomaticStandby(false, ExternalPowerState::kDisconnected),
              "an unexpired timeout must never enter standby");
static_assert(!ShouldEnterAutomaticStandby(true, ExternalPowerState::kPresent),
              "attached external power must suppress automatic standby");
static_assert(!ShouldEnterAutomaticStandby(true, ExternalPowerState::kUnknown),
              "unknown external power must suppress automatic standby");
static_assert(ShouldEnterAutomaticStandby(true, ExternalPowerState::kDisconnected),
              "a known battery-only supply may enter automatic standby");
static_assert(ShouldHoldAwakeForExternalPower(ExternalPowerState::kPresent) &&
                  ShouldHoldAwakeForExternalPower(ExternalPowerState::kUnknown) &&
                  !ShouldHoldAwakeForExternalPower(ExternalPowerState::kDisconnected),
              "the idle clock is held only while power state is not known absent");
static_assert(ClassifyExternalPower(false, true, true, true) ==
                  ExternalPowerState::kUnknown,
              "a missing snapshot is unknown");
static_assert(ClassifyExternalPower(true, false, true, false) ==
                  ExternalPowerState::kUnknown,
              "a stale snapshot is unknown");
static_assert(ClassifyExternalPower(true, true, false, false) ==
                  ExternalPowerState::kUnknown,
              "an invalid VBUS reading is unknown");
static_assert(ClassifyExternalPower(true, true, true, true) ==
                  ExternalPowerState::kPresent,
              "a fresh valid reading can report external power");
static_assert(ClassifyExternalPower(true, true, true, false) ==
                  ExternalPowerState::kDisconnected,
              "a fresh valid reading can report battery-only power");

}  // namespace agent_ui
