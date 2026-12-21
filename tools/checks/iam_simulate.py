#!/usr/bin/env python3
"""The authenticated counterpart of the IAM matrix (ADR 0014): IAM's own policy simulator on the
applied GitHub roles, read only.

The offline matrix (tools/checks/iam_matrix.py) evaluates the rendered policies with a reviewed
evaluator; it cannot prove what IAM decides. After the guardrails apply, the owner runs this from
an administrative profile: every row of the matrix that is asserted (allow or deny) becomes one
`iam:SimulatePrincipalPolicy` call on the real role, with the row's action, resource and context
keys, and IAM's decision is compared with the row's expectation.

    python tools/checks/iam_simulate.py --profile NAME --out FILE [--only-c1] [--role ROLE]

Read only: `sts:GetCallerIdentity` and `iam:SimulatePrincipalPolicy` (the AWS CLI). The account ID
replaces the matrix placeholder only in memory; the output names roles by their key (deploy,
cleanup, ...) and resources by the matrix's resource keys, never an ARN, and goes through the same
patterns as tools/security/sanitize.py before it is written.

Limits, stated in the output: the simulator evaluates identity policies, permissions boundaries
and the context given; it does not evaluate service control policies outside the account's
organization settings, resource-based policies unless given, or a service's own checks (for
example the service-linked role a service needs). Exit 0 only when every asserted row matches.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.checks import iam_matrix as M
from tools.security import patterns

DECISIONS = {"allowed": "allow", "explicitDeny": "explicit-deny", "implicitDeny": "implicit-deny"}


# IAM throttles the simulator (D-101: parallel runs, one per role, got 17 Throttling errors). A
# throttled call is retried with growing waits; any other error, or a throttle that lasts, stays an
# error (a mismatch), never a pass. Run the replay as one sequential process.
THROTTLE_WAITS_S = (1, 2, 4, 8, 16, 30)
SLEEP = time.sleep


def aws(profile: str, *args: str) -> dict:
    for wait in (*THROTTLE_WAITS_S, None):
        out = subprocess.run(["aws", *args, "--profile", profile, "--output", "json"], capture_output=True, text=True)
        if out.returncode == 0:
            return json.loads(out.stdout or "{}")
        # the CLI's message may carry an ARN: only the error code leaves this function
        code = next((w.strip("()") for w in out.stderr.split() if w.startswith("(") and w.endswith(")")), "error")
        if code != "Throttling" or wait is None:
            raise RuntimeError(f"aws {args[0]} {args[1]}: {code}")
        SLEEP(wait)
    raise AssertionError("unreachable")


def out_problem(path: Path) -> str | None:
    """--out is the report FILE; checked before any AWS call (D-101: a folder given as --out lost a
    complete run when the report could not be written)."""
    if path.is_dir():
        return f"--out {path} is a folder: give the report file, e.g. {path}/simulate.json"
    if not path.parent.is_dir():
        return f"--out {path}: the folder {path.parent} does not exist"
    try:
        with path.open("a"):
            pass
    except OSError as exc:
        return f"--out {path} is not writable: {exc.strerror}"
    return None


def context_entries(ctx: dict, account: str | None = None) -> list[dict]:
    """The row's context; ARN values (the permissions boundary, for one) get the real account, as the
    resources do: with the placeholder account a condition such as iam:PermissionsBoundary never
    matches and an allowed call reads as a deny (iam:CreateRole, run on 2d31add)."""
    entries = []
    for k, v in sorted(ctx.items()):
        if k == "aws:PrincipalArn":
            continue  # the simulator sets the principal itself
        many = isinstance(v, list)
        kind = "boolean" if isinstance(v, bool) else "string"
        values = [str(x).lower() if isinstance(x, bool) else str(x) for x in (v if many else [v])]
        if account:
            values = [x.replace(M.A, account) for x in values]
        entries.append({"ContextKeyName": k, "ContextKeyValues": values,
                        "ContextKeyType": f"{kind}List" if many else kind})
    return entries


def simulate(rows: list, account: str, call) -> list[dict]:
    """One simulator call per asserted row; `call(role_arn, action, resource_arn, entries)` returns
    the simulator's EvalDecision string."""
    out = []
    for r in rows:
        if r.expected not in ("allow", "deny"):
            continue
        role_arn = M.ROLE_ARN.format(role=r.role).replace(M.A, account)
        resource = M.ARN[r.resource].replace(M.A, account)
        try:
            raw = call(role_arn, r.action, resource, context_entries(r.ctx, account))
            got = DECISIONS.get(raw, raw)
        except RuntimeError as exc:
            got = f"error: {exc}"
        ok = (got == "allow") if r.expected == "allow" else got in ("explicit-deny", "implicit-deny")
        out.append({"path": r.path, "action": r.action, "role": r.role, "resource": r.resource,
                    "expected": r.expected, "offline": r.decision, "iam": got, "ok": ok, "basis": r.basis})
    return out


def sanitized(text: str) -> str:
    for name, rx in patterns.DETECT.items():
        if rx.search(text):
            raise SystemExit(f"refused to write the result: it matches the pattern '{name}'")
    return text


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only-c1", action="store_true")
    ap.add_argument("--role", choices=("deploy", "cleanup", "audit", "run", "publish"))
    a = ap.parse_args(argv)
    problem = out_problem(a.out)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    rows = [r for r in M.all_rows() if (r.c1 or not a.only_c1) and (a.role is None or r.role == a.role)]
    account = aws(a.profile, "sts", "get-caller-identity")["Account"]

    def call(role_arn, action, resource, entries):
        args = ["iam", "simulate-principal-policy", "--policy-source-arn", role_arn, "--action-names", action,
                "--resource-arns", resource]
        if entries:
            args += ["--context-entries", json.dumps(entries)]
        res = aws(a.profile, *args)["EvaluationResults"]
        return res[0]["EvalDecision"]
    results = simulate(rows, account, call)
    bad = [r for r in results if not r["ok"]]
    doc = {"tool": "tools/checks/iam_simulate.py", "rows": len(results), "mismatches": len(bad),
           "limits": "IAM policy simulator: identity policies, boundaries and the given context only",
           "results": results}
    a.out.write_text(sanitized(json.dumps(doc, indent=2) + "\n"))
    for r in bad:
        print(f"MISMATCH {r['path']}: {r['action']} as {r['role']} on {r['resource']}: expected {r['expected']}, IAM {r['iam']}")
    print(f"{len(results)} rows simulated, {len(bad)} mismatches")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
