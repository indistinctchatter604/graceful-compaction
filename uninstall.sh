#!/usr/bin/env bash
# Undo install: removes the plugin. Config + handoff docs are left in place
# (they are data, not code).
set -euo pipefail
DEST="${OPENCODE_PLUGINS_DIR:-$HOME/.config/opencode/plugins}/graceful-compaction"
rm -rf "$DEST"
echo "removed $DEST — OpenCode reloads plugins automatically"
