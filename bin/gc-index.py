#!/usr/bin/env python3
"""gc-index.py — deterministic turn-log index builder + integrity guardrail.

Appends the MECHANICAL lines of a session's turn-log index by parsing the
OpenCode session DB (read-only). The agent writes ONLY the semantic lines
(T task/intent headers, C COMPLETE marks) — see skills/graceful-compaction-log.md.
The plugin calls this at every idle (append) and before any compaction steer
(--check): integrity of the index is enforced OUTSIDE the context.

Canonical line grammar (deterministic; one line per data point):

    HH:MM:SS#k TYPE payload

  H  human prompt, VERBATIM (newlines -> the single char ⏎ ; never paraphrased)
  N  synthetic/harness-injected message, abbreviated (payload first 60 chars)
  A  tool call:  name k1=v1 k2=v2 -> status   (keys sorted, values collapsed
     to one line and truncated to 28 chars with a trailing ellipsis char;
     status = the tool part's state.status; time = execution time if present)
  T  task/intent header  (AGENT line: task/intent=<slug>_for_<reason>)
  D  decision/why line   (AGENT line: the decision made + reason, one line)
  C  completion mark     (AGENT line: COMPLETE <what + where it landed>)

  #k = per-second sequence counter (uniqueness; two lines, same second).

Determinism laws: DB ordering (time_created, then ordinal/seq); sorted keys;
fixed truncation; idempotent cursor (state file stores last written DB time +
seq). Re-running appends nothing already written.

Modes:
  gc-index.py <SID>                 append mechanical lines (default, quiet)
  gc-index.py <SID> --print         also echo appended lines to stdout
  gc-index.py <SID> --check         integrity audit; exit 0 ok / 1 gap or bad line
                                    (run AFTER append — the plugin's idle order is
                                    append then check; checking mid-turn without a
                                    fresh append legitimately reports the in-flight
                                    turn as a gap)
  gc-index.py <SID> --init          create index with its header line

Query modes (the post-compaction onboarding path — grep what you need by the
line identifiers, NEVER read the whole index into context):
  gc-index.py <SID> --tasks         task-block map: one line per T block
                                    (start→end span, D/C/H/A counts) — read this first
  gc-index.py <SID> --task SLUG     print the T block(s) whose header contains SLUG
                                    (H/A lines trimmed, T/D/C always full; --full raw)
  gc-index.py <SID> --grep PAT      regex over lines; prints each hit + its block header
                                    (+ --ctx N following lines, trimmed)
  gc-index.py <SID> --since HH[:MM[:SS]][+N] [args] day-window from time
                                    (default latest day with hits; +N = N days back)
  gc-index.py <SID> --last N [--kind K]           last N lines of kind(s) (e.g. T,D,C)
  gc-index.py <SID> --at HH:MM[:SS]               full payloads at that second
                                    (trimmed output is lossless BY LAW: the
                                    timestamp is the key back to full detail)
Common query args: --kind H,A,T,D,C,N (comma list) | --full (no trimming) |
--ctx N (context after grep hits) | --cap N (max lines printed, default 400)

Paths (override with env GC_INDEX_DIR / GC_DB):
  index:  ~/.local/share/graceful-compaction/index-<SID>.md
  state:  ~/.local/share/graceful-compaction/state-<SID>.json
  db:     ~/.local/share/opencode/opencode.db   (opened read-only, always)
"""
import argparse, json, os, re, sqlite3, sys
from datetime import datetime
from pathlib import Path

LINE_RE = re.compile(r'^\d{2}:\d{2}:\d{2}#\d+ [HANTDC] .')  # format gate
TRUNC = 28


def ell(s, n=TRUNC):
    s = re.sub(r'\s+', ' ', str(s)).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def ts(ms):
    d = datetime.fromtimestamp(ms / 1000)
    return d.strftime("%H:%M:%S")


def paths(sid):
    base = Path(os.environ.get("GC_INDEX_DIR",
                               Path.home() / ".local" / "share" / "graceful-compaction"))
    base.mkdir(parents=True, exist_ok=True)
    return base / f"index-{sid}.md", base / f"state-{sid}.json"


def open_db():
    dbp = os.environ.get("GC_DB", str(Path.home() / ".local" / "share" / "opencode" / "opencode.db"))
    return sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)


def load_state(p):
    try:
        return json.loads(p.read_text())
    except Exception:
        return {"t": 0, "msg_seq": -1, "part_ord": -1}


def save_state(p, st):
    p.write_text(json.dumps(st))


def lines_from_db(db, sid, st):
    """Mechanical lines strictly after the cursor, in DB order."""
    out = []
    for t, seq, typ, data in db.execute(
            "select time_created, seq, type, data from session_message "
            "where session_id=? and type in ('user','synthetic') "
            "and (time_created>? or (time_created=? and seq>?)) order by time_created, seq",
            (sid, st["t"], st["t"], st["msg_seq"])):
        j = json.loads(data)
        text = j.get("text", "") or ""
        if typ == "synthetic":
            kind, payload = "N", ell(text, 60)
        else:
            kind, payload = "H", text.replace("\n", "⏎")  # VERBATIM: no trim, no truncation, no paraphrase
            if not payload:
                payload = "∅"  # documented degenerate case: empty human message
        out.append((t, f"{ts(t)}#m {kind} {payload}", t, seq, -1))
    for t, ordn, data in db.execute(
            "select time_created, ordinal, data from session_part "
            "where session_id=? and type='tool' and time_created>? "
            "order by time_created, ordinal", (sid, st["t"])):
        j = json.loads(data)
        state = j.get("state", {}) or {}
        ran = (j.get("time") or {}).get("ran") or t
        bits = [j.get("name", "?")]
        inp = state.get("input") or {}
        for k in sorted(inp):
            bits.append(f"{k}={ell(inp[k])}")
        bits.append(f"-> {state.get('status', '?')}")
        out.append((ran, f"{ts(ran)}#m A {' '.join(bits)}", t, -1, ordn))
    out.sort(key=lambda r: (r[0], r[3], r[4]))
    return out


def fix_seqs(lines, idx_path):
    """Replace the placeholder #m with a real per-second sequence."""
    existing = {}
    if idx_path.exists():
        for l in idx_path.read_text().splitlines():
            m = re.match(r"^(\d{2}:\d{2}:\d{2})#(\d+) ", l)
            if m:
                existing[m.group(1)] = max(existing.get(m.group(1), -1), int(m.group(2)))
    else:
        idx_path.write_text("")
    fixed = []
    for rec in lines:
        line = rec[1]
        hm = line[:8]
        k = existing.get(hm, -1) + 1
        existing[hm] = k
        fixed.append(line.replace("#m ", f"#{k} ", 1))
    return fixed


def cmd(sid, do_print=False):
    db = open_db()
    ip, sp = paths(sid)
    if not ip.exists():
        first = db.execute("select min(time_created) from session_message where session_id=?",
                           (sid,)).fetchone()[0] or 0
        ip.write_text(f"# index {sid} started {ts(first) if first else '?'} "
                      f"(mechanical lines: gc-index.py; semantic lines: agent)\n")
    st = load_state(sp)
    recs = lines_from_db(db, sid, st)
    new = fix_seqs(recs, ip)
    if new:
        with ip.open("a") as f:
            f.write("\n".join(new) + "\n")
        if recs:
            last = recs[-1]
            save_state(sp, {"t": max(r[0] for r in recs),
                            "msg_seq": max((r[3] for r in recs if r[3] >= 0), default=st["msg_seq"]),
                            "part_ord": st["part_ord"]})
    if do_print:
        print("\n".join(new))
    return len(new)


def check(sid):
    """Integrity audit: mechanical completeness + format validity. Exit 1 on FAIL."""
    db = open_db()
    ip, sp = paths(sid)
    if not ip.exists():
        print("FAIL: index does not exist")
        return 1
    lines = [l for l in ip.read_text().splitlines() if not l.startswith("# index")]
    bad = [l for l in lines if not LINE_RE.match(l)]
    nH = sum(1 for l in lines if re.match(r"^\d\d:\d\d:\d\d#\d+ H ", l))
    human = db.execute("select count(*) from session_message where session_id=? and type='user'",
                       (sid,)).fetchone()[0]
    tools = db.execute("select count(*) from session_part where session_id=? and type='tool'",
                       (sid,)).fetchone()[0]
    nA = sum(1 for l in lines if re.match(r"^\d\d:\d\d:\d\d#\d+ A ", l))
    fails = []
    if bad:
        fails.append(f"format: {len(bad)} line(s) violate the grammar")
    if nH != human:
        fails.append(f"H count {nH} != user messages {human} (a prompt missing from index)")
    if nA != tools:
        fails.append(f"A count {nA} != tool parts {tools} (a tool call missing)")
    if fails:
        print("FAIL: " + "; ".join(fails))
        return 1
    nT = sum(1 for l in lines if re.match(r"^\d\d:\d\d:\d\d#\d+ T ", l))
    nD = sum(1 for l in lines if re.match(r"^\d\d:\d\d:\d\d#\d+ D ", l))
    nC = sum(1 for l in lines if re.match(r"^\d\d:\d\d:\d\d#\d+ C ", l))
    warn = ""
    if nA > 0 and (nT + nD + nC) == 0:
        warn = " WARN: semantic layer EMPTY (agent recorded no T/D/C lines - actions without intent)"
    print(f"OK: H={nH} A={nA} T={nT} D={nD} C={nC} lines={len(lines)}{warn}")
    return 0


def agent_line(sid, kind, text):
    """Deterministic agent SEMANTIC line: T (task/intent=...) or C (COMPLETE ...).
    Same grammar, real clock, collision-free per-second sequence."""
    ip, _ = paths(sid)
    if not ip.exists():
        ip.write_text(f"# index {sid} (mechanical lines: gc-index.py; semantic lines: agent)\n")
    now = datetime.now().strftime("%H:%M:%S")
    existing = -1
    for l in ip.read_text().splitlines():
        m = re.match(r"^(\d{2}:\d{2}:\d{2})#(\d+) ", l)
        if m and m.group(1) == now:
            existing = max(existing, int(m.group(2)))
    line = f"{now}#{existing + 1} {kind} {text}"
    if not LINE_RE.match(line):
        print("REJECTED: line violates the grammar (need non-empty payload)")
        return 1
    with ip.open("a") as f:
        f.write(line + "\n")
    print(line)
    return 0


def parse_lines(ip):
    """Index file -> [(hhmmss, seq, kind, payload)] in file order (== chronology)."""
    recs = []
    for l in ip.read_text().splitlines():
        m = re.match(r"^(\d{2}:\d{2}:\d{2})#(\d+) ([HANTDC]) (.*)$", l)
        if m:
            recs.append((m.group(1), int(m.group(2)), m.group(3), m.group(4)))
    return recs


def norm_hhmmss(s):
    parts = s.split(":")
    if not 1 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"bad time {s!r} (want HH:MM:SS, HH:MM or HH)")
    parts = [p.zfill(2) for p in parts] + ["00"] * (3 - len(parts))
    return ":".join(parts)


def with_abs(recs):
    """Attach absolute seconds: file order IS chronology (append-only); a
    backwards clock step means a day rollover (+86400). Multi-day-safe."""
    out, day, prev = [], 0, None
    for (hhmmss, k, kind, p) in recs:
        s = int(hhmmss[:2]) * 3600 + int(hhmmss[3:5]) * 60 + int(hhmmss[6:8])
        if prev is not None and s + 120 < prev % 86400:
            day += 86400
        prev = s + day
        out.append((prev, hhmmss, k, kind, p))
    return out


def blocks(recs):
    """Split at T lines. Returns [(t_idx, [records in block])]; block 0 may be
    pre-first-T orphan material (printed only by --grep/--since, never by --tasks)."""
    out, cur, start = [], [], None
    for i, r in enumerate(recs):
        if r[3] == "T":
            if cur or start is not None:
                out.append((start, cur))
            start, cur = i, [r]
        else:
            cur.append(r)
    out.append((start, cur))
    return out


def trim(r):
    """Compact view; lossless BY LAW — --at HH:MM:SS (or direct grep) recovers detail."""
    _, t, _, kind, p = r
    if kind == "A":
        m = re.match(r"^(\S+).*?-> (\S+)$", p)
        return f"{t} A {m.group(1) if m else '?'} -> {m.group(2) if m else '?'}"
    if kind in "HN":
        return f"{t} {kind} {ell(p, 80)}"
    return f"{t} {kind} {p}"          # T/D/C always full — they carry the why


def query(sid, a):
    ip, _ = paths(sid)
    if not ip.exists():
        print("FAIL: index does not exist")
        return 1
    recs = with_abs(parse_lines(ip))
    kinds = set(a.kind.upper().split(",")) if a.kind else None
    cap, shown, out = a.cap, 0, []

    def emit(lines):
        nonlocal shown
        for l in lines:
            if shown >= cap:
                out.append(f"[cap {cap} reached — narrow the query]")
                return False
            out.append(l)
            shown += 1
        return True

    if a.tasks:
        for bi, (ti, blk) in enumerate(blocks(recs)):
            if ti is None and not blk:
                continue
            cnt = {k: sum(1 for r in blk if r[3] == k) for k in "HDCA"}
            head = blk[0] if ti is not None else None
            label = head[4] if head else "(pre-first-T material)"
            span = f"{blk[0][1]}→{blk[-1][1]}"
            if not emit([f"[{bi}] {span} D={cnt['D']} C={cnt['C']} H={cnt['H']} A={cnt['A']}  {label}"]):
                break
    elif a.task:
        hits = 0
        for bi, (ti, blk) in enumerate(blocks(recs)):
            if ti is None or a.task.lower() not in blk[0][4].lower():
                continue
            hits += 1
            if not emit([f"[block {bi}] {blk[0][4]}  ({blk[0][1]}→{blk[-1][1]})"]):
                break
            body = [(f"{r[1]} {r[3]} {r[4]}" if a.full else trim(r)) for r in blk[1:]]
            if kinds:
                body = [b for b, r in zip(body, blk[1:]) if r[3] in kinds]
            if not emit(body):
                break
        if not hits:
            print(f"no task block matches {a.task!r} — run --tasks for the map")
            return 1
    elif a.grep:
        rx = re.compile(a.grep, re.I)
        blks = blocks(recs)
        tag = {}
        for bi, (ti, blk) in enumerate(blks):
            hdr = f"[block {bi}] {blk[0][4]}" if ti is not None else ""
            for r in blk:
                tag[(r[1], r[2])] = hdr
        n = 0
        for i, r in enumerate(recs):
            if not rx.search(r[4]) and not rx.search(r[3]):
                continue
            n += 1
            hdr = tag.get((r[1], r[2]), "")
            if hdr and not emit([hdr]):
                break
            if not emit([f"{r[1]} {r[3]} {r[4]}" if a.full else trim(r)]):
                break
            nxt = [r2 for r2 in recs[i + 1:i + 1 + a.ctx]]
            if kinds:
                nxt = [r2 for r2 in nxt if r2[3] in kinds]
            if not emit([(f"{r2[1]} {r2[3]} {r2[4]}" if a.full else trim(r2)) for r2 in nxt]):
                break
        if not n:
            print(f"no lines match {a.grep!r}")
            return 1
    elif a.since or a.at:
        # Time windows are per-DAY (clock + day computed from file order).
        # Default = the LATEST day that has a hit (post-compaction you ask
        # about NOW); since may take a "+N" suffix = N days back (grep-style
        # recovery of an earlier day). --at = exact second, latest day.
        spec = (a.at if a.at else a.since)
        back = 0
        if not a.at and spec.endswith(("+1", "+2", "+3", "+4", "+5", "+6", "+7")):
            spec, back = spec[:-2], int(spec[-1])
        want = norm_hhmmss(spec)
        secs = int(want[:2]) * 3600 + int(want[3:5]) * 60 + int(want[6:8])
        max_day = recs[-1][0] // 86400 if recs else 0
        windows = []
        for d in range(max_day + 1):
            lo = d * 86400 + (secs if not a.at else secs)
            hi = lo + (1 if a.at else 86400)
            w = [r for r in recs if lo <= r[0] < hi and (not kinds or r[3] in kinds)]
            if w:
                windows.append(w)
        sel = windows[-1 - back] if len(windows) > back else []
        emit([(f"{r[1]} {r[3]} {r[4]}" if a.full else trim(r)) for r in sel])
        if not sel:
            print(f"no lines matching {want} on any day"
                  + (f" ({back} days back)" if back else ""))
            return 1
    elif a.last:
        sel = [r for r in recs if not kinds or r[3] in kinds][-a.last:]
        emit([(f"{r[1]} {r[3]} {r[4]}" if a.full else trim(r)) for r in sel])
    else:
        # mode-less query (e.g. `--kind H` alone): ALL records, kind-filtered.
        # Post-compaction query 1 ("every prompt the human wrote") is exactly
        # this; the onboarding steer's command must actually print something.
        sel = [r for r in recs if not kinds or r[3] in kinds]
        emit([(f"{r[1]} {r[3]} {r[4]}" if a.full else trim(r)) for r in sel])
    print("\n".join(out))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sid")
    ap.add_argument("--print", dest="do_print", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--compacted", action="store_true",
                    help="print epoch-ms of the most recent compaction marker in the DB (0 if none) — for harness onboarding hooks")
    ap.add_argument("--agent", nargs=2, metavar=("KIND", "TEXT"),
                    help="append a semantic line: T (task/intent=...), D (decision+reason), C (COMPLETE ...)")
    ap.add_argument("--tasks", action="store_true", help="task-block map (read this first)")
    ap.add_argument("--task", metavar="SLUG", help="print T block(s) matching SLUG")
    ap.add_argument("--grep", metavar="PAT", help="regex over lines; hit + block header")
    ap.add_argument("--since", metavar="HH[:MM[:SS]]", help="window from time")
    ap.add_argument("--at", metavar="HH[:MM[:SS]]", help="full payloads at that second")
    ap.add_argument("--last", type=int, metavar="N", help="last N lines")
    ap.add_argument("--kind", metavar="K,K", help="filter kinds, e.g. T,D,C")
    ap.add_argument("--ctx", type=int, default=0, help="context lines after grep hits")
    ap.add_argument("--full", action="store_true", help="no trimming")
    ap.add_argument("--cap", type=int, default=400, help="max printed lines")
    args = ap.parse_args()
    if args.agent:
        kind = args.agent[0].upper()
        if kind not in ("T", "D", "C"):
            print("REJECTED: agent lines are T (intent header), D (decision), C (COMPLETE) only")
            return 1
        return agent_line(args.sid, kind, args.agent[1])
    if args.check:
        return check(args.sid)
    if args.compacted:
        db = open_db()
        t = db.execute(
            "select max(time_created) from session_message "
            "where session_id=? and type='compaction'",
            (args.sid,)).fetchone()[0] or 0
        print(t)
        return 0
    if any([args.tasks, args.task, args.grep, args.since, args.at, args.last, args.kind]):
        return query(args.sid, args)
    n = cmd(args.sid, args.do_print)
    if args.do_print:
        print(f"[gc-index] appended {n} mechanical line(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
