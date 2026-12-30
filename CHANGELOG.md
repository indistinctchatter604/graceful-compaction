# Changelog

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
