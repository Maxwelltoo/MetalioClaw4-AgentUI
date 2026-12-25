#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
export HOME=$PWD/home TMPDIR=$PWD/tmp XDG_CACHE_HOME=$PWD/home/.cache EMCC_CORES=${EMCC_CORES:-6}
mkdir -p "$HOME" "$TMPDIR" upstream/tools upstream/components/{common,lua_modules}
SDK=${SIM_EMSDK_DIR:-emsdk-4.0.23}
if [[ ! -f $SDK/.emscripten ]]; then
  if [[ ! -x $SDK/emsdk ]]; then curl -fsSL --retry 3 https://codeload.github.com/emscripten-core/emsdk/tar.gz/refs/tags/4.0.23 | tar xz; fi
  (cd "$SDK" && ./emsdk install 4.0.23 && ./emsdk activate 4.0.23)
fi
source "$SDK/emsdk_env.sh" >/dev/null
if [[ ! -d lua-5.4.8/src ]]; then
  curl -fsSL --retry 3 https://www.lua.org/ftp/lua-5.4.8.tar.gz -o lua.tgz
  echo '4f18ddae154e793e46eeab727c59ef1c0c0c2b744e7b94219710d76f530629ae  lua.tgz' | sha256sum -c -
  tar xf lua.tgz
fi
ref=9b23c15bc28703369b4b7fad3e810f8cb535fb59
src=${ESP_CLAW_DIR:-"$PWD/tmp/esp-claw-$ref"}
if [[ -z ${ESP_CLAW_DIR:-} && ! -f "$src/.complete" ]]; then
  curl -fsSL --retry 3 "https://codeload.github.com/espressif/esp-claw/tar.gz/$ref" | tar xz -C tmp
  touch "$src/.complete"
fi
for d in tools/lua_lvgl_web_sim components/common/esp_painter components/lua_modules/lua_module_{display,lvgl}; do
  rsync -aL "$src/$d/" "upstream/$d/"
done
# Patch the staging copy only; the pinned upstream checkout stays untouched.
python3 - <<'PY'
from pathlib import Path
root=Path('upstream')
module=root/'components/lua_modules/lua_module_lvgl/src/lua_module_lvgl.c'
body=module.read_text()
marker='    lua_lvgl_register_funcs(L, lua_lvgl_font_module_funcs);'
if body.count(marker)!=1: raise SystemExit('unexpected ESP-Claw simulator module')
module.write_text(body.replace(marker,marker+'\n    extern void metalio_bridge(lua_State *);\n    metalio_bridge(L);'))
# Keep event callbacks on the pinned binding's deferred dispatch queue.
events=module.with_name('lua_lvgl_events.c')
body=events.read_text()
marker='static const lua_lvgl_event_name_t s_event_names[] = {'
if body.count(marker)!=1: raise SystemExit('unexpected ESP-Claw event table')
body=body.replace(marker,marker+'''
    {"gesture", LV_EVENT_GESTURE},
    {"scroll", LV_EVENT_SCROLL},
    {"press_lost", LV_EVENT_PRESS_LOST},''')
# The direction is valid only during dispatch, not when Lua drains the queue.
marker='    lua_lvgl_enqueue_sub_locked(sub);'
if body.count(marker)!=1: raise SystemExit('unexpected ESP-Claw event trampoline')
events.write_text(body.replace(marker,'''    if (sub->code == LV_EVENT_GESTURE && sub->record->type == LUA_LVGL_OBJ_SCREEN) {
        lv_indev_t *dev = lv_indev_active();
        sub->record->value_cache = dev ? lv_indev_get_gesture_dir(dev) : LV_DIR_NONE;
        if (sub->record->value_cache == LV_DIR_LEFT || sub->record->value_cache == LV_DIR_RIGHT)
            lv_indev_wait_release(dev);  // A horizontal swipe must not click the button underneath.
    }
    if (sub->code == LV_EVENT_RELEASED && sub->record->type == LUA_LVGL_OBJ_SLIDER) {
        lv_indev_t *dev = lv_indev_active();
        if (dev && lv_indev_get_scroll_obj(dev)) {
            // The deferred Lua callback runs after LVGL has cleared its scroll target.
            // Deliver the same cancellation as a lost press, including preview rollback.
            for (lua_lvgl_event_sub_t *lost = sub->record->events; lost; lost = lost->next) {
                if (lost->code == LV_EVENT_PRESS_LOST && !lost->queued && !lost->dead)
                    lua_lvgl_enqueue_sub_locked(lost);
            }
            return;
        }
    }
'''+marker))
cmake=root/'tools/lua_lvgl_web_sim/CMakeLists.txt'
# The simulator's TinyTTF keeps each font size's entire source in WASM memory.
cmake.write_text(cmake.read_text()+'\ntarget_sources(esp_claw_sim PRIVATE "${PROJECT_SOURCE_DIR}/../../../bridge.c")\n'
                 +'target_link_options(esp_claw_sim PRIVATE -sINITIAL_MEMORY=67108864)\n')
PY
if [[ -n ${LVGL_DIR:-} ]]; then
  rsync -aL "$LVGL_DIR/" lvgl/
elif [[ ! -f lvgl/.complete ]]; then
  mkdir -p lvgl
  curl -fsSL --retry 3 https://codeload.github.com/lvgl/lvgl/tar.gz/refs/tags/v9.5.0 | tar xz -C lvgl --strip-components=1
  touch lvgl/.complete
fi
emcmake cmake -S upstream/tools/lua_lvgl_web_sim -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DFETCHCONTENT_SOURCE_DIR_LVGL="$PWD/lvgl" -DFETCHCONTENT_SOURCE_DIR_LUA="$PWD/lua-5.4.8"
embuilder build sdl2
ninja -C build -j "${JOBS:-8}" esp_claw_sim
