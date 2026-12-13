#!/usr/bin/env python3
"""Repository consistency and disclosure checks (AWS v0.1.0 item 0.1-11).

    python tools/checks/check_repo.py

1. Every tracked *.json file parses.
2. Every relative Markdown link points to a file or directory that exists.
3. No AWS account identifiers, ARNs, access keys or resource endpoints appear in the tree
   (evidence publication policy, D-18 in docs/05-approvals.md). The only 12-digit values allowed
   are the two documented test placeholders (twelve ones and twelve twos, D-25).
4. Every Amazon States Language definition (`*.asl.json`) has a global timeout of at most 24 hours,
   a timeout on every Task state (nested Parallel and Map states included), at most two retry
   attempts per retrier (ADR 0003), and only transitions to states that exist.
5. Deployment guards (D-25): no workflow runs `terraform plan` or `terraform apply`, requests an
   OIDC token or configures AWS credentials; no Terraform backend block names a bucket, key or
   region. There is no exception: the D-73 authentication check (`aws-oidc-check.yml`) was
   retired with the temporary role (backlog 0.8-03, document 17, section 11.6).

Exits non-zero on any finding. Standard library only; uses `git ls-files`, so untracked and
ignored files (for example `.cache/`) are not scanned.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
sys.path.insert(0, str(ROOT))
from tools.security.patterns import DETECT as SENSITIVE

# This file holds the patterns themselves; its test data must not trip them.
SELF = {"tools/checks/check_repo.py", "tests/test_check_repo.py", "tools/security/patterns.py",
        "tests/test_sanitize.py"}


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


def _asl_states(states: dict, where: str):
    """Yield (path, name, state) for every state, descending into Parallel branches and Map."""
    for name, state in states.items():
        yield where, name, state, states
        for i, branch in enumerate(state.get("Branches", [])):
            yield from _asl_states(branch.get("States", {}), f"{where}/{name}/branch{i}")
        inner = state.get("ItemProcessor") or state.get("Iterator")
        if inner:
            yield from _asl_states(inner.get("States", {}), f"{where}/{name}/map")


def asl_findings(path: str, text: str) -> list[str]:
    try:
        doc = json.loads(text)
    except ValueError as exc:
        return [f"{path}: invalid JSON: {exc}"]
    found = []
    timeout = doc.get("TimeoutSeconds")
    if not isinstance(timeout, int) or not 0 < timeout <= 86400:
        found.append(f"{path}: global TimeoutSeconds missing or outside 1..86400")
    if doc.get("StartAt") not in doc.get("States", {}):
        found.append(f"{path}: StartAt names no state")
    for where, name, state, siblings in _asl_states(doc.get("States", {}), ""):
        label = f"{path}:{where}/{name}"
        if state.get("Type") == "Task" and "TimeoutSeconds" not in state and "TimeoutSecondsPath" not in state:
            found.append(f"{label}: Task state without TimeoutSeconds")
        for retrier in state.get("Retry", []):
            if retrier.get("MaxAttempts", 3) > 2:  # States Language default is 3
                found.append(f"{label}: retrier allows more than 2 attempts")
        targets = [state.get("Next"), state.get("Default")] + [c.get("Next") for c in state.get("Choices", [])] \
            + [c.get("Next") for c in state.get("Catch", [])]
        for t in targets:
            if t is not None and t not in siblings:
                found.append(f"{label}: transition to unknown state {t!r}")
    if path.startswith("infra/state-machines/"):
        # Deployed definitions stay inside what the local harness implements and tests (D-30).
        found += [f"{path}: {p}" for p in _harness().subset_findings(doc)]
    return found


def _harness():
    import importlib.util
    if "asl_harness" not in sys.modules:
        spec = importlib.util.spec_from_file_location("asl_harness", ROOT / "tools" / "asl" / "harness.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["asl_harness"] = module  # dataclasses need the module registered
        spec.loader.exec_module(module)
    return sys.modules["asl_harness"]


WORKFLOW_FORBIDDEN = {
    "terraform plan or apply": re.compile(r"\bterraform\b[^\n#]*\s(?:plan|apply)\b"),
    "OIDC token permission": re.compile(r"id-token\s*:\s*write"),
    "AWS credentials action": re.compile(r"aws-actions/configure-aws-credentials"),
}
BACKEND_BLOCK = re.compile(r'backend\s+"s3"\s*\{(?P<body>[^}]*)\}', re.DOTALL)
BACKEND_FORBIDDEN = re.compile(r"^\s*(bucket|key|region|profile|role_arn|dynamodb_table)\s*=", re.MULTILINE)


# The one exception to the OIDC rules (D-86, A1b activation): this exact path, holding exactly the
# bytes the owner reviewed (infra/github/validation/campaign.yml, whose SHA-256 is in approved.json),
# which tools/checks/a1b_workflow.py accepts. The path is fixed here, not read from the manifest, so
# the manifest cannot move the exception. Every other rule (Terraform, environments) still applies
# to it, and every other workflow file keeps every rule. Changing the reviewed bytes, the manifest
# or this check needs a pull request the owner reviews: the hash binds the file to what was
# reviewed, it is not an authorization by itself.
A1B_ACTIVE = ".github/workflows/campaign.yml"
A1B_SOURCE = "infra/github/validation/campaign.yml"
A1B_MANIFEST = "infra/github/validation/approved.json"
OIDC_LABELS = ("OIDC token permission", "AWS credentials action")


def a1b_activation_refusal(path: str, data: bytes, manifest: dict, source: bytes | None, structural=None) -> str:
    """Why `path` does not get the A1b exception, or "" when it does. `structural(text)` is
    a1b_workflow.findings when PyYAML is available (the adapters job, the tests); without it the
    exception rests on the hash and the byte-for-byte copy, whose content that job checks."""
    if path != A1B_ACTIVE:
        return "not the A1b activation path"
    if manifest.get("activate_as") != A1B_ACTIVE or manifest.get("file") != A1B_SOURCE:
        return "approved.json does not name the A1b path and source"
    if not re.fullmatch(r"[0-9a-f]{64}", str(manifest.get("sha256", ""))):
        return "approved.json holds no SHA-256"
    if hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        return "SHA-256 differs from approved.json"
    if source is None or data != source:
        return f"not a byte-for-byte copy of {A1B_SOURCE}"
    if structural is not None:
        found = structural(data.decode())
        if found:
            return f"a1b_workflow.py: {found[0]}"
    return ""


def _a1b_structural():
    try:
        sys.path.insert(0, str(ROOT / "tools" / "checks"))
        import a1b_workflow
    except ImportError:  # no PyYAML here: the hash and the copy still bind the reviewed bytes
        return None
    return a1b_workflow.findings


def a1b_exception(path: str) -> str:
    """"" when `path` is the approved A1b workflow; otherwise the reason (for the message)."""
    try:
        manifest = json.loads((ROOT / A1B_MANIFEST).read_text())
        source = (ROOT / A1B_SOURCE).read_bytes() if (ROOT / A1B_SOURCE).is_file() else None
        data = (ROOT / path).read_bytes()
    except (OSError, ValueError) as exc:
        return f"cannot read the A1b manifest or files ({type(exc).__name__})"
    return a1b_activation_refusal(path, data, manifest, source, _a1b_structural())


# B4 (D-88): the same exception for the other workflows C1 needs, each at a path fixed here with
# its reviewed source and its manifest (same schema as approved.json). The manifest cannot move
# the exception, a missing manifest refuses it, and each activation is its own pull request and
# owner decision. Their structure is checked by the template's own required tests
# (tests/test_cleanup_template.py, tests/test_publish_template.py), which run on the source the
# active file must equal byte for byte. The operational campaign.yml takes the A1b path at O-3, in
# its own pull request that changes this table.
ACTIVATIONS = {
    ".github/workflows/cleanup.yml": ("infra/github/templates/cleanup.yml", "infra/github/templates/approved-cleanup.json"),
    ".github/workflows/publish.yml": ("infra/github/templates/publish.yml", "infra/github/templates/approved-publish.json"),
    # O-3 (ADR 0011): the operational campaign workflow at the A1b path. Until the activation the A1b
    # copy stays there under its own exception; the activation pull request then only replaces the
    # file and adds the manifest, which the candidate's record-only delta admits (byte-for-byte copy
    # of the template at the candidate's commit).
    ".github/workflows/campaign.yml": ("infra/github/templates/campaign.yml", "infra/github/templates/approved-campaign.json"),
}


def activation_refusal(path: str, data: bytes, manifest: dict, source: bytes | None) -> str:
    """Why `path` does not get the B4 exception, or "" when it does."""
    if path not in ACTIVATIONS:
        return "not an approved activation path"
    src, man = ACTIVATIONS[path]
    if manifest.get("activate_as") != path or manifest.get("file") != src:
        return f"{man} does not name this path and source"
    if not re.fullmatch(r"[0-9a-f]{64}", str(manifest.get("sha256", ""))):
        return f"{man} holds no SHA-256"
    if hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        return f"SHA-256 differs from {man}"
    if source is None or data != source:
        return f"not a byte-for-byte copy of {src}"
    return ""


def activation_exception(path: str) -> str:
    """"" when `path` is an approved B4 activation; otherwise the reason."""
    if path not in ACTIVATIONS:
        return "not an approved activation path"
    src, man = ACTIVATIONS[path]
    try:
        manifest = json.loads((ROOT / man).read_text())
        source = (ROOT / src).read_bytes() if (ROOT / src).is_file() else None
        data = (ROOT / path).read_bytes()
    except (OSError, ValueError) as exc:
        return f"cannot read {man} or the files ({type(exc).__name__})"
    return activation_refusal(path, data, manifest, source)


def workflow_findings(path: str, text: str, exempt: tuple[str, ...] = ()) -> list[str]:
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for label, rx in WORKFLOW_FORBIDDEN.items():
            if label in exempt:
                continue
            if rx.search(line):
                found.append(f"{path}:{n}: forbidden in workflows before v0.8.0: {label}")
    return found


def backend_findings(path: str, text: str) -> list[str]:
    found = []
    for m in BACKEND_BLOCK.finditer(text):
        for b in BACKEND_FORBIDDEN.finditer(m.group("body")):
            found.append(f"{path}: backend block sets {b.group(1)!r}; supply it with -backend-config")
    return found


def _strip_comment(line: str) -> str:
    """The line without a trailing YAML comment (a '#' preceded by whitespace or at the start)."""
    return re.split(r"(?:^|\s)#", line, maxsplit=1)[0].rstrip()


# D-73: each AWS environment is referenced only by the workflow files its role trusts, so the
# separation between roles does not depend on IAM evaluating job_workflow_ref (V-1). Workflows not
# written yet are listed so the rule needs no change when they are moved into place.
AWS_ENVIRONMENTS = {
    "aws-campaign": {"campaign.yml"},
    "aws-campaign-run": {"campaign.yml"},
    "aws-campaign-cleanup": {"campaign.yml", "cleanup.yml"},
    "aws-audit": {"campaign.yml", "reconcile.yml"},
    "aws-publish": {"publish.yml"},
    "aws-preflight": {"campaign.yml"},
}
ENVIRONMENT_INLINE = re.compile(r"^\s*environment:\s*['\"]?([^'\"\s{}]+)")
ENVIRONMENT_BLOCK = re.compile(r"^\s*environment:\s*$")
ENVIRONMENT_NAME = re.compile(r"^\s*name:\s*['\"]?([^'\"\s]+)")


def environment_findings(path: str, text: str) -> list[str]:
    """An `aws-*` environment referenced by a workflow file its role does not trust."""
    name = path.rsplit("/", 1)[-1]
    found = []
    in_block = False
    for n, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw)
        if not line.strip():
            continue
        m = ENVIRONMENT_INLINE.match(line)
        if ENVIRONMENT_BLOCK.match(line):
            in_block, m = True, None
            continue
        if in_block:
            m = ENVIRONMENT_NAME.match(line) or m
            in_block = False
        if not m or not m.group(1).startswith("aws-"):
            continue
        env = m.group(1)
        if env not in AWS_ENVIRONMENTS:
            found.append(f"{path}:{n}: unknown AWS environment {env!r} (D-73)")
        elif name not in AWS_ENVIRONMENTS[env]:
            found.append(f"{path}:{n}: environment {env!r} is reserved for {sorted(AWS_ENVIRONMENTS[env])} (D-73)")
    return found


def check_guards(files: list[str]) -> list[str]:
    errors = []
    for f in files:
        if f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml")):
            errors += environment_findings(f, (ROOT / f).read_text())
        if f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml")):
            if f == A1B_ACTIVE and not a1b_exception(f):
                why, kind = "", "A1b"  # the A1b copy, until O-3
            elif f in ACTIVATIONS:
                why, kind = activation_exception(f), "activation"
                if why and f == A1B_ACTIVE:
                    why, kind = f"{a1b_exception(f)}; nor the reviewed operational copy: {why}", "A1b"
            else:
                why, kind = "not the A1b activation path", ""
            found = workflow_findings(f, (ROOT / f).read_text(), exempt=OIDC_LABELS if not why else ())
            if why and kind:
                found = [x + f" ({kind} exception refused: {why})" for x in found]
            errors += found
        elif f.endswith(".tf"):
            errors += backend_findings(f, (ROOT / f).read_text())
        elif f.endswith(".asl.json"):
            errors += asl_findings(f, (ROOT / f).read_text())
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
