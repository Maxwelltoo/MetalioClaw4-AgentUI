#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${LVGL_DIR:?Set LVGL_DIR to an absolute LVGL 9 source path}"
: "${LUA_DIR:?Set LUA_DIR to an absolute Lua source path containing lua.h}"
build=${1:?Supply a build directory}
cmake -S runtime -B "$build" -DLVGL_DIR="$LVGL_DIR" -DLUA_DIR="$LUA_DIR"
cmake --build "$build" --parallel "${JOBS:-8}"
export METALIO_TODAY_ASSETS="$build/today.bin"
python3 -B tools/pack_assets.py apps/today "$METALIO_TODAY_ASSETS"
ctest --test-dir "$build" --output-on-failure
"$build/session_test" examples/nas/main.lua examples/nas/clear.lua examples/battery/main.lua examples/storage/main.lua apps/nas-monitor/main.lua apps/today/main.lua apps/health/main.lua apps/magpie/main.lua apps/inbox/main.lua apps/cards/main.lua examples/smart-home/main.lua
