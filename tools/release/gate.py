#!/usr/bin/env python3
"""Release gate check (0.4-08, D-40): may VERSION be released from COMMIT?

Reads release-gates.json, tools/release/requirements.json and docs/05-approvals.md from the
working tree (the policy) and upstream.lock and evidence files at COMMIT (the facts); checks, each with its own
message:
  1. the release exists and is not blocked; human approval is recorded (an approval row naming
     the release in docs/05-approvals.md, or the release already marked released);
  2. the previous release is released (its tag exists);
  3. the upstream pinned in upstream.lock at COMMIT is the required version and commit;
  4. the AWS spend recorded for the release is at most its maximum, and 0 (with cloud deployment
     not permitted) for every release before v0.8.0;
  5. every required test maps to CI jobs whose latest run for the code at COMMIT succeeded;
  6. every required evidence item exists (file at COMMIT, artifact or job log of a CI run).
From v0.8.0, the first release with a cloud run, also (D-126), whatever requirements.json maps:
  7. the full security gate passed on exactly COMMIT (`operational()`): the job `security` of a pull request
     only compares a change with main, and counts for nothing here;
  8. the images are those of a candidate of this release that ran: digest record at COMMIT, valid, with
     its code and its publication in COMMIT's history;
  9. their provenance is verified again (attestation.py: signature, issuer, workflow, commit, run, digest),
     by a verifier that has already accepted a real publication.
`--publish` is the view of publish.yml, before a final image exists: everything but 8 and the signature.
Only a final version (vX.Y.Z) can be released: an experimental candidate (vX.Y.Z-rc.N, B3, D-89)
is refused here, whatever release-gates.json says; tools/release/candidate.py admits it, for its
campaigns only, and never as a release.

Exit 0 when every condition holds, 1 otherwise; --json writes the full result (evidence of
v0.4.0). GitHub is read through `gh api` (read-only); --offline skips conditions 5 and 6.

    python tools/release/gate.py v0.4.0 [--commit SHA] [--json out.json] [--offline]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLOUD_FROM = (0, 8, 0)  # first release that may spend (release plan): v0.8.0
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.release import attestation, versions

FINAL = versions.STABLE
DIGESTS = "images/digests.json"
OPERATIONAL = (("ci", "operational-security"), ("images", "build"))  # the full gate: pinned requirements; images and files


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.lstrip("v").split("."))


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def file_at(commit: str, path: str) -> str | None:
    r = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


class GitHub:
    """Read-only CI results for a commit and its ancestors (`gh api`)."""

    def __init__(self, commit: str, depth: int = 200):
        self.ancestry = git("rev-list", f"--max-count={depth}", commit).split()
        self._runs: dict[str, list[dict]] = {}

    def _api(self, path: str) -> dict:
        out = subprocess.run(["gh", "api", path], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def runs_for(self, sha: str) -> list[dict]:
        if sha not in self._runs:
            self._runs[sha] = self._api(f"repos/{{owner}}/{{repo}}/actions/runs?head_sha={sha}&per_page=100")["workflow_runs"]
        return self._runs[sha]

    def latest_run(self, workflow: str) -> dict | None:
        """The newest completed run of the workflow (by file name) on the commit or its nearest
        ancestor: path-filtered workflows run only when their inputs change. `name[x]` keeps only
        runs whose name ends with "(x)" (one dispatched scenario of the lifecycle workflow)."""
        m = re.fullmatch(r"([\w.-]+)(?:\[([\w-]+)\])?", workflow)
        name, only = m.group(1), m.group(2)
        for sha in self.ancestry:
            done = [r for r in self.runs_for(sha) if r["path"].endswith(f"/{name}.yml") and r["status"] == "completed"
                    and (only is None or r.get("display_title", "").endswith(f"({only})"))]
            if done:
                return max(done, key=lambda r: r["run_started_at"])
        return None

    def run_at(self, workflow: str, commit: str) -> dict | None:
        """The newest completed run of the workflow on exactly this commit, not made by a pull request."""
        done = [r for r in self.runs_for(commit) if r["path"].endswith(f"/{workflow}.yml") and r["status"] == "completed"
                and r["head_sha"] == commit and r["event"] in ("push", "workflow_dispatch")]
        return max(done, key=lambda r: r["run_started_at"]) if done else None

    def jobs(self, run: dict) -> list[dict]:
        return self._api(f"repos/{{owner}}/{{repo}}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]

    def artifacts(self, run: dict) -> list[dict]:
        return self._api(f"repos/{{owner}}/{{repo}}/actions/runs/{run['id']}/artifacts?per_page=100")["artifacts"]


def job_ok(gh, ref: str) -> tuple[bool, str]:
    workflow, job = ref.split("/", 1)
    run = gh.latest_run(workflow)
    if run is None:
        return False, f"no completed {workflow} run for this code"
    jobs = [j for j in gh.jobs(run) if j["name"] == job or j["name"].startswith(job + " (")]
    if not jobs:
        return False, f"{workflow} run {run['id']} has no job {job}"
    bad = [f"{j['name']}: {j['conclusion']}" for j in jobs if j["conclusion"] != "success"]
    return (not bad), (f"{workflow} run {run['id']} ({run['head_sha'][:7]}): " + ("; ".join(bad) if bad else
                                                                                  f"{len(jobs)} job(s) succeeded"))


def operational(gh, commit: str) -> tuple[bool, str]:
    """The full security gate on exactly this commit. Not configurable, and no other job can stand for it (D-126)."""
    said, ok = [], True
    for workflow, job in OPERATIONAL:
        run = gh.run_at(workflow, commit)
        jobs = [j for j in gh.jobs(run) if j["name"] == job or j["name"].startswith(job + " (")] if run else []
        good = bool(jobs) and all(j["conclusion"] == "success" for j in jobs)
        ok = ok and good
        said.append(f"{workflow}/{job}: " + (", ".join(sorted({str(j["conclusion"]) for j in jobs})) or
                                              f"no result on {commit[:7]} itself"))
    return ok, "; ".join(said)


def is_ancestor(older: str, newer: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=ROOT, capture_output=True).returncode == 0


def image_record(version: str, commit: str, gates: dict, ancestor=is_ancestor) -> tuple[dict | None, list[str]]:
    """The digest record a final release rests on: a candidate of it that ran (its own tag cannot be in its commit)."""
    from tools.lifecycle import image_digests
    try:
        doc = json.loads(file_at(commit, DIGESTS) or "")
        names = tuple(sorted({"pipeline", *doc["images"]}))
    except (ValueError, KeyError, TypeError):
        return None, [f"{DIGESTS} was not read at {commit[:7]}"]
    bad = image_digests.validate(doc, names)
    if bad:
        return None, bad
    mine = [c for c in gates.get("candidates", []) if c.get("version") == doc["release"]]
    if len(mine) != 1 or mine[0].get("release") != version or mine[0].get("status") != "consumed":
        bad.append(f"the images are of {doc['release']}, not of a candidate of {version} that ran")
    elif mine[0].get("commit") != doc["commit"]:
        bad.append("the record is not of the candidate's commit")
    if not (ancestor(doc["commit"], doc["executor"]["commit"]) and ancestor(doc["executor"]["commit"], commit)):
        bad.append("the images' code or publication is not in the release's history")
    return doc, bad


def evidence_ok(gh, commit: str, ref: str) -> tuple[bool, str]:
    kind, target = ref.split(":", 1)
    if kind == "file":
        return file_at(commit, target) is not None, f"{target} {'present' if file_at(commit, target) is not None else 'missing'} at {commit[:7]}"
    if kind == "output":
        # This check's own output, saved with --out and committed after it: it cannot exist at
        # the commit it judges, so it is satisfied by the run that writes it.
        return True, f"{target}: this check's output (--out)"
    if kind == "job":
        return job_ok(gh, target)
    if kind == "artifact":
        workflow, prefix = target.split("/", 1)
        run = gh.latest_run(workflow)
        if run is None:
            return False, f"no completed {workflow} run"
        names = [a["name"] for a in gh.artifacts(run) if a["name"].startswith(prefix) and not a.get("expired")]
        return bool(names), f"{workflow} run {run['id']}: {', '.join(names) or 'no artifact ' + prefix + '*'}"
    return False, f"unknown evidence kind {kind}"


def approval_row(approvals: str, version: str) -> str | None:
    """The decision ID of a row of the decisions table that approves this release:
    | D-nn | Release vX.Y.Z ... | Approved by <name>, YYYY-MM-DD |"""
    m = re.search(rf"^\| (D-\d+) \| Release {re.escape(version)}(?![\w.]).*\| Approved by [^|,]+, \d{{4}}-\d{{2}}-\d{{2}} \|\s*$",
                  approvals, re.MULTILINE)
    return m.group(1) if m else None


def check(version: str, commit: str, gh=None, gates=None, requirements=None, approvals=None, tags=None, publish: bool = False,
          verify_images=None, ancestor=is_ancestor) -> dict:
    # Policy (gates, requirement map, approvals) from the working tree, so a released version can
    # be checked again under today's rules; facts (upstream pin, evidence files) from COMMIT.
    gates = gates or json.loads((ROOT / "release-gates.json").read_text())
    requirements = requirements if requirements is not None else json.loads(
        (ROOT / "tools/release/requirements.json").read_text())
    approvals = approvals if approvals is not None else (ROOT / "docs/05-approvals.md").read_text()
    tags = tags if tags is not None else set(git("tag").split())
    results = []

    def add(name, ok, detail):
        results.append({"condition": name, "ok": bool(ok), "detail": detail})

    if not versions.is_stable(version):
        add("final release version", False, f"{version} is not vX.Y.Z: a candidate is never released "
            "(tools/release/candidate.py admits it for its campaigns only)")
        return {"version": version, "commit": commit, "ok": False, "results": results}
    releases = {r["version"]: r for r in gates.get("releases", [])}
    rel = releases.get(version)
    if rel is None:
        add("release defined", False, f"{version} is not in release-gates.json")
        return {"version": version, "commit": commit, "ok": False, "results": results}
    add("release not blocked", rel["status"] != "blocked", f"status {rel['status']}")
    # Always read the row: a status of "released" is set by the same edit and proves nothing.
    row = approval_row(approvals, version)
    if row:
        detail = f"approval row {row}"
    else:
        detail = f"no approval row for release {version} in docs/05-approvals.md"
        if rel["status"] == "released":
            detail += " (marked released; releases before the gate check, D-40, have none)"
    add("human approval recorded", (not rel.get("human_approval_required")) or bool(row), detail)
    prev = rel.get("required_previous_release")
    add("previous release released", prev is None or (releases.get(prev, {}).get("status") == "released" and prev in tags),
        f"{prev}: {releases.get(prev, {}).get('status')}, tag {'present' if prev in tags else 'missing'}" if prev else "none")
    lock = json.loads(file_at(commit, "upstream.lock") or "{}").get("pinned", {})
    need = rel.get("required_upstream", {})
    add("upstream pin", lock.get("tag") == need.get("version") and lock.get("commit") == need.get("commit"),
        f"upstream.lock {lock.get('tag')} {str(lock.get('commit'))[:7]}, required {need.get('version')} {str(need.get('commit'))[:7]}")
    spend = rel.get("recorded_aws_spend_usd")
    before_cloud = version_tuple(version) < CLOUD_FROM
    spend_ok = spend is not None and spend <= rel.get("max_authorized_aws_spend_usd", 0) and \
        (not before_cloud or (spend == 0 and not rel.get("cloud_deployment_permitted")))
    add("AWS spend", spend_ok, f"recorded {spend}, maximum {rel.get('max_authorized_aws_spend_usd')}"
        + (", must be 0 with cloud deployment not permitted before v0.8.0" if before_cloud else ""))
    if not before_cloud:
        if gh is None:
            add("operational security", False, "not asked (offline): nothing is approved without it")
        else:
            add("operational security", *operational(gh, commit))
        pending = attestation.not_validated()
        add("provenance verifier validated on a real publication", not pending, pending or "on record")
        if not publish:
            doc, bad = image_record(version, commit, gates, ancestor)
            add("image digests", not bad, "; ".join(bad) or f"images of {doc['release']}, in the release's history")
            wrong = ["not asked: the record is refused"] if bad else ["not asked (offline)"] if gh is None \
                else (verify_images or attestation.check_record)(doc)
            add("image provenance", not wrong, "; ".join(wrong) or "attestation verified: issuer, workflow, commit, run and digest")
    req = requirements.get(version)
    if req is None:
        add("requirements mapped", False, f"{version} has no entry in tools/release/requirements.json")
    else:
        for t in rel.get("required_tests", []):
            refs = req["tests"].get(t)
            if not refs:
                add(f"test {t}", False, "not mapped to a CI job")
            elif gh is None:
                add(f"test {t}", True, "not checked (offline)")
            else:
                outs = [job_ok(gh, r) for r in refs]
                add(f"test {t}", all(o for o, _ in outs), "; ".join(d for _, d in outs))
        for e in rel.get("required_evidence", []):
            refs = req["evidence"].get(e)
            if not refs:
                add(f"evidence {e}", False, "not mapped")
                continue
            outs = [evidence_ok(gh, commit, r) if (gh is not None or r.startswith(("file:", "output:"))) else (True, "not checked (offline)")
                    for r in refs]
            add(f"evidence {e}", all(o for o, _ in outs), "; ".join(d for _, d in outs))
    return {"version": version, "commit": commit, "ok": all(r["ok"] for r in results), "results": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("version")
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--offline", action="store_true", help="skip the CI conditions (tests, artifacts, job logs)")
    ap.add_argument("--publish", action="store_true", help="the view of publish.yml: the final image does not exist yet")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--out", type=Path, help="also write the printed result here (evidence 'output:')")
    args = ap.parse_args(argv)
    commit = git("rev-parse", f"{args.commit}^{{commit}}").strip()
    out = check(args.version, commit, None if args.offline else GitHub(commit), publish=args.publish)
    lines = [f"{'PASS' if r['ok'] else 'FAIL'}  {r['condition']}: {r['detail']}" for r in out["results"]]
    lines.append(f"{args.version} at {commit[:7]}: {'may be released' if out['ok'] else 'NOT releasable'}")
    print("\n".join(lines))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(f"# tools/release/gate.py {args.version} --commit {commit}\n" + "\n".join(lines) + "\n")
    if args.json:
        args.json.write_text(json.dumps(out, indent=2) + "\n")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
