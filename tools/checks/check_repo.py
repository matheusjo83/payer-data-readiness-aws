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
   region. One exception (D-73 proposed): `.github/workflows/aws-oidc-check.yml` may request an
   OIDC token and configure AWS credentials, and only while it keeps every rule of
   `oidc_check_findings` (manual trigger, environment aws-campaign, main only, pinned action, no
   checkout, 900-second credentials, `aws sts get-caller-identity` as its only AWS call, nothing
   printed about the identity, no artifacts, no Terraform).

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


# D-73 proposed: the one workflow that may authenticate to AWS before v0.8.0, and the rules that
# keep it an authentication check. Any change outside these rules makes the repository check fail.
OIDC_CHECK_WORKFLOW = ".github/workflows/aws-oidc-check.yml"
OIDC_CHECK_ACTION = "aws-actions/configure-aws-credentials@dc15517bef6b1d2dbba9c6871a971c61ecfbc08e"
OIDC_CHECK_EXEMPT = {"OIDC token permission", "AWS credentials action"}
OIDC_CHECK_REQUIRED = {
    "top-level permissions {}": re.compile(r"^permissions:\s*\{\}\s*$"),
    "environment aws-campaign": re.compile(r"^\s+environment:\s*aws-campaign\s*$"),
    "main only": re.compile(r"^\s+if:\s*github\.ref\s*==\s*'refs/heads/main'\s*$"),
    "900-second credentials": re.compile(r"^\s+role-duration-seconds:\s*900\s*$"),
    "account ID masked": re.compile(r"^\s+mask-aws-account-id:\s*true\s*$"),
    "role from the environment secret": re.compile(
        r"^\s+role-to-assume:\s*\$\{\{\s*secrets\.PDR_OIDC_CHECK_ROLE_ARN\s*\}\}\s*$"),
    "region us-east-1": re.compile(r"^\s+aws-region:\s*us-east-1\s*$"),
    "one attempt": re.compile(r"^\s+retry-max-attempts:\s*1\s*$"),
    "timeout of at most 5 minutes": re.compile(r"^\s+timeout-minutes:\s*[1-5]\s*$"),
}
OIDC_CHECK_FORBIDDEN = {
    "terraform": re.compile(r"\bterraform\b", re.IGNORECASE),
    "checkout": re.compile(r"actions/checkout"),
    "artifact upload": re.compile(r"upload-artifact|actions/cache"),
    "credentials as outputs": re.compile(r"output-credentials|output-env-credentials:\s*false"),
    "role chaining or session policies": re.compile(r"role-chaining|inline-session-policy|managed-session-policies"
                                                     r"|aws-access-key-id|aws-secret-access-key|web-identity-token-file"),
    "other interpreters or tools": re.compile(r"\b(python3?|node|ruby|perl|pip|npm|npx|docker|curl|wget|gh|eval|source)\b"
                                              r"|\b(?:ba)?sh\s+-c\b"),
    "token request variables": re.compile(r"ACTIONS_ID_TOKEN_REQUEST"),
    "outputs, summaries or exported environment": re.compile(r"GITHUB_(OUTPUT|STEP_SUMMARY|ENV|PATH|STATE)"),
    "debug tracing": re.compile(r"set\s+-[a-z]*x|ACTIONS_STEP_DEBUG|SHOW_STACK_TRACE"),
    "automatic or reusable trigger": re.compile(r"^\s*(push|pull_request\w*|schedule|workflow_call|workflow_run|"
                                                r"repository_dispatch|issue\w*|release|merge_group)\s*:"),
    "variables or other secrets": re.compile(r"\bvars\.|secrets\.(?!PDR_OIDC_CHECK_ROLE_ARN\b)"),
}
OIDC_CHECK_AWS_CALL = re.compile(r"\baws\s+([a-z0-9-]+)(?:\s+([a-z0-9-]+))?")


def _strip_comment(line: str) -> str:
    """The line without a trailing YAML comment (a '#' preceded by whitespace or at the start)."""
    return re.split(r"(?:^|\s)#", line, maxsplit=1)[0].rstrip()


def oidc_check_findings(path: str, text: str) -> list[str]:
    """Rules of the D-73 exception; each finding names the rule it breaks."""
    lines = [_strip_comment(l) for l in text.splitlines()]
    body = [l for l in lines if l.strip()]
    found = []

    def finding(rule: str) -> None:
        found.append(f"{path}: OIDC check exception (D-73) broken: {rule}")

    for rule, rx in OIDC_CHECK_REQUIRED.items():
        if sum(1 for l in body if rx.search(l)) != 1:
            finding(f"needs exactly one line for: {rule}")
    for rule, rx in OIDC_CHECK_FORBIDDEN.items():
        if any(rx.search(l) for l in body):
            finding(f"forbidden: {rule}")

    # Trigger: workflow_dispatch alone, without inputs.
    try:
        start = next(i for i, l in enumerate(body) if re.match(r"^(on|\"on\"|'on'):\s*$", l))
    except StopIteration:
        finding("needs an 'on:' block with workflow_dispatch only")
    else:
        block = []
        for l in body[start + 1:]:
            if not l.startswith((" ", "\t")):
                break
            block.append(l.strip())
        if block != ["workflow_dispatch:"]:
            finding("the only trigger is workflow_dispatch, without inputs")

    uses = [m.group(1) for l in body for m in [re.search(r"\buses:\s*(\S+)", l)] if m]
    if uses != [OIDC_CHECK_ACTION]:
        finding(f"the only action is {OIDC_CHECK_ACTION} (found {uses})")
    if sum(1 for l in body if re.search(r"\bruns-on:", l)) != 1:
        finding("exactly one job")
    writes = [l.strip() for l in body if re.search(r":\s*write\s*$", l)]
    if writes != ["id-token: write"]:
        finding(f"the only write permission is id-token (found {writes})")

    calls = [(m.group(1), m.group(2)) for l in body if not re.search(r"\buses:|aws-region:|configure-aws", l)
             for m in OIDC_CHECK_AWS_CALL.finditer(l)]
    if calls != [("sts", "get-caller-identity")]:
        finding(f"the only explicit AWS call is 'aws sts get-caller-identity' (found {calls})")

    # Nothing about the identity is printed: output commands carry literal text only.
    for l in body:
        if re.search(r"\b(echo|printf|tee|cat)\b", l) and ("$" in l or "::" in l):
            finding(f"prints a variable or a workflow command: {l.strip()}")
    return found


# D-73 proposed: each AWS environment is referenced only by the workflow files its role trusts, so the
# separation between roles does not depend on IAM evaluating job_workflow_ref (V-1). Workflows not
# written yet are listed so the rule needs no change when they are moved into place.
AWS_ENVIRONMENTS = {
    "aws-campaign": {"aws-oidc-check.yml", "campaign.yml"},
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
        if f == OIDC_CHECK_WORKFLOW:
            text = (ROOT / f).read_text()
            errors += [e for e in workflow_findings(f, text) if e.rsplit(": ", 1)[1] not in OIDC_CHECK_EXEMPT]
            errors += oidc_check_findings(f, text)
        elif f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml")):
            errors += workflow_findings(f, (ROOT / f).read_text())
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
