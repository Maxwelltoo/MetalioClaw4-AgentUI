#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
export HOME=$PWD/home TMPDIR=$PWD/tmp XDG_CACHE_HOME=$PWD/home/.cache EMCC_CORES=${EMCC_CORES:-6}
mkdir -p "$HOME" "$TMPDIR" upstream/tools upstream/components/{common,lua_modules}
SDK=emsdk-4.0.23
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
