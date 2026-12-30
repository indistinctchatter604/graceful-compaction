# Changelog

## v0.2.3 — 2026-12-30 (query-mode fix caught by dogfooding)

- `--kind K` is a standalone query mode now (kind-filtered dump of the
  whole index). Before this, `--kind H` printed NOTHING (argparse routed it
  nowhere) — the v0.2.2 onboarding steer named a command that did not work.
  Caught by running the two queries against a real session before shipping.

## v0.2.2 — 2026-12-30 (post-compaction onboarding, enforced)

- **Onboarding steer injection**: once per compaction marker, the plugin
  injects ONE steer naming the two recovery queries — every human prompt
  (`--kind H`) and every unfinished task (`--tasks`: T-blocks without C).
  Fires at the first turn-end/enqueue after the marker, so the steer lands
  in the very turn where amnesia would otherwise be spent re-deriving.
- Marker detection reads the session DB via new `gc-index.py --compacted`
  (the v2.6.7 message API HIDES compaction rows — observed).
- Config: `onboard` (default true), kill switch via
  `/graceful-compaction set onboard=false`.
- Rationale (deployment box): the index was written every turn, yet the
  post-compaction agent never read it — a handoff nobody reads is not a
  handoff. Config-file instructions are advisory; an injected steer is
  in-context evidence.

## v0.2.1 — 2026-12-30 (liveness + honesty)

- **FIX: the watchdog had never fired on OpenCode v2.6.7.** The event filter
  matched `*idle*`, but the v2 event bus has no such event — a turn ends
  with `session.execution.succeeded/failed` (captured live via
  `opencode api get /api/event`). Effect: zero steer injections, zero
  index appends since release — verified on the deployment box
  (`session_message LIKE '%graceful-compaction trigger%'` = 0, whole DB).
- The silent `catch {}` had made this invisible for the plugin's entire
  life. Replaced with `watchdog.log`
  (`~/.local/share/graceful-compaction/watchdog.log`): one line per handled
  turn-end with the integrity-guard result, and every error. A watchdog
  that dies silent is worse than none.
- `sid` is also read from `data.sessionID` (v2 payload shape).
- Per-step events (`session.step.ended`) are deliberately NOT matched —
  they fire many times per turn.
- Docs corrected to name the real events (README, calibrate + log skills).
- Consumer-side lesson (deployment box): the plugin wrote the handoff, but
  nothing in the agent's own config guaranteed anyone READ it after
  compaction. The agent config now carries a hard onboarding law: read the
  index via query modes (`--tasks/--grep/--since/--last`) before
  re-deriving anything. A handoff nobody reads is not a handoff.

## v0.2.0

- Initial public shape: plugin (projection + steer), `gc-index.py` turn-log
  index, integrity guard, skills, knob-ui. See git history.
