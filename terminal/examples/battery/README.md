# Battery snapshot

Run `node preview.mjs ../examples/battery/main.lua` inside `terminal/simulator` to use synthetic readings. From the repository root, `python terminal/tools/terminalctl.py deploy terminal/examples/battery/main.lua` replaces the saved script on a paired developer firmware with snapshot support.

```lua
local accepted, reason = require('terminal').request('battery.read', function(data, err)
    if not data then print(err); return end
    print(data.level, data.charging)
end)
```

Only one request is pending per Lua session. A rejected request returns `false` plus `busy` or `unsupported` without invoking the callback. An accepted read runs on a later UI tick against a cached snapshot. The callback receives `(data, nil)` or `(nil, reason)` and can start another request. Closing or replacing the session cancels pending work. The existing callback-only form remains available for the NAS demo.

`level` is a percentage, `charging` is boolean and `age_ms` gives sample age. Optional `external_power`, `voltage_mv` and signed `current_ma` are omitted when invalid. Positive current flows into the battery. USB readings do not measure the device's input power. Missing, stale or unsupported snapshots return `unavailable`, `stale` or `unsupported`. Browser data includes `simulated=true`.

This registry is restricted to local trusted scripts and nonblocking reads. It does not implement remote authorization, event subscriptions or background execution for arbitrary I/O.
