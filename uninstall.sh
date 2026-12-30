#!/usr/bin/env bash
# Undo install: removes the plugin. Config + handoff docs are left in place
# (they are data, not code).
set -euo pipefail
DEST="${OPENCODE_PLUGINS_DIR:-$HOME/.config/opencode/plugins}/graceful-compaction"
rm -rf "$DEST"
rm -f "$HOME/.local/bin/gc-index.py"
for SK in log summary calibrate; do rm -rf "$HOME/.config/opencode/skills/graceful-compaction-$SK"; done
echo "removed $DEST + gc-index.py + skills — OpenCode reloads plugins automatically"
echo "index files (~/.local/share/graceful-compaction/) and config are DATA and stay"
