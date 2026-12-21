#!/bin/sh
set -eu
runtime=/Applications/ChatGPT.app/Contents/Resources/cua_node/bin/node
if [ ! -x "$runtime" ]; then runtime=$(command -v node || true); fi
[ -x "$runtime" ] || { echo '找不到桌面版 Node 运行环境。' >&2; exit 1; }
exec "$runtime" "$(dirname "$0")/desktop.mjs" "$@"
