#!/usr/bin/env bash
# Run the actual catalog implementation against a single-writer NVS stub.
set -euo pipefail
cd "$(dirname "$0")/../.."
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
mkdir "$tmp/freertos"
touch "$tmp/esp_heap_caps.h" "$tmp/freertos/FreeRTOS.h" "$tmp/freertos/semphr.h" "$tmp/nvs.h"
"${CXX:-g++}" -std=c++17 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined -no-pie -I"$tmp" terminal/tests/catalog.cc -o "$tmp/test"
"$tmp/test"
