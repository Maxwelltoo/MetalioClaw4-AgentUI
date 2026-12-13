# Terminal development

Keep the application runtime independently buildable in this repository. The C runtime owns one Lua session and uses the LVGL owner supplied by the host. See [native build](runtime/README.md). The firmware's `main/terminal_host` owns USB pairing and LAN deployment. AgentUI owns navigation, frame completion and script switching. `tools/board` at the repository root contains device diagnostics. The development transport still uses the existing USB tokens, command numbers, diagnostic markers and NVS namespace for compatibility.

## From the repository root

- Run `bash terminal/tests/native.sh /tmp/terminal-native` with absolute `LVGL_DIR` and `LUA_DIR` environment variables. This builds the native tests and exercises both [embedded](examples/nas/main.lua) and [alternate](examples/nas/clear.lua) examples. No device is required.
- In `terminal/simulator`, run `bash build.sh` once, then `bash test.sh` or `node preview.mjs`. Browser preview runs the embedded example on ESP-Claw WASM with a separate Lua host. The native test exercises the board's C bindings.
- Install `python -m pip install -r terminal/requirements.txt` in a local environment. Run `python terminal/tools/terminalctl.py status` on the machine attached to USB. `deploy` and `watch` accept a Lua path and default to the alternate example. `test` resets the saved script and performs 30 replacements, leaves the alternate example installed, and writes to `terminal/results/`.
- In an initialized P4 IDF environment use `idf.py -DMETALIO_DEV_SERVER=ON -DMETALIO_COMPACT=ON -DMETALIO_BOARD_CHECKS=OFF build`. For offline UI smoke mode set `METALIO_DEV_SERVER=OFF` and `METALIO_OFFLINE_SMOKE=ON`. The developer mode wins when both are on. Old `METALIO_M2` and `METALIO_M1_OFFLINE` values only seed defaults on first configuration. Use the new names once the cache exists.

See [hardware checks](../docs/board-checks.md) and [Agent communication research](../docs/agent-device-design.md). No production NAS transport is enabled.
