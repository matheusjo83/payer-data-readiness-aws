#!/usr/bin/env python3
"""Structural check of the validation-only workflow (D-85): infra/github/validation/campaign.yml.

    python tools/checks/a1b_workflow.py [FILE]     (exit 1 with the findings, 0 when clean)

That file is the only content that may first become .github/workflows/campaign.yml. It can do
one thing, A1b, and this check makes that a property of the file rather than of an `if:` or of
the input an operator chooses:

- allow lists, not deny lists: exactly the five known jobs; exactly one input, `confirm`, free
  text, no choice of mode; only `workflow_dispatch`; only the pinned actions listed in ALLOWED_USES;
  every line of every `run:` must match one of ALLOWED_RUN (the A1b script, the hash-pinned
  dependency install, the report sanitization, the plan's own guard), so no deployment,
  Terraform, campaign, cleanup, publication, image, watchdog or AWS CLI command can be added
  without failing it;
- a deny list on top, for the operational words (ALWAYS_FORBIDDEN), outside comments;
- each role job: its role's environment and secret (from the module's `github_environments`),
  `--role` equal to its own role, `id-token: write` only there, 900-second sessions with
  `disable-retry: true` and no other credentials input, masked account, dependencies installed
  before credentials, reports sanitized before upload, `main` only;
- nothing crosses jobs except the plan artifact: no job outputs, no `needs.*.outputs`, no
  `PDR_ACCOUNT_ID`;
- the run role is the only job with `PDR_STATE_BUCKET`.

Needs PyYAML (the `adapters` CI job and tools/requirements-dev.txt's environment).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / "infra/github/validation/campaign.yml"
SHA = re.compile(r"@[0-9a-f]{40}$")
ALLOWED_USES = ("actions/checkout@", "actions/setup-python@", "actions/upload-artifact@",
                "actions/download-artifact@", "aws-actions/configure-aws-credentials@")
JOBS = {  # job -> (responsibility in github_environments, secret, --role)
    "a1b-deploy": ("deploy", "PDR_DEPLOY_ROLE_ARN", "deploy"),
    "a1b-cleanup": ("cleanup", "PDR_CLEANUP_ROLE_ARN", "cleanup"),
    "a1b-run": ("run", "PDR_RUN_ROLE_ARN", "run"),
    "a1b-audit": ("audit", "PDR_AUDIT_ROLE_ARN", "audit"),
}
# The credentials step's inputs, exactly: nothing that re-enables retries (retry-max-attempts,
# special-characters-workaround), reuses credentials, skips OIDC or changes the endpoint.
CRED_INPUTS = {"role-to-assume", "aws-region", "mask-aws-account-id", "role-duration-seconds", "disable-retry",
               "role-session-name"}
ORDER = ["plan", "a1b-deploy", "a1b-cleanup", "a1b-run", "a1b-audit"]
MAIN_ONLY = "github.ref == 'refs/heads/main'"
INSTALL = ("python -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps "
           "-r tools/requirements-aws.txt")
ALLOWED_RUN = [re.compile(p) for p in (
    r'^\[ "\$CONFIRM" = "A1b" \] \|\| \{ echo "type A1b to confirm"; exit 2; \}$',
    r'^\[ "\$GITHUB_REF" = "refs/heads/main" \] \|\| \{ echo "main only"; exit 2; \}$',
    (r'^case "\$GITHUB_WORKFLOW_REF" in \*/\.github/workflows/campaign\.yml@refs/heads/main\) ;; '
     r'\*\) echo "unexpected workflow file"; exit 2 ;; esac$'),
    "^" + re.escape(INSTALL) + "$",
    r"^python tools/validation/a1b_roles\.py plan --out out/a1b/plan\.json$",
    (r"^python tools/validation/a1b_roles\.py role --role (deploy|cleanup|run|audit) --plan out/a1b/plan\.json "
     r"--out raw/a1b-(deploy|cleanup|run|audit)\.json$"),
    r"^mkdir -p publish$",
    r"^cp raw/a1b-(deploy|cleanup|run|audit)\.json publish/ 2>/dev/null \|\| true$",
    r"^python tools/security/sanitize\.py publish --report publish/sanitize\.json$",
)]
ALWAYS_FORBIDDEN = re.compile(
    r"terraform|campaign\.py|cleanup\.py|reconcile\.py|simulate\.py|breakglass|watchdog|pdr-step|smart_keys|"
    r"docker|\becr\b|publish\.yml|PDR_PUBLISH|aws-publish|PDR_ACCOUNT_ID|workflow_call|"
    r"\baws\s+(s3|s3api|ecs|ecr|sts|iam|events|scheduler|states|lambda|cloudformation)\b|"
    r"\bmake\s|curl\s|wget\s", re.IGNORECASE)


def trusted_environments() -> dict[str, str]:
    text = (ROOT / "infra/terraform/modules/iam-guardrails/variables.tf").read_text()
    block = text[text.index('variable "github_environments"'):]
    block = block[block.index("default = {"):block.index("}", block.index("default = {"))]
    return dict(re.findall(r'(\w+)\s*=\s*"([^"]+)"', block))


def run_lines(step: dict) -> list[str]:
    return [ln.strip() for ln in str(step.get("run", "")).splitlines() if ln.strip()]


def findings(text: str) -> list[str]:
    out: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        code = line.split(" #", 1)[0] if not line.lstrip().startswith("#") else ""
        if ALWAYS_FORBIDDEN.search(code):
            out.append(f"line {n}: forbidden in the validation-only workflow: {ALWAYS_FORBIDDEN.search(code).group(0)}")
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return out + [f"not YAML: {exc.__class__.__name__}"]
    if not isinstance(doc, dict):
        return out + ["not a workflow"]
    on = doc.get("on", doc.get(True))
    if not isinstance(on, dict) or set(on) != {"workflow_dispatch"}:
        out.append("triggers: only workflow_dispatch is allowed")
    inputs = ((on or {}).get("workflow_dispatch") or {}).get("inputs") or {} if isinstance(on, dict) else {}
    if set(inputs) != {"confirm"}:
        out.append(f"inputs: exactly one input, confirm (found {sorted(inputs)})")
    for name, spec in inputs.items():
        if not isinstance(spec, dict) or spec.get("type", "string") != "string" or "options" in spec or "default" in spec:
            out.append(f"input {name}: free text with no default and no options")
    if doc.get("permissions") != {"contents": "read"}:
        out.append("workflow permissions: contents: read only")
    for key in ("outputs",):
        if key in doc:
            out.append(f"top level: {key} is not allowed")
    jobs = doc.get("jobs") or {}
    if list(jobs) != ORDER:
        out.append(f"jobs: exactly {ORDER} in this order (found {list(jobs)})")
    envs = trusted_environments()
    for i, (name, job) in enumerate(jobs.items()):
        if not isinstance(job, dict):
            out.append(f"{name}: not a job")
            continue
        if job.get("if") != MAIN_ONLY:
            out.append(f"{name}: if must be exactly {MAIN_ONLY!r}")
        if "outputs" in job:
            out.append(f"{name}: job outputs are not allowed (nothing crosses jobs but the plan)")
        if "uses" in job or "strategy" in job or "services" in job or "container" in job:
            out.append(f"{name}: reusable workflows, matrices, services and containers are not allowed")
        want_needs = ORDER[:i] if i > 0 else None
        needs = job.get("needs")
        needs = [needs] if isinstance(needs, str) else needs
        if name != "plan" and needs != want_needs:
            out.append(f"{name}: needs must be {want_needs}")
        perms = job.get("permissions") or {}
        steps = job.get("steps") or []
        uses = [s.get("uses", "") for s in steps]
        for u in uses:
            if u and (not u.startswith(ALLOWED_USES) or not SHA.search(u)):
                out.append(f"{name}: action not allowed or not pinned by SHA: {u}")
        for s in steps:
            for ln in run_lines(s):
                if not any(rx.match(ln) for rx in ALLOWED_RUN):
                    out.append(f"{name}: command not allowed: {ln[:80]}")
        text_job = yaml.safe_dump(job)
        if "needs." in text_job and ".outputs" in text_job:
            out.append(f"{name}: needs.*.outputs is not allowed")
        if name == "plan":
            if perms != {"contents": "read"} or "environment" in job:
                out.append("plan: contents: read only, no environment")
            if any("configure-aws-credentials" in u for u in uses):
                out.append("plan: no AWS credentials")
            continue
        if name not in JOBS:
            continue
        resp, secret, role = JOBS[name]
        if job.get("environment") != envs.get(resp):
            out.append(f"{name}: environment must be {envs.get(resp)!r}")
        if perms != {"contents": "read", "id-token": "write"}:
            out.append(f"{name}: permissions must be contents: read and id-token: write")
        cred = [i for i, s in enumerate(steps) if "configure-aws-credentials" in s.get("uses", "")]
        if len(cred) != 1:
            out.append(f"{name}: exactly one credentials step")
            continue
        w = steps[cred[0]].get("with") or {}
        if w.get("role-to-assume") != f"${{{{ secrets.{secret} }}}}":
            out.append(f"{name}: role-to-assume must be secrets.{secret}")
        if w.get("role-duration-seconds") != 900 or w.get("mask-aws-account-id") is not True:
            out.append(f"{name}: 900-second session with the account masked")
        if w.get("disable-retry") is not True:
            out.append(f"{name}: disable-retry: true (one token request, one assume-role attempt)")
        if set(w) != CRED_INPUTS:
            out.append(f"{name}: credentials inputs must be exactly {sorted(CRED_INPUTS)} (found {sorted(w)})")
        if w.get("aws-region") != "us-east-1":
            out.append(f"{name}: us-east-1 only")
        install = [i for i, s in enumerate(steps) if INSTALL in run_lines(s)]
        if not install or install[0] > cred[0]:
            out.append(f"{name}: the hash-pinned install must come before the credentials")
        script = [s for s in steps if any("a1b_roles.py role" in ln for ln in run_lines(s))]
        if len(script) != 1 or f"--role {role} " not in run_lines(script[0])[0]:
            out.append(f"{name}: exactly one a1b_roles.py step, with --role {role}")
        else:
            env = script[0].get("env") or {}
            want = {"PDR_ROLE_ARN": f"${{{{ secrets.{secret} }}}}"}
            if role == "run":
                want["STATE_BUCKET"] = "${{ secrets.PDR_STATE_BUCKET }}"
            if env != want:
                out.append(f"{name}: the script's env must be exactly {sorted(want)}")
        secrets_used = set(re.findall(r"secrets\.([A-Z_]+)", text_job))
        want_secrets = {secret} | ({"PDR_STATE_BUCKET"} if role == "run" else set())
        if secrets_used != want_secrets:
            out.append(f"{name}: secrets must be exactly {sorted(want_secrets)} (found {sorted(secrets_used)})")
        uploads = [s for s in steps if "upload-artifact" in s.get("uses", "")]
        sanitize = [i for i, s in enumerate(steps) if any("sanitize.py" in ln for ln in run_lines(s))]
        if not uploads or not sanitize or any((u.get("with") or {}).get("path") != "publish/" for u in uploads) \
                or sanitize[0] > steps.index(uploads[0]):
            out.append(f"{name}: upload only publish/, after the sanitization")
    return out


def main(argv: list[str]) -> int:
    path = Path(argv[0]) if argv else WORKFLOW
    found = findings(path.read_text())
    for f in found:
        print(f"{path.name}: {f}")
    print(f"{path.name}: {len(found)} finding(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
