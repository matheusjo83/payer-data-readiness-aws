#!/usr/bin/env python3
"""Repository consistency and disclosure checks (AWS v0.1.0 item 0.1-11).

    python tools/checks/check_repo.py

1. Every tracked *.json file parses.
2. Every relative Markdown link points to a file or directory that exists.
3. No AWS account identifiers, ARNs, access keys or resource endpoints appear in the tree
   (evidence publication policy, D-18 in docs/05-approvals.md). The only 12-digit values allowed
   are the two documented test placeholders (twelve ones and twelve twos, D-25).
4. Deployment guards (D-25): no workflow runs `terraform plan` or `terraform apply`, requests an
   OIDC token or configures AWS credentials; no Terraform backend block names a bucket, key or
   region.

Exits non-zero on any finding. Standard library only; uses `git ls-files`, so untracked and
ignored files (for example `.cache/`) are not scanned.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SENSITIVE = {
    "12-digit number (possible AWS account ID)": re.compile(
        r"(?<![0-9A-Za-z])(?!1{12}(?![0-9])|2{12}(?![0-9]))[0-9]{12}(?![0-9A-Za-z])"),
    # ARNs whose account field is a literal: empty (S3), interpolated (${...}) and the two
    # documented placeholders are allowed (D-18 forbids ARNs carrying account IDs).
    "ARN with an account ID": re.compile(
        r"arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:(?!(?:1{12}|2{12})?:|\$\{)[^:\s\"']+:"),
    "AWS access key ID": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "secret access key assignment": re.compile(r"aws_secret_access_key\s*[=:]", re.IGNORECASE),
    "resource endpoint": re.compile(
        r"[a-z0-9-]+\.(?:[a-z0-9-]+\.)?(?:rds|execute-api|elb|cloudfront|lambda-url)\.[a-z0-9.-]*amazonaws\.com"
        r"|[a-z0-9-]+\.cloudfront\.net"),
}
# This file holds the patterns themselves; its test data must not trip them.
SELF = {"tools/checks/check_repo.py", "tests/test_check_repo.py"}


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True)
    return [f for f in out.stdout.split("\0") if f]


def check_json(files: list[str]) -> list[str]:
    errors = []
    for f in files:
        if f.endswith(".json"):
            try:
                json.loads((ROOT / f).read_text())
            except (ValueError, OSError) as exc:
                errors.append(f"{f}: invalid JSON: {exc}")
    return errors


def broken_links(path: str, text: str) -> list[str]:
    errors = []
    in_code = False
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        for target in LINK.findall(line):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
                continue  # external URL, mailto, or same-file anchor
            rel = target.split("#", 1)[0]
            if not (ROOT / path).parent.joinpath(rel).resolve().exists():
                errors.append(f"{path}:{n}: broken link {target!r}")
    return errors


def check_links(files: list[str]) -> list[str]:
    errors = []
    for f in files:
        if f.endswith(".md"):
            errors += broken_links(f, (ROOT / f).read_text())
    return errors


def sensitive_findings(path: str, text: str) -> list[str]:
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        for label, rx in SENSITIVE.items():
            if rx.search(line):
                found.append(f"{path}:{n}: {label}")
    return found


def check_sensitive(files: list[str]) -> list[str]:
    errors = []
    for f in files:
        if f in SELF:
            continue
        try:
            text = (ROOT / f).read_text()
        except (UnicodeDecodeError, OSError):
            continue  # binary files
        errors += sensitive_findings(f, text)
    return errors


WORKFLOW_FORBIDDEN = {
    "terraform plan or apply": re.compile(r"\bterraform\b[^\n#]*\s(?:plan|apply)\b"),
    "OIDC token permission": re.compile(r"id-token\s*:\s*write"),
    "AWS credentials action": re.compile(r"aws-actions/configure-aws-credentials"),
}
BACKEND_BLOCK = re.compile(r'backend\s+"s3"\s*\{(?P<body>[^}]*)\}', re.S)
BACKEND_FORBIDDEN = re.compile(r"^\s*(bucket|key|region|profile|role_arn|dynamodb_table)\s*=", re.M)


def workflow_findings(path: str, text: str) -> list[str]:
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for label, rx in WORKFLOW_FORBIDDEN.items():
            if rx.search(line):
                found.append(f"{path}:{n}: forbidden in workflows before v0.8.0: {label}")
    return found


def backend_findings(path: str, text: str) -> list[str]:
    found = []
    for m in BACKEND_BLOCK.finditer(text):
        for b in BACKEND_FORBIDDEN.finditer(m.group("body")):
            found.append(f"{path}: backend block sets {b.group(1)!r}; supply it with -backend-config")
    return found


def check_guards(files: list[str]) -> list[str]:
    errors = []
    for f in files:
        if f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml")):
            errors += workflow_findings(f, (ROOT / f).read_text())
        elif f.endswith(".tf"):
            errors += backend_findings(f, (ROOT / f).read_text())
    return errors


def main() -> int:
    files = tracked_files()
    errors = check_json(files) + check_links(files) + check_sensitive(files) + check_guards(files)
    for e in errors:
        print(e, file=sys.stderr)
    print(f"checked {len(files)} tracked files: {len(errors)} finding(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
