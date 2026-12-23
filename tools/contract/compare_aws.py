#!/usr/bin/env python3
"""A C1 run on AWS against the approved baseline (0.8-104, D-116).

    python tools/contract/compare_aws.py --out FILE RECORDS [RECORDS ...] [--logs DIR]

RECORDS holds the stage records of one campaign run, as its artifacts were downloaded. The exact values
come from smoke/exact/, written during the run. --logs reads them from exported CloudWatch events instead
(rc.7 and earlier did not record them); the result then says "recovered from logs".

The rules are those of compare_runs.py, with the same approved file: any value that differs, is missing or
is added is a difference; time and memory are listed and never judged. Three outcomes:

  equal         the run passed, it is bound to the approved upstream version and inputs, every value is equal
  different     it passed and is complete, and at least one value or bound condition differs
  inconclusive  it did not pass, a record is missing or unreadable, or a collection error was recorded

With two or more RECORDS, the runs are also compared with each other: they must be different deployments of
the same candidate commit and images. Exit 0 only when every run is equal and all agree.

"equal" says that this run gave the approved functional values. It does not change NOT SHOWN EQUIVALENT, which is
the owner's decision. This program never writes the approved file. Standard library only, no cloud call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.contract import compare_runs as C
from tools.evidence import collector
from tools.inputs import campaign as inputs

EXECUTIONS = ("prepare", "lakehouse-full-refresh", "smart-key-writer")  # the C1 workload, in its order
PIN = re.compile(r"required (v[\d.]+) ([0-9a-f]{7,40})\b")
SCHEMA = "pdr-workload-record/1"


class Records:
    """The records of one run, and what is wrong with them. A file downloaded twice must be the same."""

    def __init__(self, root: Path):
        self.root, self.problems = root, []

    def load(self, rel: str) -> dict:
        found = {p.read_bytes() for p in self.root.rglob(Path(rel).name) if p.as_posix().endswith("/" + rel)}
        if len(found) != 1:
            self.problems.append(f"{rel}: {'missing' if not found else 'two different copies'}")
            return {}
        try:
            doc = json.loads(found.pop())
        except ValueError:
            doc = None
        if not isinstance(doc, dict):
            self.problems.append(f"{rel}: unreadable")
            return {}
        return doc


def exported_lines(logs: Path) -> list[str]:
    """Messages of exported FilterLogEvents answers, in time order."""
    events = [e for p in sorted(logs.glob("log-*.json")) for e in json.loads(p.read_text()).get("events", [])]
    return [e["message"] for e in sorted(events, key=lambda e: e["timestamp"])]


def locks(commit: str):
    yield inputs.lock()
    if re.fullmatch("[0-9a-f]{40}", commit):
        r = subprocess.run(["git", "show", f"{commit}:tools/inputs/campaign-inputs.lock.json"], cwd=ROOT, capture_output=True, check=False)
        if r.returncode == 0:
            yield json.loads(r.stdout)["files"]


def bound_conditions(rec: Records, approved: dict, smoke: dict, identity: dict) -> dict:
    """The approved file's conditions, as this run's records prove them. The run records one checksum over the
    manifest of its inputs. A lock, of this tree or of the candidate's commit, proves each input only if it gives
    that same checksum, so it does not matter where the lock was read."""
    now = {}
    pin = next((m for r in identity.get("results", []) if r.get("condition") == "upstream pin" and r.get("ok") is True
                and (m := PIN.search(str(r.get("detail"))))), None)
    if pin is None:
        rec.problems.append("preflight/identity.json: no upstream version")
    else:
        version, _, commit = approved["bound_conditions"]["upstream"].partition(" ")
        now["upstream"] = f"{version} {commit}" if version == pin[1] and commit.startswith(pin[2]) else f"{pin[1]} {pin[2]}"
    recorded = (smoke.get("inputs") or {}).get("manifest_sha256")
    if not recorded:
        rec.problems.append("smoke/smoke.json: no checksum of the inputs")
    else:
        files = next((f for f in locks(str(identity.get("commit")))
                      if hashlib.sha256(inputs.manifest(f)).hexdigest() == recorded), None)
        if files is None:
            rec.problems.append("smoke/smoke.json: no lock gives the recorded checksum of the inputs")
        else:
            now.update({f"input {k}": e["sha256"] for k, e in files.items()})
    return now


def read_campaign(root: Path, approved: dict, logs: Path | None = None) -> dict:
    rec = Records(root)
    smoke, identity, deploy = (rec.load(x) for x in ("smoke/smoke.json", "preflight/identity.json", "deploy/deploy.json"))
    for x in smoke.get("evidence_errors", []):
        rec.problems.append(f"collection error: {x}")
    steps, started, records = [], [], []
    for name in EXECUTIONS:
        run, own = rec.load(f"smoke/orchestration/{name}.json"), rec.load(f"smoke/steps/{name}.json").get("steps", [])
        if run.get("status") != "SUCCEEDED":
            rec.problems.append(f"{name}: status {run.get('status')}")
        # a retry, or a task without its final line, would otherwise go unseen
        if len(run.get("tasks", [])) != len(own) or run.get("retries") or any(t.get("exit_codes") != [0] for t in run.get("tasks", [])):
            rec.problems.append(f"{name}: tasks, their final lines and exit codes do not match one to one")
        steps += own
        started.append(str(run.get("started_at")))
        if logs is None:
            r = rec.load(f"smoke/exact/{name}.json")
            if r and (r.get("schema") != SCHEMA or not r.get("lines_read")):
                rec.problems.append(f"smoke/exact/{name}.json: not a workload record")
            records.append(r)
    if logs is not None:
        records = [collector.workload_record(exported_lines(logs))]
    if started != sorted(started):
        rec.problems.append("the executions are not in the workload's order")
    parsed: dict = {"facts": {}, "loaded": [], "dbt_warnings": [], "dbt_coverage": []}
    totals, nodes = {}, {}
    for r in records:
        w = r.get("workload") or {}
        parsed["facts"].update(w.get("facts", {}))
        for k in ("loaded", "dbt_warnings", "dbt_coverage"):
            parsed[k] += w.get(k, [])
        totals = r.get("dbt_totals") or totals
        nodes.update(r.get("dbt_nodes") or {})
    exact = C.workload_values(parsed, totals)
    exact["tasks"] = {f"{n:02d} {s['step']}": s["exit_code"] for n, s in enumerate(steps, 1)}
    exact["dbt nodes"] = nodes
    exact["conditions"] = bound_conditions(rec, approved, smoke, identity)
    if smoke.get("outcome") != "success":
        rec.problems.append(f"the run did not pass: {smoke.get('outcome')}")
    rec.problems += [f"no value: {c}" for c in C.REQUIRED if not exact.get(c)]
    return {"name": identity.get("candidate"), "commit": identity.get("commit"), "deployment_id": deploy.get("deployment_id"),
            "started_at": smoke.get("started_at"), "values_from": "recovered from logs" if logs else "recorded during the run",
            "problems": rec.problems, "exact": exact,
            "observed": {s["step"]: {k: s.get(k) for k in ("seconds", "peak_rss_mb")} for s in steps}}


def against(approved: dict, run: dict) -> dict:
    out = {c: v for c, v in C.differences(approved["exact"], run["exact"]).items() if c != "conditions"}
    now = run["exact"]["conditions"]
    if other := {k: [v, now.get(k)] for k, v in approved["bound_conditions"].items() if now.get(k) != v}:
        out["bound conditions"] = other
    return out


def compare(runs: list[dict], approved: dict) -> dict:
    if approved.get("status") != "approved" or not approved.get("bound_conditions"):
        raise SystemExit("the baseline is not an approved one")
    results = []
    for r in runs:
        d = against(approved, r)
        results.append({k: r[k] for k in ("name", "commit", "deployment_id", "started_at", "values_from", "problems", "observed")} | {
            "outcome": "inconclusive" if r["problems"] else "different" if d else "equal", "differences_from_approved": d,
            "values_by_category": {c: len(v) for c, v in r["exact"].items()}})
    between = {f"{runs[0]['deployment_id']} and {r['deployment_id']}": d for r in runs[1:]
               if (d := C.differences(runs[0]["exact"], r["exact"]))}
    pair = []
    if len({r["deployment_id"] for r in runs}) != len(runs):
        pair.append("two of the runs are the same deployment")
    if len({(r["name"], r["commit"]) for r in runs}) != 1:
        pair.append("the runs are not of one candidate")
    return {"schema": "pdr-c1-aws-comparison/1", "approved_baseline": approved.get("decision"), "runs": results,
            "differences_between_runs": between, "pair_problems": pair,
            "passed": all(r["outcome"] == "equal" for r in results) and not between and not pair,
            "not_shown": approved.get("not_shown")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("records", nargs="+", type=Path)
    ap.add_argument("--logs", type=Path, help="exported CloudWatch events (log-*.json) of one run, when it recorded no exact values")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.logs and len(a.records) > 1:
        ap.error("--logs belongs to one run")
    if a.out.exists() or a.out.resolve() == C.APPROVED.resolve():
        raise SystemExit(f"{a.out}: must be a new file, and never the approved baseline")
    approved = json.loads(C.APPROVED.read_text())
    doc = compare([read_campaign(d, approved, a.logs) for d in a.records], approved)
    a.out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"passed": doc["passed"], "pair_problems": doc["pair_problems"], "differences_between_runs": doc["differences_between_runs"],
                      "runs": [{k: r[k] for k in ("name", "outcome", "values_from", "problems", "differences_from_approved", "values_by_category")}
                               for r in doc["runs"]]}, indent=1))
    return 0 if doc["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
