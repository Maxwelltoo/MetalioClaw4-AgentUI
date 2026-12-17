#!/usr/bin/env bash
# Run the actual catalog implementation against a single-writer NVS stub.
set -euo pipefail
cd "$(dirname "$0")/../.."
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
mkdir "$tmp/freertos"
touch "$tmp/esp_heap_caps.h" "$tmp/freertos/FreeRTOS.h" "$tmp/freertos/semphr.h" "$tmp/nvs.h"
"${CXX:-g++}" -std=c++17 -Wall -Wextra -Werror -O1 -g -fsanitize=address,undefined -no-pie -I"$tmp" terminal/tests/catalog.cc -o "$tmp/test"
PYTHONPATH=terminal/tools python3 -B - "$tmp" <<'PYTHON'
import json, sys
from pathlib import Path
from install_app import package
folder = Path(sys.argv[1])
(folder/'manifest.json').write_text(json.dumps(dict(id='io.metalio.smart-home', name='Demo', version='1',
    entry='main.lua', capabilities=['action.smart-home'])))
(folder/'main.lua').write_text('return 42')
(folder/'app.bin').write_bytes(package(folder))
PYTHON
"$tmp/test" "$tmp/app.bin"
