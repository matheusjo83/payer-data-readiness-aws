#!/usr/bin/env python3
"""What the C1 workload produced, from its task logs: exact values, compared between runs (D-110).

    python tools/contract/compare_runs.py --out FILE RUN [RUN ...] [--baseline FACTS]

RUN is an output directory of tools/contract/run.py. Two parts, never mixed:

  exact      must be the same in every run of one image: generator settings, rows of every load,
             FHIR resources by type, dbt totals, warnings with their rows, coverage. The exit code
             is 1 if a run did not pass or two runs differ here.
  observed   varies: seconds and peak memory of each step. Every run's value is listed; nothing is
             judged and no statistical claim is made.

--baseline compares with the kept facts of an earlier AWS run (tools/eef_report facts, for example
rc.7 on upstream v3.9.0). A difference is listed for investigation: it never changes the exit code
and is never attributed to a cause here. Standard library only, no cloud call.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.evidence import workload_facts
from tools.evidence.collector import DBT_DONE


def dbt_total(lines: list[str]) -> dict:
    found = [m for raw in lines if (m := DBT_DONE.search(workload_facts.message(raw)[1]))]
    if not found:
        return {}
    p, w, e, s, n, t = found[-1].groups()
    return {"pass": int(p), "warn": int(w), "error": int(e), "skip": int(s), "no_op": int(n or 0), "total": int(t)}


def exact(parsed: dict, dbt: dict) -> dict:
    """One flat {name: value}, so two runs compare key by key and a missing value is a difference."""
    out = dict(parsed.get("facts", {}))
    out.update({f"rows {x['table']}": x["rows"] for x in parsed.get("loaded", [])})
    out.update({f"dbt {k}": v for k, v in dbt.items()})
    out.update({f"dbt warning {x['test']}": x["rows"] for x in parsed.get("dbt_warnings", [])})
    out.update({f"dbt coverage {x['layer']} {k}": v for x in parsed.get("dbt_coverage", [])
                for k, v in x.items() if k != "layer"})
    by_type = workload_facts.fhir_by_type(parsed)
    if by_type:
        out.update({"fhir resources": sum(by_type.values()), "fhir resource types": len(by_type)})
    return out


def read_run(d: Path) -> dict:
    result = json.loads((d / "result.json").read_text())
    lines = [ln for p in sorted(d.glob("task-*.log")) for ln in p.read_text().splitlines()]
    return {"passed": result["passed"], "image_id": result["image_id"], "commit": result["commit"],
            "exact": exact(workload_facts.parse(lines), dbt_total(lines)),
            "observed": {s["step"]: {"seconds": s.get("seconds"), "peak_rss_mb": s.get("peak_rss_mb")}
                         for s in result.get("steps", [])}}


def differences(a: dict, b: dict) -> dict:
    return {k: [a.get(k), b.get(k)] for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}


def baseline_exact(facts: dict) -> dict:
    dbt = facts.get("dbt") or {}
    return exact(facts.get("workload", {}), dbt[-1] if isinstance(dbt, list) and dbt else dbt if isinstance(dbt, dict) else {})


def compare(runs: list[dict], baseline: dict | None = None) -> dict:
    first = runs[0]
    between = {f"run 1 and run {i}": d for i, r in enumerate(runs[1:], 2) if (d := differences(first["exact"], r["exact"]))}
    out = {"schema": "pdr-c1-expected/1", "class": "simulated", "runs": len(runs),
           "image_ids": sorted({r["image_id"] for r in runs}), "commit": first["commit"],
           "all_passed": all(r["passed"] for r in runs), "exact_values": len(first["exact"]),
           "differences_between_runs": between, "exact": first["exact"],
           "observed": {s: {k: [r["observed"].get(s, {}).get(k) for r in runs] for k in ("seconds", "peak_rss_mb")}
                        for s in first["observed"]}}
    out["identical"] = bool(first["exact"]) and not between and len(out["image_ids"]) == 1
    if baseline is not None:
        out["differences_from_baseline"] = differences(baseline, first["exact"])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--baseline", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    base = baseline_exact(json.loads(args.baseline.read_text())) if args.baseline else None
    doc = compare([read_run(d) for d in args.runs], base)
    args.out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: doc.get(k) for k in ("runs", "all_passed", "identical", "exact_values", "differences_between_runs",
                                              "differences_from_baseline")}, indent=1))
    return 0 if doc["all_passed"] and doc["identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
