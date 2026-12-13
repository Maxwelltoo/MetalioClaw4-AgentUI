#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
export HOME=$PWD/home TMPDIR=$PWD/tmp XDG_CACHE_HOME=$PWD/home/.cache PLAYWRIGHT_BROWSERS_PATH=$PWD/browsers
mkdir -p "$HOME" "$TMPDIR"
if [[ ! -x node_modules/.bin/playwright ]]; then npm ci --no-audit --no-fund; fi
node_modules/.bin/playwright install chromium --only-shell
node test.mjs
