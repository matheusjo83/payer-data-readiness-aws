"""GitHub Actions snapshot -> cicd.json: CI wall time, runner time, queue, approval waits, recovery
runs and pull requests. The snapshot (runs.csv, prs.json, jobs/, approvals/) is taken once with read-only
`gh api` calls (README.md); this module is offline.

Three times are kept apart: execution (a job running), queue (created to started, for jobs behind no
environment), and approval wait (created to started of the job an environment approval holds; it includes
that job's own queue, a few seconds). None of them is engineering time, which was not recorded.
"""

from __future__ import annotations

import csv
import datetime as dt
import itertools
import json
import statistics
from pathlib import Path

REDESIGN = ("ci-075", "ci-075-phase1")  # its own runs belong to neither side of the comparison
GATED = {"campaign": "deploy", "publish": "publish"}  # workflow -> job held by an environment approval
CI_CHANGE_PR = 86  # 0.8-75, the CI redesign: docs/evidence/v0.8.0/ci-075-acceptance.md


def _t(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def _s(a: str, b: str) -> float:
    return (_t(b) - _t(a)).total_seconds()


def load(d: Path) -> tuple[list[dict], list[dict]]:
    keys = ("id", "name", "event", "branch", "conclusion", "created_at", "run_started_at", "updated_at", "attempt")
    with (d / "runs.csv").open() as fh:
        runs = [dict(zip(keys, r, strict=True)) for r in csv.reader(fh)]
    runs.sort(key=lambda r: r["created_at"])
    return runs, json.loads((d / "prs.json").read_text())


def summarize(d: Path) -> dict:
    runs, prs = load(d)
    ci, gated, cleanup = [], [], []
    for r in runs:
        jobs = [j for j in json.loads((d / f"jobs/{r['id']}.json").read_text())
                if j["conclusion"] not in (None, "skipped") and j["run_attempt"] == int(r["attempt"])]
        kind = r["name"].split(" ")[0]
        if r["name"] == "ci" and r["conclusion"] == "success" and jobs:
            names = {j["name"] for j in jobs}
            start = min(j["created_at"] for j in jobs)
            ci.append({"at": r["created_at"], "lane": "full" if "terraform" in names else "light", "redesign_branch": r["branch"] in REDESIGN, "jobs": len(jobs),
                       "wall_s": _s(start, max(j["completed_at"] for j in jobs)),
                       "runner_s": sum(_s(j["started_at"], j["completed_at"]) for j in jobs),
                       "queue_s": statistics.median(_s(j["created_at"], j["started_at"]) for j in jobs)})
        elif kind in GATED:
            approvals = json.loads((d / f"approvals/{r['id']}.json").read_text())
            held = [j for j in jobs if j["name"] == GATED[kind]]
            gated.append({"workflow": kind, "version": r["name"].split("v0", 1)[1].join(("v0", "")).rstrip(")"),
                          "run_id": r["id"], "at": r["created_at"], "conclusion": r["conclusion"],
                          "approvals": sum(a["state"] == "approved" for a in approvals),
                          "wall_s": _s(min(j["created_at"] for j in jobs), max(j["completed_at"] for j in jobs)),
                          "execution_s": sum(_s(j["started_at"], j["completed_at"]) for j in jobs),
                          "approval_wait_s": sum(_s(j["created_at"], j["started_at"]) for j in held),
                          "queue_s": sum(_s(j["created_at"], j["started_at"]) for j in jobs if j not in held),
                          "first_job_at": min(j["created_at"] for j in jobs), "ended_at": max(j["completed_at"] for j in jobs)})
        elif kind == "cleanup":
            name = r["name"].split(" ")
            cleanup.append({"deployment_id": name[1], "mode": name[2].strip("()"), "conclusion": r["conclusion"], "at": r["created_at"]})
    camp = [g for g in gated if g["workflow"] == "campaign"]
    merged = sorted(p["mergedAt"] for p in prs if p["mergedAt"])
    gaps = [{"from": a["version"], "to": b["version"], "hours": round(_s(a["ended_at"], b["first_job_at"]) / 3600, 2),
             "pull_requests_merged": sum(a["ended_at"] < m < b["first_job_at"] for m in merged)}
            for a, b in itertools.pairwise(camp)]
    concl: dict[str, int] = {}
    for r in runs:
        if r["name"] == "ci":
            concl[r["conclusion"]] = concl.get(r["conclusion"], 0) + 1
    open_h = sorted(_s(p["createdAt"], p["mergedAt"]) / 3600 for p in prs if p["mergedAt"])
    return {"snapshot": {"runs": len(runs), "first_run": runs[0]["created_at"], "last_run": runs[-1]["created_at"]},
            "ci_change_at": next(p["mergedAt"] for p in prs if p["number"] == CI_CHANGE_PR), "ci": ci, "ci_conclusions": concl, "gated": gated, "cleanup": cleanup, "gaps": gaps,
            "pull_requests": {"total": len(prs), "merged": len(open_h),
                              "closed_unmerged": sum(p["state"] == "CLOSED" for p in prs),
                              "open_to_merge_h_median": round(statistics.median(open_h), 2),
                              "open_to_merge_h_p90": round(open_h[int(0.9 * (len(open_h) - 1))], 2)}}
