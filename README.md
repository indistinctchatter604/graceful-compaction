# graceful-compaction

Proactive, graceful context compaction for agent harnesses — an outside-the-context
watchdog that tells your agent *when* to compact, without ever compacting for it.

Today this repo ships an **OpenCode** plugin on a harness-agnostic core.
Other harnesses (Claude Code, Codex, …) are planned — see [Roadmap](#roadmap-other-harnesses).

## What it is for

LLM coding agents compact their conversation when the context window fills.
Most harnesses do it late and involuntarily: an automatic compaction fires
mid-task and summarizes whatever happens to be in flight. Summarization is
lossy, and what it tends to eat is exactly what you needed: decisions made in
the middle of the session, file paths, measurements, "!! this is load-bearing"
facts. Instruction files survive because they are re-injected; chat-only facts
do not. And compacting twice (a summary of a summary) compounds the loss.

graceful-compaction does not replace your harness's compactor. It watches a
session's token growth from outside the context, and while there is still
headroom it injects **one** steering prompt inviting the agent to:

1. bank every load-bearing fact/decision to its durable home (docs, ledger, journal),
2. verify its **turn-log index** is complete (it is built continuously — see
   [Turn-log index](#turn-log-index--integrity-guardrail)),
3. self-trigger compaction at a safe checkpoint via the manual API (never
   mid-task),
4. after compaction, read the index once and verify recovery.

**Manual-only law:** compaction must be triggered by the agent, between
turns, at a legal checkpoint (reason `manual`). **Any automatic compaction
(reason `auto`) is a FAILURE** — set `"compaction": { "auto": false }` in
`opencode.json` (verified schema key). An `overflow` compaction is also a
failure: it means the watchdog projection came too late. Only `manual` is
acceptable; the session DB stores the reason, so this is auditable.

The plugin **never** compacts and never decides for the agent beyond the
injection (its one exception: maintaining the turn-log index file — an
append-only log outside the session, never the session itself). The agent
stays in charge; your harness stays in charge.

## Why we designed it

- **Observed**: harness auto-compaction fires at bad boundaries (mid-task), and
  the middle band of a session's context is the most damaged by it — early
  context survives, recent context survives, the middle does not. Double
  compaction is worse.
- **Decision**: compaction should happen at *checkpoint* boundaries — after a
  commit, a state row, a banked fact — with an explicit handoff first.
- **The catch**: an agent near the window limit is the least capable one in
  history of noticing it is near the window limit. So the awareness must live
  **outside** the context.
- Hence: pure arithmetic outside (project growth), a polite procedural nudge
  inside (one prompt), and a skill that defines what "graceful" concretely
  means (handoff → checkpoint → compact → verify).

Design constraints we held to: never act autonomously; zero token cost for the
watching (pure math on token counts the harness already reports); live-tunable
without restarts; fail-safe (measurement errors are swallowed — the watchdog
must never break the host).

## How it works

At every **turn-completion event** (v2.6.7: `session.execution.succeeded/failed`; legacy builds: `*idle*` — never mid-turn):

1. Read the session's assistant-message token series (`input + cache_read` per
   turn) and the model's context limit.
2. Project the next turns:
   `proj = cur + lookahead × (avg(last-N deltas) + volatility × stdev(deltas)) + buffer`
   — implemented in `math.js` (pure, dependency-free, tested).
3. If `proj ≥ usable window` and the rearm condition holds (not fired within
   `rearm_hours`, or context dropped >50%): inject the steering prompt, once.

Dials (in `~/.config/opencode/graceful-compaction.json`, hot-reloaded, or via
the `/graceful-compaction set …` chat command):

| dial | meaning |
|---|---|
| `buffer` | runway to keep beyond the projection (tokens, or `buffer_mode=percent`) |
| `volatility` | multiplier on the stdev term (how much you fear spiky turns) |
| `lookahead` | how many turns of growth to project |
| `min_ctx` | context floor below which sessions are too young to bother |
| `rearm_hours` | minimum gap between trigger injections per session |
| `enabled` | kill switch for the growth-trigger steer |
| `index_guard` | kill switch for the turn-log index append + integrity audit (default on) |

## Turn-log index + integrity guardrail

The post-compaction handoff is not a narrative summary written at the panic
boundary — it is a **log index built one turn at a time**, one line per data
point, at `~/.local/share/graceful-compaction/index-<SID>.md`.

Enforced: once per compaction marker the plugin injects one steer naming exactly these two queries — `--kind H` (every prompt the human wrote) and `--tasks` (T-blocks without a C line = unfinished work). Kill switch: `onboard` (default true).

Onboarding after compaction is a **query, not a read**: `--tasks` prints the
task-block map; `--task SLUG` / `--grep PAT` / `--since HH:MM[+N]` / `--at
HH:MM:SS` drill into it. Trimming (H→80ch, A→name+status) is lossless BY LAW:
every line's `HH:MM:SS#k` is an exact key back to full detail — the index
line itself, or the session DB.

Canonical grammar (deterministic; `HH:MM:SS#k TYPE payload`, `#k` =
per-second sequence assigned by the tool):

| kind | who | payload |
|---|---|---|
| `H` | **automated** | human prompt, VERBATIM (newlines → ⏎) — the one thing kept in full |
| `N` | automated | synthetic/harness injection, first 60 chars |
| `A` | automated | `toolname k=v ... -> status` (sorted keys, fixed truncation) |
| `T` | agent | `task/intent=<slug>_for_<reason>` — one block per intent |
| `D` | agent | decision + reason, one line, at the moment it is made |
| `C` | agent | `COMPLETE <what + where it landed (paths/SHAs)>` |

Division of labor: `bin/gc-index.py` parses the session DB (read-only) and
appends H/N/A mechanically at every idle — verbatim capture and timestamps
cannot be forgotten. The agent's only duty is the semantic layer — `T` when
intent changes, `D` per decision, `C` on completion — via
`gc-index.py <SID> --agent T|D|C "<line>"` (grammar-validated, collision-free
sequences). Tool deliverables are never stored: the timestamp is a search key
into the log, or the step is re-run.

The guardrail is **outside the context** (the agent can forget; arithmetic
cannot): at each idle the plugin appends mechanical lines then runs
`--check` — FAIL = a human prompt or tool call missing from the index or a
malformed line (compaction is refused until repaired); WARN = actions with
zero T/D/C lines (a once-per-session nudge to record intent). Kill switch:
`"index_guard": false` (independent of `enabled`).

## Repo map

```
plugin/server.ts                     OpenCode plugin shell (watchdog + index guardrail)
math.js                              pure projection + config resolution (tested)
bin/gc-index.py                      deterministic index builder + integrity audit (stdlib only)
config/graceful-compaction.json.example   the dials
skills/graceful-compaction-log.md         agent skill: the per-act index law (T/D/C)
skills/graceful-compaction-summary.md     agent skill: compact-now (manual-only, FAIL law)
skills/graceful-compaction-calibrate.md   agent skill: calibrate the dials to your harness
knob-ui/index.html                   browser playground for the projection math
test/math.test.js                    node --test, no dependencies
install.sh / uninstall.sh            OpenCode integration (+ gc-index.py + skills)
```

## Install (OpenCode)

Requires OpenCode with directory plugin loading (your config's `plugins` list
must include `"opencode-dir"`, or an equivalent plugins-directory entry).

```bash
./install.sh
```

That copies `plugin/server.ts` + `math.js` into
`~/.config/opencode/plugins/graceful-compaction/` and seeds the config file
from the example if it does not exist. The config watcher loads it — no
restart needed. Verify from any session:

```
/graceful-compaction status
```

prints the live dials plus this session's current projection and whether the
trigger is armed. Tune it in-session:

```
/graceful-compaction set volatility=1.5 lookahead=2 buffer_mode=percent buffer_percent=3
```

Environment overrides: `OPENCODE_PLUGINS_DIR` (plugin destination root),
`OPENCODE_GRACEFUL_COMPACTION_CONFIG` (config path).

Optional but recommended: install the two skills. The **summary** skill is the
procedure the injected steer points the agent to (write the handoff doc, then
compact); the **calibrate** skill walks an agent through finding your
harness's real per-turn growth values and wiring the dials to them.

Uninstall: `./uninstall.sh` — removes the plugin only. Your config and handoff
documents are data, not code, and stay in place.

## Roadmap: other harnesses

The core algorithm (`math.js`) and the handoff procedure are harness-agnostic.
A harness integration is ~120 lines around three touch points:

| touch point | OpenCode today | what an adapter needs |
|---|---|---|
| idle/turn signal | event stream (`session.execution.succeeded/failed` on v2.6.7; legacy `*idle*`) | any turn-completion hook (e.g. Claude Code `Stop`) |
| per-turn token series | `session.context()` + model limits | transcript/usage API |
| inject one prompt | `session.prompt` with `delivery: queue` | steer or command the agent |
| (optional) slash command | `ctx.command.transform` | harness command surface |

Claude Code and Codex adapters are planned; until then, `math.js`, the skills,
and the knob-ui are usable standalone on any harness that can report per-turn
token usage.

## Tests

```bash
npm test        # node --test test/math.test.js — pure math, zero dependencies
```

## License

MIT — see [LICENSE](LICENSE).
