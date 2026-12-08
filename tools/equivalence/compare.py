#!/usr/bin/env python3
"""Equivalence report of a reference and an adapted run (0.3-09, design §4).

Compared, in order (nothing else is compared if the datasets differ):
  1. dataset fingerprint (snapshot.py fingerprint): must be identical;
  2. step outcomes (run.py steps.json): exit code of every step;
  3. dbt results (data/dbt_run_results.json): status and failure count per node;
  4. every gold relation: columns, then EXCEPT ALL in both directions; for a relation that
     differs, the columns whose values differ (multiset per column) are listed;
  5. row counts of every lakehouse relation;
  6. upstream's reports (quality snapshot, API, security, prior authorization, CDC
     reconciliation, slot drill, conformance, validation): every JSON leaf, except values that
     are timings, resources or run identity (VOLATILE_KEYS, reported as excluded).

Exclusions are explicit: tools/equivalence/volatile.json lists, per gold relation, columns known
to differ between any two runs (load timestamps, run ids) with the reason; they are reported.

    python tools/equivalence/compare.py --reference DIR --adapted DIR --out DIR
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Keys of report values that measure time, resources or the run itself, not the data.
VOLATILE_KEYS = re.compile(
    r"(^|_)(seconds|secs|elapsed|duration|time|timestamp|ts|ms|started|finished|generated|created|updated"
    r"|run_id|run_started_at|invocation_id|at|date|mb|bytes|memory|cpu|rss|pid|host|hostname|port|url"
    r"|branch|commit|sha|ci_event|ci_run|thread_id|adapter_response|execution_time|compiled_code)$", re.I)


def load_json(path: Path):
    return json.loads(path.read_text()) if path.is_file() else None


def flatten(value, prefix=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from flatten(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, value


def volatile(path: str) -> bool:
    return any(VOLATILE_KEYS.search(part) for part in re.split(r"[.\[\]]+", path) if part and not part.isdigit())


def compare_steps(ref, ada, known: dict):
    """Equal when every step has the same exit code on both sides and any failure is a listed
    environment failure (volatile.json: same on both sides, cause outside the adapters)."""
    r = {s["step"]: s["exit"] for s in (ref or {}).get("steps", [])}
    a = {s["step"]: s["exit"] for s in (ada or {}).get("steps", [])}
    order = list(r) + [s for s in a if s not in r]
    diffs = [{"step": s, "reference": r.get(s), "adapted": a.get(s)} for s in order if r.get(s) != a.get(s)]
    failed = [f"{s} (reference)" for s in order if r.get(s) not in (0, None)] + \
             [f"{s} (adapted)" for s in order if a.get(s) not in (0, None)]
    both = [s for s in order if r.get(s) not in (0, None) and r.get(s) == a.get(s)]
    unexplained = [s for s in both if s not in known]
    return {"equal": bool(r) and not diffs and not unexplained, "differences": diffs, "failed": failed,
            "failed_on_both_sides_known": {s: known[s] for s in both if s in known},
            "failed_on_both_sides_unexplained": unexplained}


def compare_dbt(ref, ada):
    def nodes(doc):
        return {n["unique_id"]: (n.get("status"), n.get("failures")) for n in (doc or {}).get("results", [])}
    r, a = nodes(ref), nodes(ada)
    diffs = [{"node": k, "reference": r.get(k), "adapted": a.get(k)} for k in sorted(set(r) | set(a)) if r.get(k) != a.get(k)]
    return {"equal": bool(r) and not diffs, "nodes": len(r), "differences": diffs[:200], "difference_count": len(diffs)}


def compare_gold(ref_dir: Path, ada_dir: Path, excluded: dict):
    import duckdb

    con = duckdb.connect()
    names = sorted({p.stem for p in ref_dir.glob("*.parquet")} | {p.stem for p in ada_dir.glob("*.parquet")})
    out, all_equal = {}, bool(names)
    for name in names:
        rp, ap = ref_dir / f"{name}.parquet", ada_dir / f"{name}.parquet"
        if not (rp.is_file() and ap.is_file()):
            out[name] = {"equal": False, "missing_in": "reference" if not rp.is_file() else "adapted"}
            all_equal = False
            continue
        rcols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM '{rp}'").fetchall()]
        acols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM '{ap}'").fetchall()]
        if rcols != acols:
            out[name] = {"equal": False, "columns": {"reference": rcols, "adapted": acols}}
            all_equal = False
            continue
        skip = [c for c in excluded.get(name, {}) if c in rcols]
        cols = ", ".join(f'"{c}"' for c in rcols if c not in skip) or "1"
        rows = con.execute(f"SELECT count(*) FROM '{rp}'").fetchone()[0], con.execute(f"SELECT count(*) FROM '{ap}'").fetchone()[0]
        only_ref = con.execute(f"SELECT count(*) FROM (SELECT {cols} FROM '{rp}' EXCEPT ALL SELECT {cols} FROM '{ap}')").fetchone()[0]
        only_ada = con.execute(f"SELECT count(*) FROM (SELECT {cols} FROM '{ap}' EXCEPT ALL SELECT {cols} FROM '{rp}')").fetchone()[0]
        entry = {"equal": only_ref == 0 and only_ada == 0, "rows": {"reference": rows[0], "adapted": rows[1]},
                 "only_in_reference": only_ref, "only_in_adapted": only_ada}
        if skip:
            entry["excluded_columns"] = skip
        if not entry["equal"]:
            entry["differing_columns"] = [c for c in rcols if c not in skip and con.execute(
                f'SELECT (SELECT count(*) FROM (SELECT "{c}" FROM \'{rp}\' EXCEPT ALL SELECT "{c}" FROM \'{ap}\')) + '
                f'(SELECT count(*) FROM (SELECT "{c}" FROM \'{ap}\' EXCEPT ALL SELECT "{c}" FROM \'{rp}\'))').fetchone()[0]]
            all_equal = False
        out[name] = entry
    return {"equal": all_equal, "relations": len(names), "tables": out}


def compare_counts(ref, ada, ignore: list[str]):
    r, a = ref or {}, ada or {}
    diffs = {k: {"reference": r.get(k), "adapted": a.get(k)} for k in sorted(set(r) | set(a))
             if r.get(k) != a.get(k) and k not in ignore}
    return {"equal": bool(r) and not diffs, "relations": len(r), "differences": diffs,
            "ignored": [k for k in ignore if r.get(k) != a.get(k)]}


def compare_reports(ref_dir: Path, ada_dir: Path):
    out, all_equal = {}, True
    names = sorted({p.relative_to(ref_dir).as_posix() for p in ref_dir.rglob("*.json")} |
                   {p.relative_to(ada_dir).as_posix() for p in ada_dir.rglob("*.json")})
    for rel in names:
        if rel.endswith("dbt_run_results.json"):
            continue  # compared node by node above
        r, a = load_json(ref_dir / rel), load_json(ada_dir / rel)
        if r is None or a is None:
            out[rel] = {"equal": False, "missing_in": "reference" if r is None else "adapted"}
            all_equal = False
            continue
        rf, af = dict(flatten(r)), dict(flatten(a))
        keys = sorted(set(rf) | set(af))
        excluded = [k for k in keys if volatile(k)]
        diffs = [{"path": k, "reference": rf.get(k), "adapted": af.get(k)} for k in keys
                 if not volatile(k) and rf.get(k) != af.get(k)]
        out[rel] = {"equal": not diffs, "values": len(keys), "excluded_values": len(excluded),
                    "differences": diffs[:100], "difference_count": len(diffs)}
        all_equal = all_equal and not diffs
    return {"equal": all_equal and bool(names), "reports": out}


def markdown(report: dict) -> str:
    lines = [f"# Equivalence report: {report['label']}", "",
             f"Result: **{'EQUIVALENT' if report['equivalent'] else 'DIFFERENCES FOUND'}** (measured)", "",
             "| Check | Result | Detail |", "|---|---|---|"]
    fp = report["fingerprint"]
    lines.append(f"| Dataset fingerprint | {'equal' if fp['equal'] else 'DIFFERENT'} | {fp.get('reference')} |")
    for key, title in (("steps", "Step outcomes"), ("dbt", "dbt results"), ("gold", "Gold relations (EXCEPT ALL)"),
                       ("counts", "Row counts, all schemas"), ("reports", "Upstream reports")):
        section = report.get(key)
        if section is None:
            lines.append(f"| {title} | not compared | datasets differ |")
            continue
        detail = {"steps": lambda s: f"failed: {', '.join(s['failed']) or 'none'}",
                  "dbt": lambda s: f"{s['nodes']} nodes, {s['difference_count']} differences",
                  "gold": lambda s: f"{s['relations']} relations, {sum(not t['equal'] for t in s['tables'].values())} differ",
                  "counts": lambda s: f"{s['relations']} relations, {len(s['differences'])} differ",
                  "reports": lambda s: f"{len(s['reports'])} reports, {sum(not r['equal'] for r in s['reports'].values())} differ"}[key](section)
        lines.append(f"| {title} | {'equal' if section['equal'] else 'DIFFERENT'} | {detail} |")
    gold = report.get("gold") or {"tables": {}}
    bad = {k: v for k, v in gold["tables"].items() if not v["equal"]}
    if bad:
        lines += ["", "## Gold relations that differ", "", "| Relation | Rows (ref / adapted) | Only in ref / adapted | Columns that differ |", "|---|---|---|---|"]
        for k, v in bad.items():
            rows = v.get("rows", {})
            lines.append(f"| {k} | {rows.get('reference')} / {rows.get('adapted')} | {v.get('only_in_reference')} / "
                         f"{v.get('only_in_adapted')} | {', '.join(v.get('differing_columns', [])) or v.get('missing_in', 'schema')} |")
    known = (report.get("steps") or {}).get("failed_on_both_sides_known") or {}
    if known:
        lines += ["", "## Steps that fail on both sides for a listed environment reason", ""]
        lines += [f"- {k}: {v}" for k, v in known.items()]
    excluded = {k: v["excluded_columns"] for k, v in gold["tables"].items() if v.get("excluded_columns")}
    if excluded:
        lines += ["", "## Excluded columns (tools/equivalence/volatile.json)", ""]
        lines += [f"- {k}: {', '.join(v)}" for k, v in excluded.items()]
    reps = report.get("reports") or {"reports": {}}
    for name, r in reps["reports"].items():
        if not r["equal"]:
            lines += ["", f"## {name}: differences", ""]
            lines += [f"- `{d['path']}`: {json.dumps(d['reference'])} / {json.dumps(d['adapted'])}"
                      for d in r.get("differences", [])[:30]] or [f"- missing in {r.get('missing_in')}"]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--reference", type=Path, required=True)
    ap.add_argument("--adapted", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--label", default="1x")
    args = ap.parse_args(argv)
    config = json.loads((HERE / "volatile.json").read_text())
    excluded = {k: list(v) for k, v in config["gold_columns"].items()}
    fr, fa = load_json(args.reference / "fingerprint.json") or {}, load_json(args.adapted / "fingerprint.json") or {}
    report = {"label": args.label, "fingerprint": {"equal": bool(fr) and fr.get("digest") == fa.get("digest"),
                                                    "reference": fr.get("digest"), "adapted": fa.get("digest")}}
    report["steps"] = compare_steps(load_json(args.reference / "steps.json"), load_json(args.adapted / "steps.json"),
                                    config.get("environment_failures", {}))
    if report["fingerprint"]["equal"]:
        rr, ar = args.reference / "reports" / "data", args.adapted / "reports" / "data"
        report["dbt"] = compare_dbt(load_json(rr / "dbt_run_results.json"), load_json(ar / "dbt_run_results.json"))
        report["gold"] = compare_gold(args.reference / "gold", args.adapted / "gold", excluded)
        report["counts"] = compare_counts(load_json(args.reference / "counts.json"), load_json(args.adapted / "counts.json"),
                                          list(config["count_relations"]))
        report["reports"] = compare_reports(rr, ar)
    sections = ["fingerprint", "steps", "dbt", "gold", "counts", "reports"]
    report["equivalent"] = all(report.get(s, {}).get("equal") for s in sections)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "equivalence.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    (args.out / "equivalence.md").write_text(markdown(report))
    print(markdown(report))
    return 0 if report["equivalent"] else 1


if __name__ == "__main__":
    sys.exit(main())
