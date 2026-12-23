# Lua application runtime

This directory owns the single Lua session, widget lifetime, LVGL event queue and resource limits. It depends on C, Lua and LVGL 9. Keep ESP-IDF, AgentUI navigation, storage, transport and sample data in the host. The host supplies the LVGL parent, runs the UI thread and chooses memory allocation and the current demo reply provider. The reply hook runs on the UI thread. Never call a blocking device or network API from it. It is a temporary demo seam, not an application protocol.

## Widget and input contract

One session owns up to 76 widget handles including its screen. Reuse a fixed number of rows in a vertical container. Register `container:on('scroll', fn)` once and read the current `scroll_y()` inside the callback. Pending notifications for the same container coalesce. `screen:on('left', fn)` and `screen:on('right', fn)` receive horizontal gestures and consume the release. Vertical motion remains with LVGL.

Use `widget:show(boolean)` on non-screen objects. Labels support `align` and `ellipsis` in `set_style`. The `number` font uses the large bold face on the board. `lv.arc(screen, options)` accepts a fixed size and an integer `value` from 0 through 100. Set the track and indicator with `bg_color` and `text_color`. `image:scale(n)` takes 32 through 1024, with 256 at natural size and the top left corner fixed. The decoded image budget remains 288 KiB.

`terminal.percent(text)` returns the integer part of a final percentage token in the range 0 through 100. `terminal.temperatures(text)` splits a collector range such as `-18 ~ 1 C` into two integers. Both return nil for invalid input.

## Read-only data

Use `terminal.request('data.demo', callback)` for a snapshot and `terminal.query('demo', {view='devices', limit=8}, callback)` for a page. Check for `terminal.query` on older firmware. The two calls share a single pending slot. See the [query contract](../../docs/data-query.md) for filters, continuation and error handling. Enable `-DTEST_QUERY_BRIDGE=ON` on Linux to exercise the real daemon with an in-memory LVGL display and synthetic collector.

## Native check

From this directory, with a compiler, CMake, upstream LVGL and Lua sources available, run the following. `LUA_DIR` is the directory containing `lua.h` and the C sources. `LVGL_DIR` contains `lvgl.h` and `src/`. The test build uses default LVGL settings and an in-memory display.

```sh
cmake -S . -B /tmp/terminal-test -DLVGL_DIR="$LVGL_DIR" -DLUA_DIR="$LUA_DIR"
cmake --build /tmp/terminal-test --parallel
ctest --test-dir /tmp/terminal-test --output-on-failure
```

The native check exercises the same binding source as firmware. The ESP-Claw browser simulator uses a different implementation. Passing native tests does not certify rendering parity, board allocation, or a sandbox for untrusted code.

Keep this module in the firmware repository while the host contract changes alongside applications. Revisit separate versioning when a second independent consumer needs to pin a release, the host API has compatibility tests, and both sides can upgrade independently. A future split should keep the board adapters with the firmware.
