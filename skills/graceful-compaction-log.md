---
name: graceful-compaction-log
description: The turn-log index — human prompts and tool calls are appended
  AUTOMATICALLY by gc-index.py at every turn boundary; YOU append one line per act
  (T intent, D decision, C complete) with the gc-index.py --agent command.
  The plugin audits integrity outside your context. This index IS the handoff.
---

# Turn-Log Index — automated record, agent supplies the WHY

Narrative summaries are lossy and worst-written exactly when context is worst.
The index replaces them: one line per data point, chronological, timestamps as
search keys into the harness log. Most of it is **mechanical and automated** —
your only duty is the semantic layer: intent, decisions, completions.

## The grammar (deterministic — every line, no exceptions)

    HH:MM:SS#k TYPE payload

| kind | who writes it | content |
|---|---|---|
| `H` | **automated** (parser, at idle) | human prompt, VERBATIM (newlines → ⏎) |
| `N` | automated | synthetic/harness injection, abbreviated 60 chars |
| `A` | automated | tool call: `name k=v ... -> status` (sorted keys, fixed truncation) |
| `T` | **agent** | `task/intent=<slug>_for_<reason>` — open a block when intent changes |
| `D` | **agent** | the decision you just made + its reason, one line |
| `C` | **agent** | `COMPLETE <what was achieved + where it landed (paths/SHAs)>` |

`#k` = per-second sequence (assigned by the tool — you never compute it).
`# index <SID> started ...` is the only non-timestamped line (file header).

## Division of labor (the routine that makes it cheap)

- **Automated for you:** at every turn boundary the plugin runs
  `gc-index.py <SID>` which appends the verbatim human prompts and every tool
  call, in DB order, collision-free. You never write H/N/A lines.
- **Yours — one line per act, at the moment you think/decide/finish:**
  ```
  python3 ~/.local/bin/gc-index.py <SID> --agent T "task/intent=fix-t058-F3_for_D-145"
  python3 ~/.local/bin/gc-index.py <SID> --agent D "kept seed-starter grants; removing breaks 12 live pins - lane flagged"
  python3 ~/.local/bin/gc-index.py <SID> --agent C "COMPLETE t058-fix-round commit-656d742 525x2-green"
  ```
  The tool validates the grammar and refuses anything malformed.
  Fallback if the script is missing: append the same shape by hand
  (`printf '%s#0 T %s\n' "$(date +%T)" "task/intent=..." >> <index>`), the
  audit will still flag collisions/gaps — prefer the script.
- **Timestamps are the search key:** any line's `HH:MM:SS` greps the full
  exchange out of the session log/DB, or the step gets re-run. Deliverables
  are never stored in the index.

## Guardrail (integrity enforced OUTSIDE your context)

- At every turn boundary the plugin also runs `gc-index.py <SID> --check`:
  **FAIL** = a human prompt or tool call is missing from the index, or a line
  violates the grammar → fix before any compaction is allowed; the steer will
  say so.
- **WARN** = actions recorded but ZERO T/D/C lines — you have been acting
  without recording intent. The plugin nudges once; start the `--agent` habit
  at your next action.
- Kill switch (separate from the watchdog): `"index_guard": false` in
  `graceful-compaction.json`. Default on.

## Laws

- Never store tool deliverables — point by time, or re-run.
- Never wait for a compaction signal to write — the index is continuous;
  at compaction time the handoff already exists.
- The index is the MAP; load-bearing facts still go to durable homes
  (journal / decisions / state files).
- Post-compaction you re-ask something the index answered → the line was
  missing or vague: fix the practice, not the memory.
