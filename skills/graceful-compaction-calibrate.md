---
name: graceful-compaction-calibrate
description: Find the values the graceful-compaction algorithm needs on YOUR harness and
  wire them into the config — context limit, usable window, per-turn token
  series source, and the compaction trigger. Guided manual integration; every
  value discovered, none assumed.
---

# Graceful-Compaction Calibrate — teach the algorithm about your harness

The algorithm is fixed (`math.js`): `proj = cur + lookahead × (avg + volatility × σ) + buffer`,
fire when `proj >= window`. Everything harness-specific is an INPUT you must
find. This skill is the hunt. Record every value with where you found it
(command + file/URL) — a guessed number silently mis-fires for months.

## The five values to find

1. **Model context limit** — the hard context size for the model in use.
   Where to look: provider/model config (`limit.context`, model catalog), the
   provider's own docs, or the API usage block of a real response.
2. **Usable window (the `window` the fire-check compares against)** — limit
   MINUS whatever the harness itself reserves (compaction buffer, output
   reservation). Find the harness's own auto-compaction threshold in its
   config/docs. If you can't find it: `window = limit − (output_limit + 16384)`
   is a sane starting guess — label it GUESS and revisit when compaction
   actually fires (compare when it fired vs your window; correct once).
3. **Per-turn prompt-token series** — for the CURRENT session, the context
   size each assistant turn saw. Usually `input + cache_read` from the
   usage block (watch the units: some harnesses report only non-cached input).
   Find where usage is stored: session DB, transcript file, stream events.
   If turns aren't stored, poll `last-turn usage` from wherever the harness
   exposes it at end-of-turn (hook/callback/exit event).
4. **The compaction trigger to call deliberately** — an API route, CLI
   subcommand, or slash command that compacts NOW (`manual`/graceful).
   Probe: API servers usually expose an openapi/routes document; CLIs list
   commands. This is the endpoint the whole point of the plugin depends on.
   If no programmatic trigger exists, the integration degrades to "inject the
   handoff instruction early and tell the human to run the slash command" —
   still useful, note the limitation.
5. **Where to hook or poll** — an end-of-turn event/hook, or a fallback
   timer. Prefer turn-boundary events (never mid-turn).

## Wiring rules
- Put discovered values in the config (see `config/graceful-compaction.json.example`),
  never in code. Use `window_overrides["<modelID>"]` per model — limits vary.
- Dry-run before trusting: replay each value set against your last few real
  sessions — at what point WOULD it have fired? It should fire with 1-3 turns
  of runway left on long sessions, and never fire on sessions that ended
  well under the window. Tune `lookahead`/`buffer` there, in the knob UI.
- Verify after install: the harness log must show the plugin/hook loaded; the
  first proof of life is at least one `manual` compaction where there used
  to be only auto ones.

## Known harnesses (starting points — re-verify on your install)
| harness | context limit | turn usage source | manual compaction | hook |
|---|---|---|---|---|
| OpenCode (this repo) | config `limit.context` | session message tokens (input+cache.read) | `opencode api post /api/session/<sid>/compact` | `session.execution.succeeded/failed` events (this plugin; v2.6.7 — legacy builds: `session.idle`) |
| Claude Code | model context (200K-class; check your model) | stream-json `result` usage / transcript | `/compact` (human) | Stop/PreCompact hooks |
| Codex CLI | model context in config | rollout/session json usage | `/compact` | config `model_auto_compact_bytes_limit` exists — pair with it, don't fight it |
| Gemini CLI | model limit | chat history tokens | `/compress` | compression-threshold setting — raise it above your manual boundary |
| Cursor / others | check vendor docs | often not stored → poll at turn end | usually human slash-command only | degrade gracefully |

The table is a map, not a warranty: for each cell you use, confirm it on your
install the same way the OpenCode column was confirmed (route list / config
dump / doc page + one real observation), and date the confirmation.

## Deliverable
A filled `graceful-compaction.json` + a short `INTEGRATION.md` in your project listing
the five values, where each was found (command/file/date), the dry-run
result, and the known degradation modes. That file is your undo map.
