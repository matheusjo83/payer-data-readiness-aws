#!/usr/bin/env python3
"""CI lane of a pull request: `editorial` (checks, lint and security only) or `full` (every job).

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

Standard library only.

    python3 -I tools/ci/classify.py --repo . --event pull_request [--github-output FILE] [--summary FILE]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

FULL, EDITORIAL = "full", "editorial"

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
    if not (path.startswith("docs/") and path.endswith(".md")):
        return FULL, "not Markdown under docs/"
    if path in CONTRACT_MARKDOWN or path.startswith(CONTRACT_PREFIXES):
        return FULL, "Markdown read as a contract"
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
    if all(lane == EDITORIAL for _, lane, _ in rows):
        return EDITORIAL, rows, "editorial Markdown only"
    return FULL, rows, "at least one path needs every job"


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
    a = ap.parse_args(argv)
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
