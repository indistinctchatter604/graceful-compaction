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
2. write a one-time onboarding handoff for the post-compaction agent,
3. self-trigger compaction at a safe checkpoint (never mid-task),
4. after compaction, read the handoff once and verify recovery.

The plugin **never** compacts, mutates, or decides anything beyond that single
injection. The agent stays in charge; your harness stays in charge.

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

At every **session idle event** (a turn boundary — never mid-turn):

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
| `enabled` | kill switch |

### Repo map

```
plugin/server.ts                     OpenCode plugin shell (~120 lines)
math.js                              pure projection + config resolution (tested)
config/graceful-compaction.json.example   the dials
skills/graceful-compaction-summary.md     agent skill: the handoff procedure the steer invokes
skills/graceful-compaction-calibrate.md   agent skill: calibrate the dials to your harness
knob-ui/index.html                   browser playground for the projection math
test/math.test.js                    node --test, no dependencies
install.sh / uninstall.sh            OpenCode integration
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
| idle/turn signal | event stream (`idle`) | any turn-completion hook (e.g. Claude Code `Stop`) |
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
