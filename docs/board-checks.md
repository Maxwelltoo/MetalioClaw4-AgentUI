# Metalio Claw 4 hardware checks

Use an ESP-IDF 6.0.2 development environment and the tracked ESP32-P4 configuration. Run `idf.py -DMETALIO_DEV_SERVER=ON -DMETALIO_COMPACT=ON -DMETALIO_BOARD_CHECKS=ON build`. The last switch is off by default. CMake caches it, so explicitly set `-DMETALIO_BOARD_CHECKS=OFF` for subsequent normal builds. Use the installed partition layout. Do not flash the proposed layout as an application update.

Use one USB Serial/JTAG device, close other monitors, install `terminal/requirements.txt` and run `python tools/board/check_board.py storage` from the checkout. These tests use the local development USB console and do not require a network pairing key. Do not expose the diagnostic build on unattended hardware. Start on the unlocked home screen with other applications closed, a stable power source and no concurrent file activity. Run one command at a time. A successful test emits `end <name> ok=1`, except for cellular boot checks.

| Command | Effect and evidence |
| --- | --- |
| `storage` | Create an exclusive random temporary file on `/sdcard`, write 1 MiB, sync, unmount, mount, verify all bytes and EOF, then remove the test file. Mount failures never trigger formatting. Do not remove the card or use USB mass storage during the test. |
| `camera` | Check nonzero RGB data and dimensions of one preview frame. No file is saved. |
| `audio` | With permission, capture 10 seconds of local microphone input and play it back at the current speaker volume. Check the sample count, peak and duration. Listen to confirm sound quality. |
| `wifi` | Disconnect the station and wait for both a disconnect event and a new IP lease. Follow with `python terminal/tools/terminalctl.py status` to verify LAN traffic. |
| `cell` | With mobile data enabled and permission to use it, select external slot 0 on the NT26. This slot selection persists. Restart into cellular mode twice, check association without Wi-Fi, and establish TCP connections on port 443 to 223.5.5.5 or 1.1.1.1. No application payload. After the second successful check or a failed round the board reboots into Wi-Fi. Wait for DHCP before using the client. A later boot without a valid RTC request defaults to Wi-Fi. This checks boot recovery, not recovery from a live coverage outage. |
| `idle` | Read ten fresh battery gauge samples at idle. With VBUS present these reflect net battery flow only. |
| `battery` and `report` | Start a delayed sample, disconnect external power within 15 seconds, leave the unit awake for at least 40 seconds, then reconnect and run `report` to retrieve the last sample from RAM. Check `source=battery` and a positive `draw_mW`. |
| `sleep` | Leave the device untouched for 20 cycles of at least 15 seconds black each. Validate actual panel teardown, a distinct standby generation, wake to lock, panel presence and a completed LVGL flush and refresh. This does not measure emitted light or exercise the 10-minute deep idle threshold. |

Heap measurements include the diagnostics worker. `low` and `psram_low` are allocator low-water marks since boot. `dma_block` is the largest free internal DMA block when sampled, not a continuous minimum.

## Flash budget

`dual-ota-proposal.csv` is a planning input only. Validate offline with `python "$IDF_PATH/components/partition_table/gen_esp32part.py" --offset 0x9000 --flash-size 32MB docs/dual-ota-proposal.csv /tmp/metalio-ota-plan.bin`. Both application slots are 11 MiB. Keep the model, NVS and factory-test positions unchanged. Reserve 7 MiB for recovery resources on internal flash, 8 KiB for OTA metadata and 416 KiB for future use. Removable media can store caches and application assets, but a missing card must not prevent recovery. A migration requires a backup, a plan for the old 15 MiB resources volume, a compatible bootloader, rollback testing and explicit authorization.
