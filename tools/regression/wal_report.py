#!/usr/bin/env python3
"""Slot backlog investigation report (D-54): how far the legacy server's WAL advanced against
how far the CDC slot confirmed, at the same points of every run.

    python tools/regression/wal_report.py --run LABEL=DIR [--run ...] --out DIR

Each DIR is a regression run with wal_probe.jsonl (tools/regression/wal_probe.py) and
cdc_slot_status.json (snapshot.py export: upstream's loader records one slot observation at the
start of each CDC sync). LABEL is free text, e.g. "adapted v3.6.0 control-3".

Points, the same in every run, from the loader's own observations (observed_at):
  A  the last probe sample before sync 1      B  the first sample after A where the slot's
  C  the last probe sample before sync 2         confirmed_flush_lsn moved (sync 1 confirmed)
                                              D  the same after C (sync 2 confirmed)
Between B and C (sync 1 confirmed, sync 2 not started) the slot confirms nothing; the backlog
sync 2 then reads (upstream's slot_max_pending_mb) is the WAL the server wrote meanwhile. Raw
counters and deltas in bytes; pg_stat_wal and pg_stat_bgwriter deltas over the same interval.
Associations are listed, never taken as causes. Informational: no verdict, no tolerance, exit 0.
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
    t1, t2 = ts(obs[0]["observed_at"]), ts(obs[-1]["observed_at"])

    def before(t):
        c = [s for s in ok if s["_t"] <= t and slot_of(s, slot)]
        return c[-1] if c else None

    def confirmed_after(p):
        if p is None:
            return None
        base = slot_of(p, slot)["confirmed_flush_bytes"]
        return next((s for s in ok if s["_t"] > p["_t"] and slot_of(s, slot)
                     and slot_of(s, slot)["confirmed_flush_bytes"] != base), None)

    a = before(t1)
    b = confirmed_after(a)
    c = before(t2)
    d = confirmed_after(c)
    pts = {"A": a, "B": b, "C": c, "D": d}

    def point(p):
        if p is None:
            return None
        s = slot_of(p, slot)
        return {"local_time": p["local_time"], "wal_lsn": p["wal_lsn"], "wal_lsn_bytes": p["wal_lsn_bytes"],
                "confirmed_flush_lsn": s["confirmed_flush_lsn"], "confirmed_flush_bytes": s["confirmed_flush_bytes"],
                "pending_bytes": p["wal_lsn_bytes"] - s["confirmed_flush_bytes"],
                "pg_stat_wal": {k: p["pg_stat_wal"].get(k) for k in (*WAL, "stats_reset")},
                "pg_stat_bgwriter": {k: p["pg_stat_bgwriter"].get(k) for k in (*BGW, "stats_reset")}}

    out["slot"], out["points"] = slot, {k: point(v) for k, v in pts.items()}

    def delta(x, y):
        if x is None or y is None:
            return None
        same_reset = (x["pg_stat_wal"].get("stats_reset") == y["pg_stat_wal"].get("stats_reset")
                      and x["pg_stat_bgwriter"].get("stats_reset") == y["pg_stat_bgwriter"].get("stats_reset"))
        return {"seconds": round(y["_t"] - x["_t"], 2),
                "wal_advanced_bytes": y["wal_lsn_bytes"] - x["wal_lsn_bytes"],
                "slot_confirmed_bytes": slot_of(y, slot)["confirmed_flush_bytes"] - slot_of(x, slot)["confirmed_flush_bytes"],
                "counters_comparable": same_reset,
                **{f"{k}_delta": (y["pg_stat_wal"][k] - x["pg_stat_wal"][k]) if same_reset else None for k in WAL},
                **{f"{k}_delta": (y["pg_stat_bgwriter"][k] - x["pg_stat_bgwriter"][k]) if same_reset else None for k in BGW}}

    out["intervals"] = {"B to C (between the syncs)": delta(b, c), "A to C": delta(a, c), "C to D (sync 2)": delta(c, d)}
    out["sync2_observed_pending_bytes"] = obs[-1]["pending_bytes"]
    out["sync2_probe_pending_bytes"] = out["points"]["C"]["pending_bytes"] if c else None
    return out


def pearson(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys, strict=True) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    mx, my = (sum(p[i] for p in pairs) / len(pairs) for i in (0, 1))
    sx = math.sqrt(sum((p[0] - mx) ** 2 for p in pairs))
    sy = math.sqrt(sum((p[1] - my) ** 2 for p in pairs))
    return None if sx == 0 or sy == 0 else round(sum((p[0] - mx) * (p[1] - my) for p in pairs) / (sx * sy), 3)


def markdown(runs: dict) -> str:
    lines = ["# Slot backlog investigation (D-54): WAL advanced against slot confirmed", "",
             ("Measured on GitHub-hosted runners, x86_64; informational, no verdict, no tolerance. Between B (sync 1 "
             "confirmed) and C (sync 2 starts) the slot confirms nothing: the backlog sync 2 reads is the WAL the "
             "server wrote meanwhile. Every run listed, extremes included."), "",
             ("| Run | Sync 2 backlog, loader (bytes) | Backlog at C, probe (bytes) | B→C seconds | WAL advanced B→C "
             "(bytes) | Slot confirmed B→C (bytes) | WAL records Δ | Full-page images Δ | wal_bytes Δ | "
             "Checkpoints timed Δ | Checkpoints requested Δ | Buffers by checkpoint Δ | Probe samples (failed) |"),
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for label, r in runs.items():
        if r.get("error") and "intervals" not in r:
            lines.append(f"| {label} | {r.get('error')} |" + " |" * 11)
            continue
        i = r["intervals"]["B to C (between the syncs)"] or {}
        g = i.get
        lines.append(f"| {label} | {r['sync2_observed_pending_bytes']} | {r['sync2_probe_pending_bytes']} | {g('seconds')} | "
                     f"{g('wal_advanced_bytes')} | {g('slot_confirmed_bytes')} | {g('wal_records_delta')} | "
                     f"{g('wal_fpi_delta')} | {g('wal_bytes_delta')} | {g('checkpoints_timed_delta')} | "
                     f"{g('checkpoints_req_delta')} | {g('buffers_checkpoint_delta')} | {r['samples']} ({r['samples_failed']}) |")
    rows = [r for r in runs.values() if "intervals" in r and r["intervals"]["B to C (between the syncs)"]]
    y = [r["sync2_observed_pending_bytes"] for r in rows]
    lines += ["", f"## Associations with the sync 2 backlog (Pearson, n = {len(rows)}; association only, not a cause)", ""]
    for k in ("seconds", "wal_records_delta", "wal_fpi_delta", "checkpoints_timed_delta", "checkpoints_req_delta",
              "buffers_checkpoint_delta"):
        lines.append(f"- `{k}`: {pearson([r['intervals']['B to C (between the syncs)'].get(k) for r in rows], y)}")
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
