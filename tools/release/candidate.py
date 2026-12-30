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

Candidate identity (ADR 0011, option (a)). A commit cannot contain its own hash, so the
authorization (status, pinned commit, approval row) always lands in a later commit than the code it
pins. With --head the check separates them:
  - the code is the pinned commit, reached through the candidate's tag (--from-tag: the tag must
    exist and point at it; with the `v*` tag ruleset it cannot move);
  - the authorization is read from HEAD (release-gates.json, docs/05-approvals.md at HEAD);
 10. the pinned commit is an ancestor of HEAD;
 11. between the pinned commit and HEAD only records changed, each checked for meaning
     (RECORDS below): the candidate's own entry in release-gates.json (commit null -> the pinned
     commit, never repointed; status forward only; recorded spend only up), append-only approvals,
     the digest record for this candidate and commit, the narrative records, and the activation of
     publish.yml and campaign.yml as byte-for-byte copies of their templates at the pinned commit,
     with their manifests. Any other change (source, dependencies, Dockerfiles, Terraform, scripts,
     operational settings, workflows, tests) refuses the candidate.
The result names five identities apart: code, authorization, workflow (the executing run), image
(with --images) and, for a campaign, the execution (filled in by the campaign's records).

Exit 0 when every condition holds, 1 otherwise. Standard library only (gh for condition 8).

    python tools/release/candidate.py v0.8.0-rc.1 --campaign C1-smoke [--commit REF] [--images FILE] [--offline]
    python tools/release/candidate.py v0.8.0-rc.1 --campaign C1-smoke --from-tag --head "$GITHUB_SHA" --images images/digests.json
    python tools/release/candidate.py v0.8.0-rc.1 --publish --from-tag --head "$GITHUB_SHA"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.release import attestation, gate, versions
from tools.security import exceptions

# ADR 0014 D1: the form comes from the one contract; the groups (base, N) only split it.
CANDIDATE = re.compile(r"^(v[0-9]+\.[0-9]+\.[0-9]+)-rc\.([1-9][0-9]*)$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
CAMPAIGN_INPUTS = "tools/inputs/campaign-inputs.lock.json"
ADMISSIBLE = "authorized"
STATUSES = ("proposed", "authorized", "consumed", "retired")


# ADR 0011: what may change between the candidate's commit and the executing commit.
GATES, APPROVALS, DIGESTS = "release-gates.json", "docs/05-approvals.md", "images/digests.json"
NARRATIVE = ("docs/collaboration/HANDOFF.md", "docs/collaboration/WORK_LOG.md", "docs/status.md",
             "docs/04-release-plan.md")
NARRATIVE_DIR = "docs/evidence/v0.8.0/"  # Markdown only; no tool reads these files as input
# The durable copies of a campaign's evidence packages (sanitized, hashed), committed after the run:
# only added, never changed, so the second execution of a campaign keeps the same candidate.
CAMPAIGN_EVIDENCE = "docs/evidence/v0.8.0/campaigns/"
ACTIVATED = {  # workflow -> (its template at the pinned commit, its manifest)
    ".github/workflows/publish.yml": ("infra/github/templates/publish.yml", "infra/github/templates/approved-publish.json"),
    ".github/workflows/campaign.yml": ("infra/github/templates/campaign.yml", "infra/github/templates/approved-campaign.json"),
}
MUTABLE = ("status", "commit", "recorded_aws_spend_usd", "decision")  # of the candidate's own entry
FORWARD = {"proposed": {"proposed", "authorized", "retired"}, "authorized": {"authorized", "consumed", "retired"},
           "consumed": {"consumed"}, "retired": {"retired"}}


class Repo:
    """Read-only git queries in one repository (tests point it at a temporary one)."""

    def __init__(self, root: Path = ROOT):
        self.root = root

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True)

    def show(self, commit: str, path: str) -> bytes | None:
        r = self._run("show", f"{commit}:{path}")
        return r.stdout if r.returncode == 0 else None

    def rev(self, ref: str) -> str | None:
        r = self._run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        return r.stdout.decode().strip() if r.returncode == 0 else None

    def tag(self, tag: str) -> str | None:
        return self.rev(f"refs/tags/{tag}")

    def is_ancestor(self, older: str, newer: str) -> bool:
        return self._run("merge-base", "--is-ancestor", older, newer).returncode == 0

    def touched(self, older: str, newer: str, prefix: str) -> list[tuple[str, str]]:
        """Every change of every commit between the two under a prefix (not only the net change)."""
        out = self._run("log", "--format=", "--name-status", "--no-renames", f"{older}..{newer}", "--", prefix).stdout.decode()
        return [tuple(line.split("\t", 1)) for line in out.splitlines() if line]

    def changed(self, older: str, newer: str) -> list[tuple[str, str]]:
        out = self._run("diff", "--name-status", "--no-renames", older, newer).stdout.decode()
        return [tuple(line.split("\t", 1)) for line in out.splitlines() if line]


def _json(data: bytes | None):
    try:
        return json.loads(data) if data is not None else None
    except ValueError:
        return None


def gates_delta(old: dict | None, new: dict | None, version: str, pinned: str) -> list[str]:
    """release-gates.json: only the candidate's own entry may change, and only forward."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return [f"{GATES}: unreadable at one of the two commits"]

    def split(doc):
        mine = [c for c in doc.get("candidates", []) if c.get("version") == version]
        rest = {**doc, "candidates": [c for c in doc.get("candidates", []) if c.get("version") != version]}
        return (mine[0] if len(mine) == 1 else None), rest
    co, rest_old = split(old)
    cn, rest_new = split(new)
    if co is None or cn is None:
        return [f"{GATES}: {version} must be defined once at both commits"]
    out = []
    if rest_old != rest_new:
        out.append(f"{GATES}: changes outside the entry of {version}")
    fixed = sorted(k for k in set(co) | set(cn) if k not in MUTABLE and co.get(k) != cn.get(k))
    if fixed:
        out.append(f"{GATES}: {version} fields that are fixed once pinned changed: {', '.join(fixed)}")
    if co.get("commit") is not None:
        out.append(f"{GATES}: at its own commit the candidate's commit must be null (a commit cannot name itself)")
    if cn.get("commit") != pinned:
        out.append(f"{GATES}: the authorization names {str(cn.get('commit'))[:7]}, not the pinned commit {pinned[:7]}")
    if cn.get("status") not in FORWARD.get(co.get("status"), set()):
        out.append(f"{GATES}: status {co.get('status')} -> {cn.get('status')} is not a forward transition")
    so, sn = co.get("recorded_aws_spend_usd", 0), cn.get("recorded_aws_spend_usd", 0)
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (so, sn)) or sn < so:
        out.append(f"{GATES}: recorded spend may only increase ({so!r} -> {sn!r})")
    return out


def append_only(old: bytes | None, new: bytes | None, path: str) -> list[str]:
    if old is None or new is None:
        return [f"{path}: must exist at both commits (append-only)"]
    a, b = old.decode().splitlines(), new.decode().splitlines()
    return [] if b[:len(a)] == a else [f"{path}: only lines appended at the end may change (append-only)"]


def delta_problems(repo: Repo, version: str, pinned: str, head: str) -> list[str]:
    """Condition 11: every path changed between the pinned commit and HEAD is a record, and each
    record's change keeps its meaning."""
    problems = [f"{path}: {status} in a commit after the pin (a campaign's evidence is only added, never changed)"
                for status, path in repo.touched(pinned, head, CAMPAIGN_EVIDENCE) if status != "A"]
    for status, path in repo.changed(pinned, head):
        if path.startswith(CAMPAIGN_EVIDENCE) and ".." not in path:
            if status != "A":
                problems.append(f"{path}: {status} (a campaign's evidence is only added, never changed)")
        elif status not in ("A", "M"):
            problems.append(f"{path}: {status} (records are only added or changed)")
        elif path == GATES:
            problems += gates_delta(_json(repo.show(pinned, path)), _json(repo.show(head, path)), version, pinned)
        elif path == APPROVALS:
            problems += append_only(repo.show(pinned, path), repo.show(head, path), path)
        elif path == DIGESTS:
            doc = _json(repo.show(head, path)) or {}
            if doc.get("release") != version or doc.get("commit") != pinned:
                problems.append(f"{path}: must be the record of {version} at the pinned commit")
        elif path in NARRATIVE or (path.startswith(NARRATIVE_DIR) and path.endswith(".md") and "/" not in path[len(NARRATIVE_DIR):]):
            continue
        elif path in ACTIVATED:
            template = repo.show(pinned, ACTIVATED[path][0])
            if template is None or repo.show(head, path) != template:
                problems.append(f"{path}: not a byte-for-byte copy of {ACTIVATED[path][0]} at the pinned commit")
        elif path in {m for _t, m in ACTIVATED.values()}:
            wf, (tpl, _m) = next((w, v) for w, v in ACTIVATED.items() if v[1] == path)
            doc, template = _json(repo.show(head, path)) or {}, repo.show(pinned, tpl)
            if template is None or doc.get("file") != tpl or doc.get("activate_as") != wf \
                    or doc.get("sha256") != hashlib.sha256(template).hexdigest():
                problems.append(f"{path}: must name {tpl} -> {wf} with the template's SHA-256 at the pinned commit")
        else:
            problems.append(f"{path}: not a record; the candidate's code, tests, workflows and settings are fixed at the pinned commit")
    return problems


def identities(repo: Repo, version: str, pinned: str, head: str, row: str | None, images: dict | None) -> dict:
    gates = repo.show(head, GATES)
    env = os.environ
    return {
        "code": {"commit": pinned, "tag": version, "tag_commit": repo.tag(version)},
        "authorization": {"commit": head, "release_gates_sha256": hashlib.sha256(gates).hexdigest() if gates else None,
                          "approval_row": row},
        "workflow": {k: env.get(v) for k, v in (("ref", "GITHUB_WORKFLOW_REF"), ("sha", "GITHUB_WORKFLOW_SHA"),
                                                 ("run_id", "GITHUB_RUN_ID"), ("run_attempt", "GITHUB_RUN_ATTEMPT"))},
        "image": None if images is None else {n: {"repository": i.get("repository"), "digest": i.get("digest")}
                                              for n, i in (images.get("images") or {}).items()},
        "execution": None,  # a campaign's: its deployment ID and run, recorded by tools/lifecycle/campaign.py
    }


def approval_row(approvals: str, version: str) -> str | None:
    m = re.search(rf"^\| (D-\d+) \| Candidate {re.escape(version)}(?![\w.-]).*\| Approved by [^|,]+, \d{{4}}-\d{{2}}-\d{{2}} \|\s*$",
                  approvals, re.MULTILINE)
    return m.group(1) if m else None


def tag_commit(tag: str) -> str | None:
    r = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}"], cwd=ROOT,
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def disabled_inputs(lock: str | None) -> list[str]:
    """Campaign inputs that may not be used in operation (D-125). An input list that cannot be read is refused."""
    try:
        files = json.loads(lock or "")["files"]
        used = {f["sha256"]: path for path, f in files.items()}
    except (ValueError, KeyError, TypeError):
        return [f"{CAMPAIGN_INPUTS} was not read at the candidate's commit"]
    return [f"{used[d['sha256']]} is disabled ({d['decision']})" for d in exceptions.operational().get("disabled", [])
            if d.get("sha256") in used]


def structure(gates: dict, version: str) -> tuple[dict | None, list[str]]:
    """The candidate entry and the problems of its definition alone (no commit, no CI)."""
    m = CANDIDATE.match(version) if versions.is_candidate(version) else None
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
    problems += spend_problems(cand, model, gates)
    if problems:
        return False, f"candidate {version} refused: " + "; ".join(problems)
    return True, f"candidate {version} admitted for {campaign} (experimental; never a release)"


def spend_problems(cand: dict, model: dict | None = None, gates: dict | None = None) -> list[str]:
    """The candidate's cap within its campaigns' allocations. ADR 0014: the allocation is cumulative
    across candidates of the same campaign (no reset when the candidate changes): the cap plus the
    spend recorded by every other candidate sharing a campaign stays within the allocation."""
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
    elif gates is not None:
        others = [c for c in gates.get("candidates", []) if c.get("version") != cand.get("version")
                  and set(c.get("campaigns", [])) & set(cand.get("campaigns", []))]
        prior = sum(c.get("recorded_aws_spend_usd", 0) or 0 for c in others)
        if round(cap + prior, 2) > ceiling:
            out.append(f"spend cap USD {cap} plus USD {prior:.2f} recorded by earlier candidates of the same campaign "
                       f"exceeds the allocation USD {ceiling} (cumulative, ADR 0014)")
    return out


def check(version: str, commit: str, campaign: str | None, gh=None, gates=None, requirements=None, approvals=None,
          tags=None, images: dict | None = None, model=None, tag_of=tag_commit, head: str | None = None,
          repo: Repo | None = None, verify_images=None) -> dict:
    """campaign None: the publication's view (no campaign listing condition). head: the executing
    commit, whose records hold the authorization (ADR 0011); the code is `commit`."""
    if head is not None:
        repo = repo or Repo()
        gates = gates or _json(repo.show(head, GATES))
        approvals = approvals if approvals is not None else (repo.show(head, APPROVALS) or b"").decode()
        tag_of = repo.tag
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
    if campaign is not None:
        add("campaign listed", campaign in cand.get("campaigns", []), f"{campaign}; listed: {', '.join(cand.get('campaigns', []))}")
    pinned, at_tag = str(cand.get("commit") or ""), tag_of(version)
    tag_ok = at_tag == pinned if head is not None else at_tag in (None, pinned)
    add("commit pinned", bool(COMMIT.match(pinned)) and pinned == commit and tag_ok,
        f"pinned {pinned[:7] or 'none'}, checked {commit[:7]}, tag {at_tag[:7] if at_tag else 'not created'}"
        + (" (the tag must exist when the authorization is read from HEAD)" if head is not None and not at_tag else ""))
    if head is not None and head != commit:
        ok = bool(COMMIT.match(commit)) and repo.is_ancestor(commit, head)
        add("ancestor of the executing commit", ok, f"{commit[:7]} {'is' if ok else 'is not'} an ancestor of {head[:7]}")
        delta = delta_problems(repo, version, commit, head) if ok else ["not checked: not an ancestor"]
        add("record-only delta", not delta, "; ".join(delta) or f"only records changed since {commit[:7]}")
    if campaign is not None:
        bad = disabled_inputs(gate.file_at(commit, CAMPAIGN_INPUTS))
        add("operational artifacts", not bad, "; ".join(bad) or "no input disabled by tools/security/operational.json")
    lock = json.loads(gate.file_at(commit, "upstream.lock") or "{}").get("pinned", {})
    need = rel.get("required_upstream", {})
    add("upstream pin", lock.get("tag") == need.get("version") and lock.get("commit") == need.get("commit"),
        f"upstream.lock {lock.get('tag')} {str(lock.get('commit'))[:7]}, required {need.get('version')} {str(need.get('commit'))[:7]}")
    spend = spend_problems(cand, model, gates)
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
    # D-126: whatever the candidate lists, and never the result of a pull request's comparison with main.
    if gh is None:
        add("operational security", False, "not asked (offline): nothing is admitted without it")
    else:
        add("operational security", *gate.operational(gh, commit))
    pending = attestation.not_validated()
    add("provenance verifier validated on a real publication", not pending, pending or "on record")
    if images is not None:
        from tools.lifecycle import image_digests as D
        bad = D.validate(images, ("pipeline",))
        if images.get("release") != version:
            bad.append(f"record is for {images.get('release')}, not {version}")
        if images.get("commit") != pinned:
            bad.append("record commit is not the candidate's commit")
        ran = str((images.get("executor") or {}).get("commit"))
        if head is not None and not (COMMIT.match(ran) and repo.is_ancestor(pinned, ran) and repo.is_ancestor(ran, head)):
            bad.append("the publication's commit is not between the candidate's and the executing one")
        add("image digests", not bad, "; ".join(bad) or "pipeline digest recorded for this candidate and commit")
        if gh is None:
            add("image provenance", False, "signature not checked (offline)")
        else:  # asked again of the verifier: a record is only a record (0.8-110)
            wrong = ["not asked: the record is refused"] if bad else (verify_images or attestation.check_record)(images)
            add("image provenance", not wrong, "; ".join(wrong) or "attestation verified: issuer, workflow, commit, run and digest")
    out = {"candidate": version, "commit": commit, "campaign": campaign,
           "ok": all(r["ok"] for r in results), "results": results}
    if head is not None:
        out["identities"] = identities(repo, version, commit, head, row, images)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("version")
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--campaign")
    who.add_argument("--publish", action="store_true", help="the publication's view (publish.yml): no campaign")
    ap.add_argument("--commit", default="HEAD", help="the code's commit (default HEAD; see --from-tag)")
    ap.add_argument("--from-tag", action="store_true", help="the code is the commit of the candidate's tag (ADR 0011)")
    ap.add_argument("--head", default=None, help="the executing commit, whose records hold the authorization (ADR 0011)")
    ap.add_argument("--images", type=Path, help="the digest record to check against the candidate")
    ap.add_argument("--offline", action="store_true", help="skip the CI results (condition 8)")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    repo = Repo()
    head = repo.rev(args.head) if args.head else None
    if args.head and head is None:
        print(f"refused: --head {args.head} is not a commit")
        return 1
    commit = repo.tag(args.version) if args.from_tag else repo.rev(args.commit)
    if commit is None:
        print(f"refused: {'the tag ' + args.version + ' does not exist' if args.from_tag else args.commit + ' is not a commit'}")
        return 1
    images = json.loads(args.images.read_text()) if args.images else None
    campaign = None if args.publish else args.campaign
    out = check(args.version, commit, campaign, None if args.offline else gate.GitHub(commit), images=images,
                head=head, repo=repo if head else None)
    lines = [f"{'PASS' if r['ok'] else 'FAIL'}  {r['condition']}: {r['detail']}" for r in out["results"]]
    lines.append(f"{args.version} at {commit[:7]} for {campaign or 'publication'}: "
                 + ("admitted (experimental candidate; never a release)" if out["ok"] else "NOT admitted"))
    print("\n".join(lines))
    if args.json:
        args.json.write_text(json.dumps(out, indent=2) + "\n")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
