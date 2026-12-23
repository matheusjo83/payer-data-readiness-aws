#!/usr/bin/env python3
"""What the C1 workload produced, from its task logs: exact values, compared between runs (D-110).

    python tools/contract/compare_runs.py --out FILE RUN [RUN ...] [--approved FILE] [--reference FACTS]

RUN is an output directory of tools/contract/run.py. Two parts, never mixed:

  exact      must be the same in every run, by category: the conditions (image, contract, inputs,
             upstream), the tasks, the generators, rows by table, FHIR resources by type, dbt totals,
             every dbt node with its kind and result, warnings with their rows, coverage.
  observed   varies: seconds and peak memory of each step. Every run's value is listed; nothing is
             judged and no statistical claim is made.

Exit 1 if a run did not pass, two runs differ, a category is empty, the runs shared an environment,
or the values differ from the approved ones (--approved, by default tools/contract/c1-expected.json
once the owner has approved one; approved: D-116, upstream v3.10.0). A baseline is good only for the
upstream version and the inputs in its bound_conditions: with others, the comparison fails. This program never writes the approved file: its output is a
proposal, and approving it is a reviewed commit.

--reference compares with the kept facts of an earlier AWS run (rc.7 on upstream v3.9.0). Those
differences are listed for investigation: they never change the exit code and get no cause here.
Standard library only, no cloud call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.evidence import workload_facts
from tools.evidence.collector import DBT_DONE

APPROVED = ROOT / "tools" / "contract" / "c1-expected.json"
NODE_START = re.compile(r"\d+ of \d+ START (seed file|sql \w+ model|python \w+ model|test|unit_test) (\S+)")
NODE_END = re.compile(r"\d+ of \d+ (OK|PASS|WARN|FAIL|ERROR|SKIP|NO-OP)\b(.*?)[ .]*\[[^\]]*\]\s*$")
MOCK_NAME = re.compile(r"[a-z0-9]{8}")  # terraform test's mock value for a computed attribute: random in each render
REQUIRED = ("conditions", "tasks", "generators", "tables", "fhir types", "dbt totals", "dbt nodes")


def contract_sha256(contract: dict) -> str:
    """The rendered contract without the mock provider's random names."""
    def plain(v):
        if isinstance(v, dict):
            return {k: plain(x) for k, x in v.items()}
        if isinstance(v, list):
            return [plain(x) for x in v]
        return "<mock>" if isinstance(v, str) and MOCK_NAME.fullmatch(v) and any(c.isdigit() for c in v) else v
    return hashlib.sha256(json.dumps(plain(contract), sort_keys=True).encode()).hexdigest()


def dbt_nodes(lines: list[str]) -> dict:
    """{node: "kind: result"} for every node dbt announced; one without a result says so."""
    kinds, results = {}, {}
    for raw in lines:
        text = workload_facts.message(raw)[1]
        if m := NODE_START.search(text):
            kinds[m[2]] = m[1]
        elif (m := NODE_END.search(text)) and m[2].split():
            results[m[2].split()[-1].rstrip(".")] = m[1]
    return {n: f"{kinds.get(n, 'kind unknown')}: {results.get(n, 'no result')}" for n in {**kinds, **results}}


def dbt_total(lines: list[str]) -> dict:
    found = [m for raw in lines if (m := DBT_DONE.search(workload_facts.message(raw)[1]))]
    if not found:
        return {}
    p, w, e, s, n, t = found[-1].groups()
    return {"pass": int(p), "warn": int(w), "error": int(e), "skip": int(s), "no_op": int(n or 0), "total": int(t)}


def workload_values(parsed: dict, totals: dict) -> dict:
    types = workload_facts.fhir_by_type(parsed)
    return {"generators": dict(parsed.get("facts", {})),
            "tables": {x["table"]: x["rows"] for x in parsed.get("loaded", [])},
            "fhir types": {**types, "(all resources)": sum(types.values()), "(types)": len(types)} if types else {},
            "dbt totals": totals,
            "dbt warnings": {x["test"]: x["rows"] for x in parsed.get("dbt_warnings", [])},
            "dbt coverage": {f"{x['layer']} {k}": v for x in parsed.get("dbt_coverage", []) for k, v in x.items() if k != "layer"}}


def read_run(d: Path) -> dict:
    result = json.loads((d / "result.json").read_text())
    lines, nodes = [], {}
    for p in sorted(d.glob("task-*.log")):
        own = p.read_text().splitlines()
        lines += own
        step = p.stem.split("-", 2)[2]
        nodes.update({f"{step} {n}": v for n, v in dbt_nodes(own).items()})
    exact = workload_values(workload_facts.parse(lines), dbt_total(lines))
    contract = d / "contract.json"
    exact["conditions"] = {"image id": result["image_id"], "commit": result["commit"], "memory": result.get("memory"),
                           "contract sha256": contract_sha256(json.loads(contract.read_text())) if contract.is_file() else None,
                           **result.get("provenance", {})}
    exact["tasks"] = {f"{t['n']:02d} {t['command'][0]}": t["exit_code"] for t in result.get("tasks", [])}
    exact["dbt nodes"] = nodes
    steps = result.get("steps") or {}
    return {"name": d.name, "passed": result["passed"], "started_at": result.get("started_at"),
            "environment": result.get("environment") or {}, "exact": exact,
            "observed": {s["step"]: {"seconds": s.get("seconds"), "peak_rss_mb": s.get("peak_rss_mb")}
                         for s in steps.get("steps", [])}}


def differences(a: dict, b: dict) -> dict:
    """{category: {name: [a, b]}}: a value on one side only is a difference (null on the other)."""
    out = {}
    for c in sorted(set(a) | set(b)):
        x, y = a.get(c) or {}, b.get(c) or {}
        d = {k: [x.get(k), y.get(k)] for k in sorted(set(x) | set(y)) if x.get(k) != y.get(k)}
        if d:
            out[c] = d
    return out


def shared_environment(runs: list[dict]) -> list[str]:
    """Identifiers of the network, containers and database clusters: none may repeat between runs."""
    problems, seen = [], {}
    for r in runs:
        if not r["environment"]:
            problems.append(f"{r['name']}: no environment recorded")
        for k, v in r["environment"].items():
            if v in seen:
                problems.append(f"{k} of {r['name']} is also {seen[v]}")
            seen[v] = f"{k} of {r['name']}"
    return problems


def reference_differences(facts: dict, exact: dict) -> dict:
    totals = facts.get("dbt") or {}
    ref = workload_values(facts.get("workload", {}), (totals[-1] if isinstance(totals, list) and totals else totals) or {})
    return differences(ref, {c: exact.get(c, {}) for c in ref})


def compare(runs: list[dict], approved: dict | None = None, reference: dict | None = None) -> dict:
    first = runs[0]
    between = {f"{first['name']} and {r['name']}": d for r in runs[1:] if (d := differences(first["exact"], r["exact"]))}
    empty = [f"{r['name']}: {c}" for r in runs for c in REQUIRED if not r["exact"].get(c)]
    kinds: dict[str, int] = {}
    for v in first["exact"]["dbt nodes"].values():
        kinds[v] = kinds.get(v, 0) + 1
    out = {"schema": "pdr-c1-expected/1", "class": "simulated", "status": "proposal: not approved, never applied by a program",
           "runs": [{"name": r["name"], "passed": r["passed"], "started_at": r["started_at"], "environment": r["environment"]}
                    for r in runs],
           "all_passed": all(r["passed"] for r in runs), "empty_categories": empty,
           "environment_problems": shared_environment(runs), "differences_between_runs": between,
           "values_by_category": {c: len(v) for c, v in first["exact"].items()}, "dbt_nodes_by_kind_and_result": dict(sorted(kinds.items())),
           "exact": first["exact"],
           "observed": {s: {k: [r["observed"].get(s, {}).get(k) for r in runs] for k in ("seconds", "peak_rss_mb")}
                        for s in first["observed"]}}
    out["identical"] = len(runs) > 1 and not between and not empty
    if approved is None:
        out["approved_baseline"] = "none"
    else:  # the image and commit change with every build: held to the approved file are the results, and what it is bound to
        d = {c: v for c, v in differences(approved["exact"], first["exact"]).items() if c != "conditions"}
        bound, now = approved.get("bound_conditions", {}), first["exact"]["conditions"]
        if other := {k: [v, now.get(k)] for k, v in bound.items() if now.get(k) != v}:
            d["bound conditions"] = other
        out["approved_baseline"] = "equal" if not d else "different"
        out["differences_from_approved"] = d
    if reference is not None:
        out["differences_from_reference"] = reference_differences(reference, first["exact"])
    out["passed"] = (out["all_passed"] and out["identical"] and not out["environment_problems"]
                     and out["approved_baseline"] != "different")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--approved", type=Path)
    ap.add_argument("--reference", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    approved = args.approved or (APPROVED if APPROVED.is_file() else None)
    if args.out.exists() or args.out.resolve() in {APPROVED, (args.approved or APPROVED).resolve()}:
        raise SystemExit(f"{args.out}: must be a new file, and never the approved baseline")
    doc = compare([read_run(d) for d in args.runs], json.loads(approved.read_text()) if approved else None,
                  json.loads(args.reference.read_text()) if args.reference else None)
    args.out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: doc.get(k) for k in ("passed", "all_passed", "identical", "approved_baseline", "values_by_category",
                                              "dbt_nodes_by_kind_and_result", "empty_categories", "environment_problems",
                                              "differences_between_runs", "differences_from_approved",
                                              "differences_from_reference")}, indent=1))
    return 0 if doc["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
