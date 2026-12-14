#!/usr/bin/env python3
"""Render the IAM guardrail policies offline into a reviewed snapshot (ADR 0014 D2).

The policies of modules/iam-guardrails are rendered by `terraform test` with a mocked provider
and the placeholder account (no credentials, no AWS call), then written, sorted, to
infra/terraform/modules/iam-guardrails/rendered-policies.json. tests/test_iam_matrix.py
evaluates that snapshot against every AWS call of the lifecycle code and every resource type of
the campaign root; `--check` (run by tools/terraform/check.sh) fails when the snapshot no longer
matches the module, so a policy change and its matrix are reviewed together.

    tools/terraform/install.sh && python tools/checks/iam_render.py [--check]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "infra/terraform/modules/iam-guardrails"
SNAPSHOT = MODULE / "rendered-policies.json"
ACCOUNT = "111111111111"  # placeholder (ADR 0009); never a real account
PROTECTED_VPC = "vpc-00000000000000000"

DUMP_TEST = """mock_provider "aws" {}
variables {
  account_id        = "@ACCOUNT@"
  protected_vpc_ids = ["@VPC@"]
}
run "render" {
  command = plan
  assert {
    condition     = length(aws_iam_role_policy.github) < 0
    error_message = "PDRDUMP${jsonencode({
      roles     = { for k, p in aws_iam_role_policy.github : k => jsondecode(p.policy) }
      shared    = { guardrails = jsondecode(aws_iam_policy.github_guardrails.policy), network = jsondecode(aws_iam_policy.github_network_guardrails.policy) }
      deploy_only = { tag_control = jsondecode(aws_iam_policy.deploy_tag_control.policy) }
      boundary  = jsondecode(aws_iam_policy.boundary.policy)
      watchdog  = jsondecode(aws_iam_role_policy.watchdog.policy)
      roles_with_boundary = [for k, r in aws_iam_role.github : k if r.permissions_boundary != null]
    })}PDRENDDUMP"
  }
}
""".replace("@ACCOUNT@", ACCOUNT).replace("@VPC@", PROTECTED_VPC)


def terraform() -> str:
    local = ROOT / ".tools/bin/terraform"
    found = str(local) if local.exists() else shutil.which("terraform")
    if not found:
        sys.exit("terraform not found: run tools/terraform/install.sh")
    return found


def render() -> dict:
    if any(k.startswith("AWS_") and k not in ("AWS_DEFAULT_REGION", "AWS_REGION") for k in os.environ):
        sys.exit("refusing to run with AWS credentials or profiles in the environment (offline only)")
    tf = terraform()
    env = {**os.environ, "TF_PLUGIN_CACHE_DIR": os.environ.get("TF_PLUGIN_CACHE_DIR", str(ROOT / ".tools/plugin-cache")),
           "TF_IN_AUTOMATION": "1", "CHECKPOINT_DISABLE": "1"}
    with tempfile.TemporaryDirectory() as tmp:
        mod = Path(tmp) / "m"
        shutil.copytree(MODULE, mod, ignore=shutil.ignore_patterns(".terraform", "tests", "rendered-policies.json"))
        (mod / "tests").mkdir()
        (mod / "tests/render.tftest.hcl").write_text(DUMP_TEST)
        subprocess.run([tf, f"-chdir={mod}", "init", "-backend=false", "-input=false", "-no-color"],
                       env=env, check=True, capture_output=True)
        r = subprocess.run([tf, f"-chdir={mod}", "test", "-json", "-no-color"], env=env, capture_output=True, text=True)
    for line in r.stdout.splitlines():
        try:
            diag = json.loads(line).get("diagnostic") or {}
        except json.JSONDecodeError:
            continue
        m = re.search(r"PDRDUMP(.*)PDRENDDUMP", diag.get("detail", "") + diag.get("summary", ""), re.DOTALL)
        if m:
            return json.loads(m.group(1))
    sys.exit("could not render the policies:\n" + r.stdout[-3000:] + r.stderr[-3000:])


def dumps(doc: dict) -> str:
    return json.dumps(doc, indent=1, sort_keys=True) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="fail if the snapshot differs from the module")
    a = ap.parse_args()
    doc = {"note": "Rendered offline by tools/checks/iam_render.py with the placeholder account; do not edit.",
           "account": ACCOUNT, **render()}
    text = dumps(doc)
    if a.check:
        if not SNAPSHOT.exists() or SNAPSHOT.read_text() != text:
            print(f"{SNAPSHOT.relative_to(ROOT)} is stale: run python tools/checks/iam_render.py", file=sys.stderr)
            return 1
        print("rendered IAM policies match the snapshot")
        return 0
    SNAPSHOT.write_text(text)
    print(f"wrote {SNAPSHOT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
