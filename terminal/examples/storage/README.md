# Device and storage information

Run `node preview.mjs ../examples/storage/main.lua` in `terminal/simulator` for the simulated version. From the repository root use `python terminal/tools/terminalctl.py deploy terminal/examples/storage/main.lua` on firmware that registers these actions. Deployment replaces the saved script.

- `device.info` returns the logical LVGL display `width` and `height` in pixels. `battery` and `storage` indicate supported providers. A missing TF card does not remove support.
- `storage.info` returns FAT volume `total_kib` and `free_kib` in 1024-byte units. It reads a local VFS mount only. An absent or exported volume yields `unavailable`. Filesystem errors yield `io_error`. The operation never mounts, formats, lists or writes files.

Use `terminal.request(name, callback)` and check the acceptance flag before waiting for a callback. One request per session can be active. A blocked second submission or failure to allocate the worker returns `false, 'busy'`. A pending volume query times out after five seconds of LVGL ticks. Exit, replacement or timeout releases the session's interest in the result. An in-flight FAT operation runs to completion in the worker and may keep the volume busy. The worker cannot invoke Lua or access LVGL. Do not remove the card while it is in use.
