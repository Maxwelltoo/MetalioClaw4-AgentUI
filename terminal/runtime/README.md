# Lua application runtime

This directory owns the single Lua session, widget lifetime, LVGL event queue and resource limits. It depends on C, Lua and LVGL 9. Keep ESP-IDF, AgentUI navigation, storage, transport and sample data in the host. The host supplies the LVGL parent, runs the UI thread and chooses memory allocation and the current demo reply provider. The reply hook runs on the UI thread. Never call a blocking device or network API from it. It is a temporary demo seam, not an application protocol.

## Native check

From this directory, with a compiler, CMake, upstream LVGL and Lua sources available, run the following. `LUA_DIR` is the directory containing `lua.h` and the C sources. `LVGL_DIR` contains `lvgl.h` and `src/`. The test build uses default LVGL settings and an in-memory display.

```sh
cmake -S . -B /tmp/terminal-test -DLVGL_DIR="$LVGL_DIR" -DLUA_DIR="$LUA_DIR"
cmake --build /tmp/terminal-test --parallel
ctest --test-dir /tmp/terminal-test --output-on-failure
```

The native check exercises the same binding source as firmware. The ESP-Claw browser simulator uses a different implementation. Passing native tests does not certify rendering parity, board allocation, or a sandbox for untrusted code.

Keep this module in the firmware repository while the host contract changes alongside applications. Revisit separate versioning when a second independent consumer needs to pin a release, the host API has compatibility tests, and both sides can upgrade independently. A future split should keep the board adapters with the firmware.
