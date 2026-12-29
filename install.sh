#!/usr/bin/env bash
# Install/upgrade (OpenCode integration): copies the fixed algorithm + the
# plugin shell into the OpenCode plugins dir. The config watcher reloads
# plugins on save — no restart needed.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${OPENCODE_PLUGINS_DIR:-$HOME/.config/opencode/plugins}/precompact"
rm -rf "${DEST}.ts" 2>/dev/null || true    # remove legacy single-file form
mkdir -p "$DEST"
cp "$SRC/plugin/server.ts" "$DEST/server.ts"
cp "$SRC/math.js" "$DEST/math.js"
[ -f "$HOME/.config/opencode/precompact.json" ] || cp "$SRC/config/precompact.json.example" "$HOME/.config/opencode/precompact.json"
echo "installed -> $DEST"
echo "config    -> ~/.config/opencode/precompact.json (edit dials live; /precompact status to verify)"
