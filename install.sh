#!/usr/bin/env bash
# Install/upgrade (OpenCode integration): copies the fixed algorithm + the
# plugin shell into the OpenCode plugins dir. The config watcher reloads
# plugins on save — no restart needed.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${OPENCODE_PLUGINS_DIR:-$HOME/.config/opencode/plugins}/graceful-compaction"
rm -rf "${DEST}.ts" 2>/dev/null || true    # remove legacy single-file form
mkdir -p "$DEST"
cp "$SRC/plugin/server.ts" "$DEST/server.ts"
cp "$SRC/math.js" "$DEST/math.js"
# index guardrail tool (PATH) + agent skills
cp "$SRC/bin/gc-index.py" "$HOME/.local/bin/gc-index.py"; chmod +x "$HOME/.local/bin/gc-index.py"
for SK in log summary calibrate; do
  [ -f "$SRC/skills/graceful-compaction-$SK.md" ] || continue
  D="$HOME/.config/opencode/skills/graceful-compaction-$SK"
  mkdir -p "$D" && cp "$SRC/skills/graceful-compaction-$SK.md" "$D/SKILL.md"
done
[ -f "$HOME/.config/opencode/graceful-compaction.json" ] || cp "$SRC/config/graceful-compaction.json.example" "$HOME/.config/opencode/graceful-compaction.json"
echo "installed -> $DEST (+ ~/.local/bin/gc-index.py + skills/graceful-compaction-*)"
echo "config    -> ~/.config/opencode/graceful-compaction.json (edit dials live; /graceful-compaction status to verify)"
