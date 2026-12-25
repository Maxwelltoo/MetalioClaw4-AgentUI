# Lua application runtime

This directory owns the single Lua session, widget lifetime, LVGL event queue and resource limits. It depends on C, Lua and LVGL 9. Keep ESP-IDF, AgentUI navigation, storage, transport and sample data in the host. The host supplies the LVGL parent, runs the UI thread and chooses memory allocation and the current demo reply provider. The reply hook runs on the UI thread. Never call a blocking device or network API from it. It is a temporary demo seam, not an application protocol.

## Widget and input contract

One session owns up to 160 widget handles including its screen. On ESP the handle table lives in PSRAM for the session. Twelve rows with eleven handles each leave 28 handles for the screen, viewport, navigation and dialogs. The Lua heap limit remains 128 KiB. Reuse a fixed number of rows in a vertical container. Register `container:on('scroll', fn)` once and read the current `scroll_y()` inside the callback. Pending notifications for the same container coalesce. `screen:on('left', fn)` and `screen:on('right', fn)` receive horizontal gestures and consume the release. Vertical motion remains with LVGL.

Use `widget:show(boolean)` on non-screen objects. Labels support `align` and `ellipsis` in `set_style`. The `number` font uses the large bold face on the board. `lv.arc(screen, options)` accepts a fixed size and an integer `value` from 0 through 100. Set the track and indicator with `bg_color` and `text_color`. `image:scale(n)` takes 32 through 1024, with 256 at natural size and the top left corner fixed. The decoded image budget remains 288 KiB.

`terminal.percent(text)` returns the integer part of a final percentage token in the range 0 through 100. `terminal.temperatures(text)` splits a collector range such as `-18 ~ 1 C` into two integers. Both return nil for invalid input.

## M8.8 interactive controls

The [controls demo](../examples/controls-demo/README.md) is a runnable example. Check `lv.slider`, `lv.switch` and `t.foreground` before `require('controls')` on installations that might have older firmware. The host embeds and caches the module on first use within the same Lua heap. There is no file loader. The simulator consumes the same source.

```lua
local lv,t=require('lvgl'),require('terminal')
lv.init()
local s=lv.create_screen()
local ui=require('controls')
local level=lv.slider(s,{x=70,y=150,w=580,h=22,value=30})
local enabled=lv.switch(s,{x=550,y=210,w=106,h=54,value=true})
local value=lv.label(s,{x=48,y=210,w=320,h=52,text='30%'})
level:on('preview',function(v) value:set_text(v..'%') end)
level:on('commit',function(v) value:set_text('Selected '..v..'%') end)
enabled:on('commit',function(on) level:show(on) end)
s:load()
```

When `lv.scroll_controls == true`, a vertical container accepts `lv.slider(view, opts)` and `lv.switch(view, opts)` alongside labels, buttons, images and bars. On older hosts keep the controls on the screen. Use horizontal sliders in vertical lists. A vertical drag starting on a control scrolls the list without committing. A horizontal slider drag stays on the slider. Ordinary buttons allow horizontal screen gestures and suppress the click when a gesture handler consumes the release.

For both parents, use positive fixed dimensions. A slider uses integers 0..100 and a switch uses booleans. Read `:get_value()` and synchronize with `:set_value(v)`. Silent synchronization returns false while a slider is being dragged. `bg_color` paints the track and `text_color` the active color. Leave 20 px around sliders and 8 px around switches for touch. Horizontal drags on these controls stay out of screen navigation. Use one listener per event. Preview notifications can coalesce. Releasing at the original value has no commit. A track tap can produce preview then commit. Lost presses cancel. Use preview for local feedback only. Release and switch changes are user intent, with no automatic network call.

- `ui.selector(s,{x=34,y=300,w=652,h=72,items={'A','B','C'},value=1,change=fn})` uses one button per option, 2..5 labels. `fn(index)` runs once per changed selection. Indices start at 1. `:set_value(index)`, `:get_value()` and `:show(bool)` are silent.
- `ui.list(s,{x=34,y=390,w=652,h=78,rows=2,select=fn})` allocates three widgets per row, up to 12 rows. `h` is row height, gaps are 8 px. `:set_items({{text='Title',value='42%',id='a'}})` replaces the page in place and hides unused rows. `fn(item,index)` receives the current row and page-local index. Use `:show(bool)` for page switches. Keep IDs in the data. Use ordinary labels for externally supplied text.
- Create `local dialog=ui.confirm(s)` last. Its six reusable widgets cover app content below the system bar. `dialog:open(title,body,fn)` returns false and `busy` if already open or the keyboard is visible. `fn(accepted)` runs once after dismissal. `:cancel()` dismisses with false. Keep text short enough to read in full. Guard any app-level gestures and asynchronous navigation with `dialog:active()`. For protected actions retain the [prepare and confirm protocol](../../docs/action-channel-design.md), expiry checks and state readback.
- `local w,err=ui.watch('controls-demo',{view='presets',limit=2},15,fn)` observes a first page by polling every 15..3600 seconds. `fn(page,err)` sees new snapshot revisions, changed errors and recovery. Revisions may change when the cache expires even for identical rows. The app's single `t.every` slot drives the observer for the session. `w:stop()` ignores late replies and allows a replacement watch. Busy requests take priority over a new poll. `t.foreground()` suppresses polls and delivery in standby. On return polling resumes. The observer never sends Inbox receipts or notifications and does not run after exit. Server push and background subscriptions are outside this API.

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
