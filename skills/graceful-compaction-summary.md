---
name: graceful-compaction-summary
description: Trigger compaction gracefully — manual only, at a legal
  checkpoint, with the turn-log index already built. Replaces the old
  write-a-handoff-then-compact procedure: the index IS the handoff.
---

# Compact-Now — manual only, index first

The turn-log index law (`graceful-compaction-log` skill) means a
post-compaction handoff is **always already written**. This skill is only
the trigger procedure — there is no narrative summary step.

## Procedure (when the graceful-compaction steer fires, or voluntarily at a checkpoint)

1. **Check the boundary is legal**: at a checkpoint (commit + state row,
   task end), NOT mid-task. If mid-task: finish the checkpoint first, or
   state in one line why you defer — deferral with a reason is compliant.
2. **Bank first.** Load-bearing facts, decisions, findings → durable homes
   (journal / decisions log / state file). The index is the map; these are
   the territories.
3. **Verify the index is complete**: the last turn you took has its lines
   (human prompts verbatim + your steps + any COMPLETE marks). If a turn
   was missed, write its lines NOW from the log while it is still in
   context — never "summarize from memory" afterward.
4. **Trigger manually**: `opencode api post /api/session/<SID>/compact`
   (SID in the steer). This lands as reason `manual`. Between turns only.
5. **After compaction, next turn**: onboard by QUERY, never by whole-file
   read — a 10-hour session's index is tens of KB of mostly-mechanical lines.
   Ladder: `gc-index.py <SID> --tasks` (the task map — read this first),
   then drill: `--task <slug>`, `--grep <pat>`, `--since HH:MM[+N]`,
   `--at HH:MM:SS` (full payload at a second). Trimming is lossless BY LAW:
   the timestamp is the key back to detail, and the session DB behind it.
   Verify banked facts are recoverable, continue, note the read in your journal.

## The FAIL law

- **Automatic compaction (reason `auto`) is a FAILURE**: it means
  `"compaction": { "auto": false }` is not set in opencode.json. Fix the
  config the moment you notice; record the FAIL.
- **Overflow compaction (reason `overflow`) is a FAILURE**: the watchdog
  projected too little/too late. Record it, re-check dials
  (`/graceful-compaction status`), re-calibrate (`graceful-compaction-calibrate`
  skill).
- Only reason `manual` is acceptable. Audit with the session DB (compaction
  rows' reason values) or the harness's compact-probe equivalent.

## Never

- Never compact with index turns missing.
- Never compact mid-task to save tokens.
- Never let the harness's own compaction be the one that fires — the whole
  point of this repo is that YOU choose the boundary.
