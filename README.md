# opencode-precompact

Turn compaction from an ambush into a decision.

Auto-compaction fires mid-turn when the context window is already full: the
summarizer sees an arbitrary transcript point and the agent wakes up with a
lossy summary of a boundary it never chose. This project predicts the wall
early, at a **turn boundary**, and steers the agent to prepare — write a
handoff first, then compact *on purpose*. It never compacts anything itself.

```
proj = cur + lookahead × (avg(last N turn deltas) + volatility × σ(last N deltas)) + buffer
fire when proj >= usable window        (once per compaction cycle)
```

## Layout — fixed algorithm, adjusted tweaks, guided integration

```
math.js                          the algorithm. fixed, pure, unit-tested.
config/precompact.json.example   the dials. all tuning lives here, live-reload.
knob-ui/                         tiny playground: feel the dials, copy the config.
skills/pre-compaction-summary.md agent skill: the clean post-compaction onboarding doc
skills/precompact-calibrate.md   agent skill: find YOUR harness's values, wire them in
plugin/                          OpenCode reference integration (the only ready-made one)
test/                            node --test, zero deps
```

The algorithm never changes to fit a harness; the *inputs* do. That hunt —
context limit, usable window, token-series source, manual-compaction trigger,
hook point — is what `skills/precompact-calibrate.md` walks an agent through,
value by value, with a "found where, when" receipt for each.

## The three dials

| dial | you are adjusting… | default |
|---|---|---|
| `buffer` (`tokens` ↔ `percent` toggle) | unconditional slack under the wall | 4096 tok |
| `volatility` | how nervous the estimate gets about spiky turns (σ multiplier) | 1.0 |
| `lookahead` | how many turns ahead you get warned — runway to pick a clean checkpoint | 1.0 |

Safety dials: `min_ctx`, `horizon_turns`, `window_margin`,
`window_overrides`, `default_window`, `rearm_hours`, `enabled`.

## Knob playground

```sh
python3 -m http.server 8777      # from this repo root
# open http://localhost:8777/knob-ui/
```

Paste a real context series (or use the demo buttons), drag the dials, watch
`proj` vs the window and the "turns of runway left" readout, then copy the
JSON config or the `/precompact set …` line. Tune against real sessions
before you ever let it steer you.

## OpenCode quickstart

```sh
./install.sh                     # copies plugin + algorithm into the plugins dir
```

No restart — OpenCode reloads plugins on save. In any session:

```
/precompact status
/precompact set volatility=1.5 lookahead=2 buffer_mode=percent buffer_percent=3
```

The injected steer tells the agent to run `skills/pre-compaction-summary.md`
and then self-trigger: `opencode api post /api/session/<sid>/compact`.
Undo: `./uninstall.sh`.

## Integrating another harness

There is one ready-made integration (OpenCode, `plugin/`). For everything
else, run the calibrate skill against your harness — it produces a filled
config + `INTEGRATION.md`. Starting points (a map, not a warranty — confirm
each cell on your install, and date the confirmation):

| harness | window source | turn-usage source | manual compaction | boundary hook |
|---|---|---|---|---|
| OpenCode | config `limit.context` | session message tokens (input+cache.read) | `opencode api post /api/session/<sid>/compact` | `session.idle` events (this repo's plugin) |
| Claude Code | model context per model | stream-json `result` usage / transcript | `/compact` (human keypress) | Stop / PreCompact hooks |
| Codex CLI | model config | session rollout json | `/compact` | pair with its auto-compact limit, don't fight it |
| Gemini CLI | model limit | chat history | `/compress` | raise its compression threshold past your manual boundary |
| others | vendor docs | often not persisted → poll at turn end | often human-only → steer early, hand the keypress to your human | degrade gracefully, say so |

If a harness has **no programmatic compaction trigger**, the project still
helps: it warns early enough for your human to press the slash-command
themselves after the handoff exists. Note the degradation in INTEGRATION.md.

## Verification

- `npm test` — the projection math (no deps).
- Load: your harness log must show the plugin/hook active.
- Proof of behavior: count compactions by reason — `manual` should stop being
  ~0. If manual stays 0 for a review cycle, the loop died silently (event
  shapes drift upstream); the calibrate dry-run re-check is the fix.
- Quality of handoffs: if a post-compaction session re-asks something its
  handoff answered, the handoff failed — fix the skill template.

## Safety posture

- Read-only except at most one injected prompt per session per cycle.
- Internal errors are swallowed on purpose: a measuring bug must never break
  the host session; it surfaces as the tripwire above instead.
- Config values are validated/clamped; garbage falls back to defaults.

## Status

v0.1.0 — math tested; OpenCode integration load-observed; end-to-end fires
being collected. MIT.

Attribution: built 2026-12-29 on a local-model (Qwen/Strata) OpenCode rig.
The dial design and "own your compaction boundary" rule are Derek's; the
compaction-accounting loop (manual-vs-auto counts) that measures it lives in
the parent project.
