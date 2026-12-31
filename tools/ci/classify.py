#!/usr/bin/env python3
"""CI lane of a pull request: `editorial` (checks, lint and security only), `records` (those plus
the semantic, integrity, authorization, identity and admission tests of operational records) or
`full` (every job).

Backlog 0.8-75, phase 1. The workflow runs the copy of this file from the pull request's base
commit (`git archive HEAD^1`), so a pull request cannot change the code or the policy that decides
which of its own tests may be skipped. A pull request that changes this file, a workflow or any
tool always gets `full` anyway: only editorial Markdown can take the fast lane.

Fail closed. Every one of these gives `full`:
- an event other than `pull_request` (push to `main`, manual runs: the commits that are pinned,
  tagged or released always get every job);
- no merge commit (`HEAD^2` absent), a git error, an empty change list;
- any changed path that is not editorial (unknown and cross-cutting paths included);
- any error in this program (the workflow treats a missing or unknown answer as `full`).

Editorial: Markdown under `docs/` that no tool reads as an executable contract. Not editorial,
whatever their extension: the approvals (`docs/05-approvals.md`, read by the candidate and
release gates), release notes, ADRs are editorial but the evidence packages are not (anything
in a subdirectory of `docs/evidence/<version>/`, such as campaign packages and the Evidence
Collector fixture), and everything outside `docs/` (release-gates.json, images/digests.json,
upstream.lock, manifests, EEF, code, tests, workflows, requirements). Those keep every semantic,
integrity and admission test.

Records (phase 2): the files ADR 0011 lets change after a candidate's commit, and the evidence
packages: release-gates.json, images/digests.json, docs/05-approvals.md, the approved workflow
manifests, release notes, campaign packages and the Evidence Collector fixture. A pull request made
only of records (and editorial Markdown) runs RECORD_TESTS and the mutations whose tests all lie
inside them, besides checks, lint and security; terraform, adapters and the other mutations do not
run, because no record is an input to them (tests/test_ci_classify.py fails if a test that reads a
record is missing from RECORD_TESTS). A push to main still runs every job, and the candidate and
release gates re-read the records when they are used.

Standard library only.

    python3 -I tools/ci/classify.py --repo . --event pull_request [--github-output FILE] [--summary FILE]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

FULL, RECORDS, EDITORIAL = "full", "records", "editorial"
ORDER = {EDITORIAL: 0, RECORDS: 1, FULL: 2}

RECORD_FILES = (
    "release-gates.json", "images/digests.json", "docs/05-approvals.md",
    "infra/github/templates/approved-campaign.json", "infra/github/templates/approved-publish.json",
)
RECORD_PATTERNS = (
    re.compile(r"docs/releases/[A-Za-z0-9._-]+\.md"),
    re.compile(r"docs/evidence/[^/]+/campaigns/.+"),
    re.compile(r"docs/evidence/[^/]+/evidence-collector/.+"),
)
# The tests of the records, run with the pinned dependencies (moto included) in the records lane.
RECORD_TESTS = (
    "tests.test_candidate", "tests.test_candidate_identity", "tests.test_prepin", "tests.test_release_gate",
    "tests.test_image_digests", "tests.test_campaign_template", "tests.test_eef_aws",
    "tests.test_evidence_collector", "tests.test_eef_report", "tests.test_check_repo", "tests.test_ci_classify",
    "tests.test_lifecycle.DestroyWrapperTest", "tests.test_lifecycle_simulation.PreflightUnitTest",
    "tests.test_campaign.PureTest", "tests.test_security_integration",
)

# Markdown under docs/ that tools read as contracts or inputs: never editorial.
CONTRACT_MARKDOWN = (
    "docs/05-approvals.md",  # approval rows (tools/release/candidate.py, tools/release/gate.py)
)
CONTRACT_PREFIXES = (
    "docs/releases/",  # release notes checked by the release gate
)
# docs/evidence/<version>/<name>.md is a narrative record (ADR 0011); anything deeper is a package.
EVIDENCE_NARRATIVE = re.compile(r"docs/evidence/[^/]+/[^/]+\.md")
SAFE_PATH = re.compile(r"[A-Za-z0-9._/-]+")


def lane_of(path: str) -> tuple[str, str]:
    """The lane one changed path allows, with the reason."""
    if not SAFE_PATH.fullmatch(path) or "/../" in f"/{path}/" or path.startswith("/"):
        return FULL, "unusual path name"
    if path in RECORD_FILES or any(p.fullmatch(path) for p in RECORD_PATTERNS):
        return RECORDS, "operational record"
    if not (path.startswith("docs/") and path.endswith(".md")):
        return FULL, "not Markdown under docs/"
    if path in CONTRACT_MARKDOWN or path.startswith(CONTRACT_PREFIXES):
        return FULL, "Markdown read as a contract, not a known record"
    if path.startswith("docs/evidence/") and not EVIDENCE_NARRATIVE.fullmatch(path):
        return FULL, "inside an evidence package"
    return EDITORIAL, "editorial Markdown"


def decide(event: str, paths: list[str] | None) -> tuple[str, list[tuple[str, str, str]], str]:
    """(lane, per-path decisions, reason). `paths` None means the change list is unknown."""
    if event != "pull_request":
        return FULL, [], f"event {event or 'unknown'}: every job runs"
    if paths is None:
        return FULL, [], "change list unknown (no merge commit or git error)"
    if not paths:
        return FULL, [], "empty change list"
    rows = [(p, *lane_of(p)) for p in sorted(set(paths))]
    lane = max((lane for _, lane, _ in rows), key=ORDER.__getitem__)
    reason = {EDITORIAL: "editorial Markdown only", RECORDS: "operational records (and editorial Markdown) only",
              FULL: "at least one path needs every job"}[lane]
    return lane, rows, reason


def changed_paths(repo: Path) -> list[str] | None:
    """Paths changed by the pull request: its merge commit against the base parent. Renames count
    as two paths (old and new). None on any doubt."""
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if git("rev-parse", "--verify", "-q", "HEAD^2").returncode != 0:
        return None
    r = git("diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD")
    if r.returncode != 0:
        return None
    try:
        return [p for p in r.stdout.decode("utf-8").split("\0") if p]
    except UnicodeDecodeError:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--event", default="")
    ap.add_argument("--github-output", type=Path)
    ap.add_argument("--summary", type=Path)
    ap.add_argument("--record-tests", action="store_true", help="print RECORD_TESTS, one per line, and exit")
    a = ap.parse_args(argv)
    if a.record_tests:
        print("\n".join(RECORD_TESTS))
        return 0
    try:
        lane, rows, reason = decide(a.event, changed_paths(a.repo) if a.event == "pull_request" else [])
    except Exception as exc:  # noqa: BLE001 - fail closed on anything unexpected
        lane, rows, reason = FULL, [], f"classifier error: {type(exc).__name__}"
    print(f"lane: {lane} ({reason})")
    for p, l, why in rows:
        print(f"  {l:9s} {p} ({why})")
    if a.github_output:
        with a.github_output.open("a") as f:
            f.write(f"lane={lane}\n")
    if a.summary:
        with a.summary.open("a") as f:
            f.write(f"### CI lane: `{lane}`\n\n{reason}.\n\n")
            f.write("".join(f"- `{l}` {p} ({why})\n" for p, l, why in rows[:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
