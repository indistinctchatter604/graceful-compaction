# Harness roadmap — graceful-compaction on the top open-source harnesses

Origin: Derek, 2026-12-30 — "list the top 5 open source harnesses and one by
one by popularity integrate the harness into graceful compaction."

Popularity source (dated independent star trackers agree on order):
RigIndex (rigindex.dev, checked 26 Dec 2026), opensourcestats.com (Dec 2026),
terminalblog.com leaderboard (29 Dec 2026), RUAGENTIC clients board
(29 Dec 2026 — OpenClaw #1, Hermes #2, matching Derek's ruling). Stars are interest, not installs —
used only to pick ORDER, per Derek's "by popularity". Claude Code (~161k) is
EXCLUDED: not open source (license per its own README). AutoGPT (~189k)
excluded: public code, restricted license (benchgecko 25 Dec 2026).

| # | Harness | Stars (late Dec 2026) | License | Status |
|---|---------|----------------------|---------|--------|
| 1 | OpenClaw (openclaw/openclaw) | ~397k | MIT | TODO |
| 2 | Hermes Agent (NousResearch/hermes-agent) | ~277k | MIT | TODO |
| 3 | DeepSeek Harness (deepseek-ai/deepseek-harness) | ~301k | MIT | TODO — dev preview: PIN a version; if upstream breaks the integration mid-stream, PARK and take #4, resume at stability (orch decision 2026-12-30, Derek "your call": included) |
| 4 | OpenCode (anomalyco/opencode) | ~237k | MIT | **DONE** (v0.2.0, live on this rig) |
| 5 | Codex CLI (openai/codex) | ~140k | Apache-2.0 | TODO |
| 6 | Gemini CLI (google-gemini/gemini-cli) | ~110k | Apache-2.0 | TODO |

One integration at a time, in this order. OpenCode went first only because it
is the harness this rig runs; its integration is the reference.

## What "integrated" means per harness (uniform deliverables)

For each harness, four deliverables — same law, harness-specific plumbing:
1. **Index builder**: parse that harness's session log into the canonical
   grammar `HH:MM:SS#k TYPE payload` (H verbatim / N / A mechanical; T/D/C by
   the agent via the same `--agent` mode). gc-index.py's DB reader is the
   OpenCode adapter; each harness needs its own reader (JSONL? SQLite? files?).
2. **Watchdog**: per-harness token/context source feeding math.js projection
   (that one module stays shared and harness-agnostic).
3. **Steer injection**: one prompt at a safe boundary (turn idle) inviting the
   compact-now procedure — manual-only where the harness has compaction; where
   it does not, the law degrades to "summarize-to-index + restart fresh" and
   the FAIL-law wording adapts (recorded per harness, never invented).
4. **Skills/instructions**: per-act T/D/C law + compact-now procedure in the
   harness's own instruction format (OpenCode = skills; others = AGENTS.md
   block / system-prompt file / plugin doc, whichever it has).

Per-harness notes (INFERRED from the sources above; each gets verified against
that repo's docs BEFORE its integration starts):
- OpenClaw: gateway/event-loop runtime, state persisted to local files; huge
  community-skills ecosystem — a skill is the likely delivery vehicle.
- DeepSeek Harness: explicitly plugin-everything (session log IS a replaceable
  plugin) — the cleanest theoretical fit; developer preview means breaking
  changes expected, pin a version.
- Hermes Agent: checkpoints state to disk with rollback + skill learning loop;
  superpowers already ships a hermes reference — adapter precedent exists.
- Codex CLI: Rust core; extension surface must be checked (config hooks vs.
  wrapping the rollout/session JSONL — probably file-level, like OpenCode's DB).

## Generation law (Derek 2026-12-30: "custom skills for each agent and custom
## log writes... I would strongly consider writing with variables if the
## verbiage is the same")

Two kinds of per-harness artifact, deliberately different:
1. **VERBIAGE = ONE template, variables only.** The skills text (log law,
   compact-now), the steer wording and the FAIL law read identically across
   harnesses - so they are written ONCE (templates/ with slots:
   {HARNESS} {SESSION_LOG} {COMPACT_CMD} {INSTRUCTION_FILE} {IDLE_BOUNDARY}
   {LOG_TOOL}) and generated per harness by bin/gen-harness.py + a
   per-harness variable table (configs/harness-<name>.json). Drift between
   integrations becomes a diff of variable tables, never six divergent texts.
2. **ADAPTERS = genuinely custom code per harness** (the verb in "log
   WRITES"): the session reader (SQLite DB vs JSONL vs plain files vs
   plugin events) feeding the canonical grammar, plus the injection glue.
   SCRIPT SHAPE (orch decision 2026-12-30, Derek "your call"): ONE CLI -
   gc-index.py stays the single entry point; adapters are modules
   (adapters/<harness>.py) selected by the harness variable table
   (--harness / configs). Grammar, --check, query modes and --agent are
   NEVER forked per harness. OpenCode's reader moves to
   adapters/opencode.py WHEN the second adapter lands (no refactor of the
   live integration before that).
   Each adapter lives in integrations/<harness>/, tested against that
   harness's real log format BEFORE any wording is installed there.

## Law for every integration (non-negotiable, from the 2026-12-30 rulings)

Manual-only compaction where the harness supports it; any auto/overflow
compaction (or silent context rollover) is a FAILURE to record. The index IS
the handoff. The guardrail runs OUTSIDE the context. Trimming is lossless by
law (timestamp keys back to the harness's own log). Nothing installs itself —
every integration is opt-in, uninstallable, and records itself in the LEDGER.
