#!/usr/bin/env python3
"""Online check of a commit before it is pinned as a candidate's code (ADR 0014 D4, backlog 0.8-44).

Before O-2 the candidate's commit was chosen with an offline check, and the online condition 8
of candidate.py (the CI results of the commit or an ancestor within 200 commits) failed only after
the tag existed: the lifecycle simulations were 243 commits old. This runs the same condition, with
the same window, on the commit proposed as the pin, before the pin, the tag or any record:

- the version has the candidate form (tools/release/versions.json) and a requirements entry;
- the candidate is defined at that commit, proposed, with no commit (ADR 0011: a commit cannot
  name itself);
- every required test's job passed on that commit or an ancestor within the window, which is the
  very check candidate.py makes after the tag (gate.GitHub, depth 200; not relaxed here);
- the four lifecycle scenarios ran on that exact commit (a stricter reading: an older run would
  age out as main moves on).

    python tools/release/prepin.py --version v0.8.0-rc.2 --commit <sha> [--json FILE]

Read only (git and `gh api`). Exit 0 only when every check passes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.release import candidate, gate, versions

LIFECYCLE = ("success", "failure", "cancel", "timeout")
WINDOW = 200  # gate.GitHub's default and candidate.py's: the same window, never wider


def check(version: str, commit: str, repo: candidate.Repo, gh) -> list[dict]:
    out = []

    def add(name: str, ok: bool, detail: str) -> None:
        out.append({"check": name, "ok": bool(ok), "detail": detail})

    add("candidate form", versions.is_candidate(version), f"{version} (tools/release/versions.json)")
    reqs = candidate._json(repo.show(commit, "tools/release/requirements.json")) or {}
    gates = candidate._json(repo.show(commit, candidate.GATES)) or {}
    req = reqs.get(version)
    add("requirements at the commit", req is not None, "entry present" if req else f"no {version} entry")
    cand, problems = candidate.structure(gates, version)
    add("defined at the commit", cand is not None and not problems, "; ".join(problems) or "defined once")
    if cand is not None:
        add("proposed and unpinned", cand.get("status") == "proposed" and cand.get("commit") is None,
            f"status {cand.get('status')}, commit {cand.get('commit')}")
        add("spend cap cumulative", not candidate.spend_problems(cand, None, gates),
            "; ".join(candidate.spend_problems(cand, None, gates)) or f"cap USD {cand.get('max_authorized_aws_spend_usd')}")
    if gh is None:
        add("CI results", False, "not checked: the pre-pin check is online by definition")
        return out
    for t in (cand or {}).get("required_tests", []):
        refs = (req or {}).get("tests", {}).get(t)
        if not refs:
            add(f"test {t}", False, "not mapped to a CI job")
            continue
        results = [gate.job_ok(gh, r) for r in refs]
        add(f"test {t}", all(ok for ok, _ in results), "; ".join(d for _, d in results))
    for scenario in LIFECYCLE:
        runs = [r for r in gh.runs_for(commit) if r["path"].endswith("/lifecycle.yml") and r["status"] == "completed"
                and r.get("display_title", "").endswith(f"({scenario})")]
        # The simulate job ends with the scenario's own outcome (failure, cancelled), on purpose;
        # the verify job says whether every path still reached Export, Destroy, Audit and
        # Reconcile, the same job the required tests name (requirements.json, lifecycle[...]/verify).
        ok = any(scenario_verified(gh, r) for r in runs)
        add(f"lifecycle {scenario} on the exact commit", ok,
            f"{len(runs)} completed run(s) on {commit[:7]}" + ("" if ok else ": dispatch lifecycle.yml on this commit first"))
    return out


def scenario_verified(gh, run: dict) -> bool:
    jobs = [j for j in gh.jobs(run) if j["name"] == "verify"]
    return bool(jobs) and all(j.get("conclusion") == "success" for j in jobs)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    repo = candidate.Repo()
    commit = repo.rev(a.commit)
    if commit is None:
        print(f"refused: {a.commit} is not a commit")
        return 1
    results = check(a.version, commit, repo, gate.GitHub(commit, depth=WINDOW))
    for r in results:
        print(f"{'PASS' if r['ok'] else 'FAIL'}  {r['check']}: {r['detail']}")
    ok = all(r["ok"] for r in results)
    print(f"{a.version} at {commit[:7]}: " + ("may be pinned" if ok else "NOT ready to pin"))
    if a.json:
        a.json.write_text(json.dumps({"version": a.version, "commit": commit, "ok": ok, "results": results}, indent=2) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
