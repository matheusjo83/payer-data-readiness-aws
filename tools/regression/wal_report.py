#!/usr/bin/env python3
"""Slot backlog investigation report (D-54): how far the legacy server's WAL advanced against
where the CDC slot stood, at the same points of every run.

    python tools/regression/wal_report.py --run LABEL=DIR [--run ...] --out DIR

Each DIR is a regression run with wal_probe.jsonl (tools/regression/wal_probe.py) and
cdc_slot_status.json (snapshot.py export: upstream's loader records one slot observation at the
start of each CDC sync). LABEL is free text, e.g. "adapted-control-3".

The slot does not exist before sync 1: sync 1 creates it, and it confirms nothing until sync 2
reads the changes. So the backlog sync 2 reads (upstream's slot_max_pending_mb) is

    backlog = WAL position at C  -  slot start (its confirmed_flush_lsn, set when it was created)

and the two terms are reported apart. Points, the same in every run:
  P  the server's first sample          S0 the last sample without the slot
  S  the first sample with the slot     C  the last sample before sync 2 (the loader's observed_at)
Every run starts from a fresh server with the same dataset, so absolute LSNs are comparable
between runs. Counter deltas (pg_stat_wal, pg_stat_bgwriter) between S and C; associations are
listed as associations, never as causes. Autovacuum and autoanalyze runs per table
(pg_stat_user_tables, D-55) are placed against the same points. Informational: no verdict, no tolerance, exit 0.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path

WAL = ("wal_records", "wal_fpi", "wal_bytes")
BGW = ("checkpoints_timed", "checkpoints_req", "buffers_checkpoint", "buffers_clean", "buffers_backend")


def ts(text: str) -> float:
    """ISO time, also DuckDB's '2026-12-07 17:29:52.63024-03', to epoch seconds."""
    t = text.strip().replace(" ", "T", 1)
    if len(t) > 3 and t[-3] in "+-" and t[-3:].lstrip("+-").isdigit():
        t += ":00"
    return datetime.fromisoformat(t).timestamp()


def slot_of(sample: dict, name: str) -> dict | None:
    return next((s for s in sample.get("slots") or [] if s.get("slot_name") == name), None)


def run_points(run: Path) -> dict:
    probe_path, obs_path = run / "wal_probe.jsonl", run / "cdc_slot_status.json"
    if not probe_path.is_file() or not obs_path.is_file():
        return {"error": f"missing {', '.join(p.name for p in (probe_path, obs_path) if not p.is_file())}"}
    samples = [json.loads(ln) for ln in probe_path.read_text().splitlines() if ln.strip()]
    ok = [s for s in samples if "error" not in s]
    for s in ok:
        s["_t"] = ts(s["local_time"])
    obs = [o for o in (json.loads(obs_path.read_text()).get("observations") or []) if o.get("action") == "sync"]
    out = {"samples": len(samples), "samples_failed": len(samples) - len(ok),
           "observations": [{k: o.get(k) for k in ("observed_at", "slot_name", "pending_bytes", "retained_bytes")}
                            for o in obs]}
    if len(obs) < 2 or not ok:
        out["error"] = f"{len(obs)} sync observations, {len(ok)} probe samples"
        return out
    slot = obs[-1]["slot_name"]
    t2 = ts(obs[-1]["observed_at"])
    with_slot = [s for s in ok if slot_of(s, slot)]
    if not with_slot:
        out["error"] = f"slot {slot} never seen by the probe"
        return out
    p, s = ok[0], with_slot[0]
    s0 = next((x for x in reversed(ok) if x["_t"] < s["_t"] and not slot_of(x, slot)), None)
    c = next((x for x in reversed(with_slot) if x["_t"] <= t2), None)

    def point(x):
        if x is None:
            return None
        sl = slot_of(x, slot)
        return {"local_time": x["local_time"], "wal_lsn": x["wal_lsn"], "wal_lsn_bytes": x["wal_lsn_bytes"],
                "confirmed_flush_bytes": sl and sl["confirmed_flush_bytes"],
                "pg_stat_wal": {k: x["pg_stat_wal"].get(k) for k in (*WAL, "stats_reset")},
                "pg_stat_bgwriter": {k: x["pg_stat_bgwriter"].get(k) for k in (*BGW, "stats_reset")}}

    out["slot"] = slot
    out["points"] = {"P": point(p), "S0": point(s0), "S": point(s), "C": point(c)}
    if c is None:
        out["error"] = "no sample with the slot before sync 2"
        return out
    # D-55: autovacuum and autoanalyze runs per table, placed against the slot's creation (S)
    # and sync 2 (C): each counter increase between two consecutive samples, with the WAL the
    # server wrote between those samples (association only)
    events, prev = [], None
    for x in ok:
        av = x.get("autovacuum")
        if av is not None and prev is not None and prev.get("autovacuum") is not None:
            for table, cur in av.items():
                old = prev["autovacuum"].get(table) or {}
                for k in ("autovacuum_count", "autoanalyze_count"):
                    if (cur.get(k) or 0) > (old.get(k) or 0):
                        when = "before the slot" if x["_t"] <= s["_t"] else (
                            "between slot creation and sync 2" if x["_t"] <= c["_t"] else "after sync 2")
                        events.append({"sample_time": x["local_time"], "table": table, "counter": k,
                                       "increase": cur[k] - (old.get(k) or 0), "when": when,
                                       "last_time": cur.get(k.replace("_count", "").replace("auto", "last_auto")),
                                       "wal_bytes_since_previous_sample": x["wal_lsn_bytes"] - prev["wal_lsn_bytes"]})
        prev = x
    out["autovacuum_events"] = events if any("autovacuum" in x for x in ok) else None
    start = slot_of(c, slot)["confirmed_flush_bytes"]
    same = all(c[v].get("stats_reset") == s[v].get("stats_reset") for v in ("pg_stat_wal", "pg_stat_bgwriter"))
    out["decomposition"] = {
        "first_lsn": p["wal_lsn_bytes"],
        "lsn_before_slot": s0 and s0["wal_lsn_bytes"],
        "slot_start": start,
        "slot_start_moved_before_sync2": start != slot_of(s, slot)["confirmed_flush_bytes"],
        "lsn_at_C": c["wal_lsn_bytes"],
        "backlog_probe": c["wal_lsn_bytes"] - start,
        "backlog_loader": obs[-1]["pending_bytes"],
        "seconds_S_to_C": round(c["_t"] - s["_t"], 2),
        "counters_comparable": same,
        **{f"{k}_delta_S_to_C": (c["pg_stat_wal"][k] - s["pg_stat_wal"][k]) if same else None for k in WAL},
        **{f"{k}_delta_S_to_C": (c["pg_stat_bgwriter"][k] - s["pg_stat_bgwriter"][k]) if same else None for k in BGW},
    }
    return out


SLOT_GATE = ("loader and probe at the same point", "slot confirmed after sync 2")


def slot_gate(run: Path) -> dict:
    """The per-run conditions of the slot gate (A-45); the cross-run condition, the CDC data exact,
    is judged by classify.py. Each condition is passed: true or false, never assumed: a missing
    piece of evidence (probe, loader observation, watermark) fails it with the reason.

    Positions, recorded separately (bytes from 0/0):
      slot start           the slot's confirmed_flush_lsn when the probe first sees it (sync 1
                           creates the slot)
      confirmed before     the slot's confirmed_flush_lsn at C, the last sample before sync 2's
                           loader observation
      confirmed after      the slot's confirmed_flush_lsn at the probe's last sample, after sync 2
      consumed             what sync 2 actually consumed: the loader's watermark (bronze._cdc_state
                           last_commit_lsn, the commit LSN it stored with the changes and advanced
                           the slot to), not the server's current LSN, which includes writes that
                           are not part of the batch
    Conditions:
      loader and probe at the same point  the loader's backlog is current LSN - confirmed_flush_lsn
          at its observation; with the probe's confirmed_flush_lsn at C, the LSN it implies lies
          between the probe's WAL position at C and at the first sample after the observation
      slot confirmed after sync 2         after the observation the probe sees the slot's
          confirmed_flush_lsn only move forward, never past the consumed position, and end on it
    """
    out: dict = {"positions": {}, "conditions": {}}
    cond = out["conditions"]

    def fail_all(why):
        for c in SLOT_GATE:
            cond.setdefault(c, {"passed": False, "detail": why})
        return out

    probe_path, obs_path, cap_path = run / "wal_probe.jsonl", run / "cdc_slot_status.json", run / "cdc_capture.json"
    missing = [p.name for p in (probe_path, obs_path) if not p.is_file()]
    if missing:
        return fail_all(f"missing evidence: {', '.join(missing)}")
    ok = [x for x in (json.loads(ln) for ln in probe_path.read_text().splitlines() if ln.strip()) if "error" not in x]
    for x in ok:
        x["_t"] = ts(x["local_time"])
    obs = [o for o in (json.loads(obs_path.read_text()).get("observations") or []) if o.get("action") == "sync"]
    if len(obs) < 2:
        return fail_all(f"missing evidence: {len(obs)} sync observations, two expected")
    slot, t2, pending = obs[-1]["slot_name"], ts(obs[-1]["observed_at"]), obs[-1].get("pending_bytes")
    with_slot = [x for x in ok if slot_of(x, slot)]
    c = next((x for x in reversed(with_slot) if x["_t"] <= t2), None)
    nxt = next((x for x in ok if x["_t"] > t2), None)
    after = [x for x in with_slot if x["_t"] > t2]
    cap = json.loads(cap_path.read_text()) if cap_path.is_file() else {}
    state = next((r for r in cap.get("state") or [] if r.get("slot_name") == slot), None)
    consumed = state and state.get("last_commit_lsn")
    pos = out["positions"]
    pos["slot start"] = slot_of(with_slot[0], slot)["confirmed_flush_bytes"] if with_slot else None
    pos["confirmed before"] = slot_of(c, slot)["confirmed_flush_bytes"] if c else None
    pos["confirmed after"] = slot_of(after[-1], slot)["confirmed_flush_bytes"] if after else None
    pos["consumed"] = consumed
    pos["WAL at C"] = c and c["wal_lsn_bytes"]
    pos["WAL after the observation"] = nxt and nxt["wal_lsn_bytes"]
    pos["backlog, loader"] = pending
    pos["backlog, probe at C"] = c and c["wal_lsn_bytes"] - slot_of(c, slot)["confirmed_flush_bytes"]

    if c is None or nxt is None or pending is None:
        cond[SLOT_GATE[0]] = {"passed": False, "detail": "missing evidence: no probe sample "
                              + ("before" if c is None else "after" if nxt is None else "(loader backlog missing)")
                              + " the loader's sync 2 observation"}
    else:
        implied = pos["confirmed before"] + pending
        okb = c["wal_lsn_bytes"] <= implied <= nxt["wal_lsn_bytes"]
        cond[SLOT_GATE[0]] = {"passed": okb, "detail": (
            f"loader's implied WAL position {implied} {'within' if okb else 'outside'} the probe's "
            f"[{c['wal_lsn_bytes']}, {nxt['wal_lsn_bytes']}]; backlog loader {pending}, probe at C {pos['backlog, probe at C']}")}

    if consumed is None:
        why = cap.get("state_error") or ("cdc_capture.json not exported" if not cap_path.is_file() else "no watermark row")
        cond[SLOT_GATE[1]] = {"passed": False, "detail": f"missing evidence: consumed position ({why})"}
    elif not after:
        cond[SLOT_GATE[1]] = {"passed": False, "detail": "missing evidence: no probe sample with the slot after sync 2"}
    else:
        seq = [slot_of(x, slot)["confirmed_flush_bytes"] for x in after]
        forward = all(b >= a for a, b in zip([pos["confirmed before"], *seq], seq, strict=False))
        within = max(seq) <= consumed
        ends = seq[-1] == consumed
        reached = next((x for x in after if slot_of(x, slot)["confirmed_flush_bytes"] == consumed), None)
        pos["seconds to confirm"] = reached and round(reached["_t"] - t2, 2)
        cond[SLOT_GATE[1]] = {"passed": forward and within and ends, "detail": (
            f"confirmed_flush_lsn after sync 2 ends at {seq[-1]}, consumed {consumed}"
            + ("" if forward else "; moved backward") + ("" if within else "; went past the consumed position")
            + (f"; reached {pos['seconds to confirm']} s after the observation" if reached else "; never reached"))}
    return out


def pearson(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys, strict=True) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    mx, my = (sum(q[i] for q in pairs) / len(pairs) for i in (0, 1))
    sx = math.sqrt(sum((q[0] - mx) ** 2 for q in pairs))
    sy = math.sqrt(sum((q[1] - my) ** 2 for q in pairs))
    return None if sx == 0 or sy == 0 else round(sum((q[0] - mx) * (q[1] - my) for q in pairs) / (sx * sy), 3)


COLUMNS = (("first_lsn", "First LSN"), ("lsn_before_slot", "LSN before the slot"), ("slot_start", "Slot start"),
           ("lsn_at_C", "LSN at sync 2"), ("backlog_probe", "Backlog, probe"), ("backlog_loader", "Backlog, loader"),
           ("seconds_S_to_C", "Seconds S→C"), ("wal_records_delta_S_to_C", "WAL records Δ"),
           ("wal_fpi_delta_S_to_C", "Full-page images Δ"), ("checkpoints_timed_delta_S_to_C", "Checkpoints timed Δ"),
           ("checkpoints_req_delta_S_to_C", "Checkpoints requested Δ"),
           ("buffers_checkpoint_delta_S_to_C", "Buffers by checkpoint Δ"))


def markdown(runs: dict) -> str:
    lines = ["# Slot backlog investigation (D-54): WAL position against slot start", "",
             ("Measured on GitHub-hosted runners, x86_64; informational, no verdict, no tolerance. Sync 1 creates the "
             "slot, which confirms nothing until sync 2: backlog = LSN at sync 2 - slot start. Bytes; S = first probe "
             "sample with the slot, C = last sample before sync 2. Every run listed, extremes included."), "",
             "| Run | " + " | ".join(h for _, h in COLUMNS) + " | Probe samples (failed) |",
             "|---|" + "---|" * (len(COLUMNS) + 1)]
    for label, r in runs.items():
        d = r.get("decomposition")
        if d is None:
            lines.append(f"| {label} | {r.get('error')} |" + " |" * len(COLUMNS))
            continue
        lines.append(f"| {label} | " + " | ".join(str(d.get(k)) for k, _ in COLUMNS)
                     + f" | {r['samples']} ({r['samples_failed']}) |")
    lines += ["", "## Autovacuum and autoanalyze runs (pg_stat_user_tables, D-55; association only)", "",
              ("Counter increases between consecutive probe samples, placed against the slot's creation and sync 2, with "
              "the WAL the server wrote between those two samples (all writers, not only the autovacuum worker)."), "",
              "| Run | Before the slot | Between slot creation and sync 2 | After sync 2 |", "|---|---|---|---|"]
    for label, r in runs.items():
        ev = r.get("autovacuum_events")
        if ev is None:
            lines.append(f"| {label} | not recorded | | |")
            continue
        cell = {w: "; ".join(f"{e['table']} {e['counter'].split('_')[0]} @{e['sample_time'][11:22]} "
                             f"(+{e['wal_bytes_since_previous_sample']} B)" for e in ev if e["when"] == w) or "-"
                for w in ("before the slot", "between slot creation and sync 2", "after sync 2")}
        lines.append(f"| {label} | {cell['before the slot']} | {cell['between slot creation and sync 2']} | "
                     f"{cell['after sync 2']} |")
    groups: dict[str, list[dict]] = {}
    for label, r in runs.items():
        if r.get("decomposition"):
            groups.setdefault(label.split("-")[0], []).append(r["decomposition"])
    lines += ["", "## Associations with the loader's backlog, per side (Pearson; association only, not a cause)", "",
              ("Per side: the two sides' servers differ, so pooling them would mix their differences into the "
              "association. `None`: the quantity does not vary within the side, or fewer than three runs."), ""]
    keys = ("slot_start", "lsn_at_C", "seconds_S_to_C", "wal_fpi_delta_S_to_C", "checkpoints_timed_delta_S_to_C",
            "checkpoints_req_delta_S_to_C")
    lines += ["| Side | Runs | " + " | ".join(f"`{k}`" for k in keys) + " |", "|---|---|" + "---|" * len(keys)]
    for side, rows in groups.items():
        y = [d["backlog_loader"] for d in rows]
        lines.append(f"| {side} | {len(rows)} | " + " | ".join(str(pearson([d.get(k) for d in rows], y)) for k in keys) + " |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", action="append", required=True, help="LABEL=DIR")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    runs = {}
    for spec in args.run:
        label, _, d = spec.partition("=")
        runs[label] = run_points(Path(d))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "slot_backlog.json").write_text(json.dumps(runs, indent=2, default=str) + "\n")
    (args.out / "slot_backlog.md").write_text(markdown(runs))
    print(markdown(runs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
