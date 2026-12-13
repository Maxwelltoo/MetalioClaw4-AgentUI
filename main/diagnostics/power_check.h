#pragma once

namespace diagnostics {
// Blocking diagnostics. Call from an independent worker after UI, display,
// power key and gauge startup. Never hold UI, power or board locks. Do not
// run another standby test, touch the screen or use the power key during a run.
// Starts awake and unlocked; 20 timed 15 s blackouts, ends at the lock screen.
// A failed recovery may require the physical power key. No optical sensor.
bool CheckSleep();

// Start unlocked with a stable supply, fixed brightness and idle workload.
// Allow 20 s. USB readings measure battery net flow, not USB input power.
bool CheckBattery();
}  // namespace diagnostics
