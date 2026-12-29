---
name: graceful-compaction-summary
description: Write a session-tailored one-time onboarding handoff at a checkpoint,
  then self-trigger compaction deliberately. Turns mid-turn auto-panic compaction
  into a well-summarized boundary you chose.
---

# Graceful-Compaction Summary — own your compaction boundary

Triggered by the graceful-compaction plugin's injected prompt (or voluntarily
at any checkpoint). The injection is an instruction to you, not an action —
you still choose the boundary.

## Procedure
1. **Bank first.** Every load-bearing fact, decision, or finding goes to its
   durable home now (journal / state file / decisions log / task ledger).
   Nothing may exist only in this context.
2. **Write the handoff** to `handoffs/<yyyymmdd-HHMM>-<title-slug>.md`
   tailored to THIS session, readable cold in one pass (the only doc your
   post-compaction self reads):
   - purpose + current phase (one plain paragraph)
   - work state: completed / active / blocked, with absolute paths + anchors
   - next move: the literal next 1-3 actions and the first gate/decision
   - open decisions with the context needed to rule them (who owns each)
   - receipts: commands run, artifacts on disk, commits + undo paths
   - session-specific hazards (live engines, locked files, traps)
   - stack/lane state: which engines, model lanes, GPU jobs, and background
     children are live right now, and which ones the next you must NOT restart
     or duplicate
   - secrets: name the location only (password store entry, keyring, env var) —
     never the value; the handoff is a plaintext file
   - pointer to the session id (SID) of this session, in case the next you
     must reference or re-trigger it
   - pointers to the journal/state rows you just wrote
   - freshness: date-stamp every receipt. The post-compaction you should
     trust fresh receipts (re-read, don't re-run) and re-run only ones whose
     age exceeds their validity — re-verifying everything is how a recovered
     session wastes half its new window
3. **Check the boundary is legal**: at a checkpoint (commit + state row, or
   task end), NOT mid-task. If mid-task: finish the checkpoint first, or
   state in one line why you defer — deferral with a reason is compliant.
4. **Self-trigger** (only after 1-3): `opencode api post /api/session/<SID>/compact`
   (SID is in the injected prompt). This lands as a `manual` compaction.
5. **After compaction, next turn**: read the handoff ONCE, verify every
   banked fact is recoverable, continue, and note the read in your journal.

## Never
- Never compact before the handoff exists — one written after is fiction.
- Never compact mid-task to save tokens.
- Never treat the injection as approval for anything beyond this procedure.

## Quality signal
If the post-compaction session re-asks something the handoff answered, the
handoff failed — record it and fix the template.
