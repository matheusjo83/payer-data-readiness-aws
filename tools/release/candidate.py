#!/usr/bin/env python3
"""Experimental candidate check (B3, D-89): may campaign C run under candidate vX.Y.Z-rc.N?

A candidate is the identity under which a campaign of a release that is not yet released runs
(C1 of v0.8.0 produces the evidence that v0.8.0's own gate needs, so it cannot be admitted under
v0.8.0). A candidate is never a release: tools/release/gate.py refuses every version that is not
vX.Y.Z, and a candidate adds nothing to its release's requirements. It is not a general bypass:
it is admitted only for the campaigns it lists, only with an approval row naming it, only at the
commit it pins, under a spend cap no larger than those campaigns' allocations, and only while its
status is `authorized`. Candidates are listed in release-gates.json under `candidates`, apart from
`releases`. A number is never reused: a candidate that ran (status `consumed`) or was withdrawn
(`retired`) is refused, and a new number is needed.

Conditions, each with its own message:
  1. the version has the form vX.Y.Z-rc.N and is defined once in `candidates`, of kind `experimental`;
  2. its release exists in `releases` and is not released; the previous release is released (tag);
  3. status `authorized`, and an approval row "| D-nn | Candidate <version> ... | Approved by <name>, <date> |";
  4. the campaign is one the candidate lists;
  5. the pinned commit is a full hash, equal to COMMIT; the candidate's tag, if it exists, points at it;
  6. the upstream pinned in upstream.lock at COMMIT is the release's required upstream;
  7. cloud deployment permitted; spend cap a positive number, at most the sum of the listed
     campaigns' allocations (cost/cost-model.json), and the recorded spend at most the cap;
  8. every required test maps to CI jobs whose latest run for the code at COMMIT succeeded
     (the security and operational gates of the repository; --offline skips this condition);
  9. with --images: the digest record (images/digests.json) is for this candidate and this commit.

Exit 0 when every condition holds, 1 otherwise. Standard library only (gh for condition 8).

    python tools/release/candidate.py v0.8.0-rc.1 --campaign C1-smoke [--commit REF] [--images FILE] [--offline]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.release import gate

CANDIDATE = re.compile(r"^(v[0-9]+\.[0-9]+\.[0-9]+)-rc\.([1-9][0-9]*)$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
ADMISSIBLE = "authorized"
STATUSES = ("proposed", "authorized", "consumed", "retired")


def approval_row(approvals: str, version: str) -> str | None:
    m = re.search(rf"^\| (D-\d+) \| Candidate {re.escape(version)}(?![\w.-]).*\| Approved by [^|,]+, \d{{4}}-\d{{2}}-\d{{2}} \|\s*$",
                  approvals, re.MULTILINE)
    return m.group(1) if m else None


def tag_commit(tag: str) -> str | None:
    r = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}"], cwd=ROOT,
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def structure(gates: dict, version: str) -> tuple[dict | None, list[str]]:
    """The candidate entry and the problems of its definition alone (no commit, no CI)."""
    m = CANDIDATE.match(version or "")
    if not m:
        return None, [f"{version!r} is not a candidate version (vX.Y.Z-rc.N)"]
    found = [c for c in gates.get("candidates", []) if c.get("version") == version]
    if len(found) != 1:
        return None, [f"{version} is defined {len(found)} times in release-gates.json candidates (exactly once)"]
    cand, problems = found[0], []
    if cand.get("kind") != "experimental":
        problems.append("kind must be experimental (a candidate is never a release)")
    if cand.get("release") != m.group(1):
        problems.append(f"release must be {m.group(1)}")
    if cand.get("status") not in STATUSES:
        problems.append(f"status {cand.get('status')!r} is not one of {', '.join(STATUSES)}")
    if not cand.get("campaigns"):
        problems.append("no campaign listed")
    return cand, problems


def admission(gates: dict, version: str, campaign: str, model: dict | None = None) -> tuple[bool, str]:
    """The campaign preflight's view (tools/lifecycle/preflight.py): definition, status, campaign,
    cloud permission and spend cap. The commit, approval row and CI results are checked by the
    full check (main), which the campaign workflow runs before the preflight."""
    cand, problems = structure(gates, version)
    if cand is None:
        return False, problems[0]
    if cand.get("status") != ADMISSIBLE:
        problems.append(f"status {cand.get('status')}: only an {ADMISSIBLE} candidate is admitted")
    if campaign not in cand.get("campaigns", []):
        problems.append(f"{campaign} is not a campaign of {version} ({', '.join(cand.get('campaigns', []))})")
    if not cand.get("cloud_deployment_permitted"):
        problems.append("cloud deployment not permitted")
    problems += spend_problems(cand, model)
    if problems:
        return False, f"candidate {version} refused: " + "; ".join(problems)
    return True, f"candidate {version} admitted for {campaign} (experimental; never a release)"


def spend_problems(cand: dict, model: dict | None = None) -> list[str]:
    model = model or json.loads((ROOT / "cost/cost-model.json").read_text())
    alloc = model["budget"]["allocations_usd"]
    by_id = {c["id"]: c for c in model["campaigns"]}
    unknown = [c for c in cand.get("campaigns", []) if c not in by_id]
    if unknown:
        return [f"campaign(s) not in the cost model: {', '.join(unknown)}"]
    ceiling = sum(alloc[by_id[c]["allocation"]] for c in cand.get("campaigns", []))
    cap, spent = cand.get("max_authorized_aws_spend_usd"), cand.get("recorded_aws_spend_usd", 0)
    out = []
    if not isinstance(cap, (int, float)) or isinstance(cap, bool) or not 0 < cap <= ceiling:
        out.append(f"spend cap {cap!r} must be a positive number at most USD {ceiling} (the campaigns' allocations)")
    elif not isinstance(spent, (int, float)) or spent > cap:
        out.append(f"recorded spend {spent!r} over the cap USD {cap}")
    return out


def check(version: str, commit: str, campaign: str, gh=None, gates=None, requirements=None, approvals=None,
          tags=None, images: dict | None = None, model=None, tag_of=tag_commit) -> dict:
    gates = gates or json.loads((ROOT / "release-gates.json").read_text())
    requirements = requirements if requirements is not None else json.loads(
        (ROOT / "tools/release/requirements.json").read_text())
    approvals = approvals if approvals is not None else (ROOT / "docs/05-approvals.md").read_text()
    tags = tags if tags is not None else set(gate.git("tag").split())
    results = []

    def add(name, ok, detail):
        results.append({"condition": name, "ok": bool(ok), "detail": detail})

    cand, problems = structure(gates, version)
    add("candidate defined", cand is not None and not problems, "; ".join(problems) or f"{version}, experimental")
    if cand is None:
        return {"candidate": version, "commit": commit, "ok": False, "results": results}
    releases = {r["version"]: r for r in gates.get("releases", [])}
    rel = releases.get(cand.get("release"), {})
    add("release not yet released", rel and rel.get("status") != "released",
        f"{cand.get('release')}: {rel.get('status', 'not defined')}")
    prev = rel.get("required_previous_release")
    add("previous release released", prev is None or (releases.get(prev, {}).get("status") == "released" and prev in tags),
        f"{prev}: {releases.get(prev, {}).get('status')}, tag {'present' if prev in tags else 'missing'}" if prev else "none")
    row = approval_row(approvals, version)
    add("authorized", cand.get("status") == ADMISSIBLE and bool(row),
        f"status {cand.get('status')}; " + (f"approval row {row}" if row else f"no approval row for candidate {version}"))
    add("campaign listed", campaign in cand.get("campaigns", []), f"{campaign}; listed: {', '.join(cand.get('campaigns', []))}")
    pinned, at_tag = str(cand.get("commit") or ""), tag_of(version)
    add("commit pinned", bool(COMMIT.match(pinned)) and pinned == commit and at_tag in (None, pinned),
        f"pinned {pinned[:7] or 'none'}, checked {commit[:7]}, tag {at_tag[:7] if at_tag else 'not created'}")
    lock = json.loads(gate.file_at(commit, "upstream.lock") or "{}").get("pinned", {})
    need = rel.get("required_upstream", {})
    add("upstream pin", lock.get("tag") == need.get("version") and lock.get("commit") == need.get("commit"),
        f"upstream.lock {lock.get('tag')} {str(lock.get('commit'))[:7]}, required {need.get('version')} {str(need.get('commit'))[:7]}")
    spend = spend_problems(cand, model)
    add("cloud permission and spend cap", bool(cand.get("cloud_deployment_permitted")) and not spend,
        "; ".join(spend) or f"cap USD {cand.get('max_authorized_aws_spend_usd')}, recorded {cand.get('recorded_aws_spend_usd', 0)}")
    req = requirements.get(version)
    if req is None:
        add("requirements mapped", False, f"{version} has no entry in tools/release/requirements.json")
    else:
        for t in cand.get("required_tests", []):
            refs = req.get("tests", {}).get(t)
            if not refs:
                add(f"test {t}", False, "not mapped to a CI job")
            elif gh is None:
                add(f"test {t}", True, "not checked (offline)")
            else:
                outs = [gate.job_ok(gh, r) for r in refs]
                add(f"test {t}", all(o for o, _ in outs), "; ".join(d for _, d in outs))
        if not cand.get("required_tests"):
            add("required tests", False, "a candidate keeps the security and operational gates: none listed")
    if images is not None:
        from tools.lifecycle import image_digests as D
        bad = D.validate(images, ("pipeline",))
        if images.get("release") != version:
            bad.append(f"record is for {images.get('release')}, not {version}")
        if images.get("commit") != pinned:
            bad.append("record commit is not the candidate's commit")
        add("image digests", not bad, "; ".join(bad) or "pipeline digest recorded for this candidate and commit")
    return {"candidate": version, "commit": commit, "campaign": campaign,
            "ok": all(r["ok"] for r in results), "results": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("version")
    ap.add_argument("--campaign", required=True)
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--images", type=Path, help="the digest record to check against the candidate")
    ap.add_argument("--offline", action="store_true", help="skip the CI results (condition 8)")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    commit = gate.git("rev-parse", f"{args.commit}^{{commit}}").strip()
    images = json.loads(args.images.read_text()) if args.images else None
    out = check(args.version, commit, args.campaign, None if args.offline else gate.GitHub(commit), images=images)
    lines = [f"{'PASS' if r['ok'] else 'FAIL'}  {r['condition']}: {r['detail']}" for r in out["results"]]
    lines.append(f"{args.version} at {commit[:7]} for {args.campaign}: "
                 + ("admitted (experimental candidate; never a release)" if out["ok"] else "NOT admitted"))
    print("\n".join(lines))
    if args.json:
        args.json.write_text(json.dumps(out, indent=2) + "\n")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
