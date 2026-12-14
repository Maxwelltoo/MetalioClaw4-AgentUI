#!/bin/bash
set -eu
cd "$(dirname "$0")"
lvgl=../../../../managed_components/lvgl__lvgl
flags=(-DLV_CONF_SKIP=1 -DLV_USE_IME_PINYIN=1 -DLV_IME_PINYIN_USE_K9_MODE=0 -DLV_IME_PINYIN_CAND_TEXT_NUM=6 -DLV_IME_PINYIN_USE_DEFAULT_DICT=1 -DMETALIO_DEV_SERVER=1 -I"$lvgl" -I../core -I. -Wall -Werror)
work=$(mktemp -d)
trap 'rm -f "$work/ime.o" "$work/check"; rmdir "$work"' EXIT
cc "${flags[@]}" -c "$lvgl/src/others/ime/lv_ime_pinyin.c" -o "$work/ime.o"
g++ -std=c++17 "${flags[@]}" system_keyboard.cc -x c++ test_pinyin.cpp.in -x none "$work/ime.o" "${1:-../../../../../out/runtime-native/libnative_lvgl.a}" -lm -o "$work/check"
"$work/check"
