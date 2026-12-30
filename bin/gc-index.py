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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sid")
    ap.add_argument("--print", dest="do_print", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--agent", nargs=2, metavar=("KIND", "TEXT"),
                    help="append a semantic line: T (task/intent=...), D (decision+reason), C (COMPLETE ...)")
    args = ap.parse_args()
    if args.agent:
        kind = args.agent[0].upper()
        if kind not in ("T", "D", "C"):
            print("REJECTED: agent lines are T (intent header), D (decision), C (COMPLETE) only")
            return 1
        return agent_line(args.sid, kind, args.agent[1])
    if args.check:
        return check(args.sid)
    n = cmd(args.sid, args.do_print)
    if args.do_print:
        print(f"[gc-index] appended {n} mechanical line(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
