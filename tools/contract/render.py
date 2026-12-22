#!/usr/bin/env python3
"""What Terraform gives a C1 task, rendered offline: the input of the local contract run (R-1).

The campaign root is applied by `terraform test` with mocked providers (no credentials, no AWS
call), with the smoke profile and the variables the campaign controller builds, and the resulting
state is read: ECS task definitions, state machine definitions, IAM policies, bucket and database
names, secret ARNs. Only identifiers AWS would generate are placeholders (OVERRIDES below).
Nothing a task receives is written here by hand: a variable missing from this rendering is
missing on AWS.

    tools/terraform/install.sh && python tools/contract/render.py --out DIR/contract.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.checks import iam_render
from tools.lifecycle import campaign as K
from tools.lifecycle import image_digests

ACCOUNT, REGION = "111111111111", "us-east-1"  # placeholder account (ADR 0009)
DEPLOYMENT, EXPERIMENT = "smoke-00000000-r1r1", "r1"
PREFIX = K.name_prefix("smoke", EXPERIMENT)
WANTED = {"aws_ecs_task_definition", "aws_sfn_state_machine", "aws_iam_role_policy", "aws_s3_bucket",
          "aws_db_instance", "aws_secretsmanager_secret", "aws_ecs_cluster"}


def _arn(service: str, rest: str) -> str:
    return f"arn:aws:{service}:{REGION}:{ACCOUNT}:{rest}"


def overrides(smart: dict) -> dict[str, dict]:
    """Address -> the attributes AWS generates (names, ARNs, endpoints), as AWS forms them."""
    out = {}
    for key, short in (("input", "in"), ("lakehouse", "lake"), ("evidence", "ev")):
        name = f"{PREFIX}-{short}-r1"
        out[f'module.s3.aws_s3_bucket.this["{key}"]'] = {"id": name, "bucket": name, "arn": f"arn:aws:s3:::{name}"}
    for db in ("legacy", "catalog"):
        out[f'module.rds.aws_db_instance.this["{db}"]'] = {
            "address": f"{PREFIX}-{db}.r1.{REGION}.rds.amazonaws.com",
            "master_user_secret": [{"secret_arn": _arn("secretsmanager", f"secret:rds!db-r1-{db}"),
                                    "secret_status": "active", "kms_key_id": "r1"}]}
    for name in smart["secrets"]:
        out[f'module.smart_keys.aws_secretsmanager_secret.this["{name}"]'] = {
            "arn": _arn("secretsmanager", f"secret:{PREFIX}/smart/{name}-r1r1r1")}
    for family in ("pipeline", *(f for f in smart["families"] if f != "api")):
        out[f'module.ecs.aws_ecs_task_definition.this["{family}"]'] = {
            "arn": _arn("ecs", f"task-definition/{PREFIX}-{family}:1")}
    out["module.ecs.aws_ecs_cluster.this"] = {"arn": _arn("ecs", f"cluster/{PREFIX}")}
    return out


def test_file(smart: dict) -> str:
    # Attributes checked by the provider's own validation need a well-formed value everywhere else.
    defaults = {t: _arn(s, "placeholder") for t, s in (
        ("aws_iam_role", "iam"), ("aws_cloudwatch_log_group", "logs"), ("aws_sns_topic", "sns"),
        ("aws_sfn_state_machine", "states"))}
    hcl = ['mock_provider "aws" {',
           '  override_data {\n    target = data.aws_region.current\n    values = { region = "us-east-1" }\n  }',
           f'  override_data {{\n    target = data.aws_caller_identity.current\n    values = {{ account_id = "{ACCOUNT}" }}\n  }}',
           "  mock_data \"aws_iam_policy_document\" {\n    defaults = { json = \"{}\" }\n  }",
           *(f'  mock_resource "{t}" {{\n    defaults = {{ arn = "{a}" }}\n  }}' for t, a in defaults.items()),
           "}", 'mock_provider "aws" {\n  alias = "untagged"\n}']
    for target, values in overrides(smart).items():
        hcl.append(f"override_resource {{\n  target = {target}\n  values = {json.dumps(values)}\n}}")
    hcl.append('run "render" {\n  command = apply\n}')
    return "\n".join(hcl) + "\n"


def walk(module: dict):
    yield from module.get("resources", [])
    for child in module.get("child_modules", []):
        yield from walk(child)


def render() -> dict:
    smart = json.loads((ROOT / "infra/smart-keys.json").read_text())
    expires = dt.datetime.now(dt.UTC) + dt.timedelta(hours=5)
    # the persistent registry, as the deploy passes it (A-81); the digest is a placeholder
    images, repositories = image_digests.resolve(
        {"images": {"pipeline": {"repository": "pdr-images/pipeline", "digest": "sha256:" + "0" * 64}}}, ACCOUNT)
    tfvars = K.build_tfvars(K.SPECS["C1-smoke"], DEPLOYMENT, EXPERIMENT, ACCOUNT, "v0.8.0-rc.1", expires,
                            images, "owner", repositories)
    env = {**os.environ, "TF_IN_AUTOMATION": "1", "CHECKPOINT_DISABLE": "1",
           "TF_PLUGIN_CACHE_DIR": os.environ.get("TF_PLUGIN_CACHE_DIR", str(ROOT / ".tools/plugin-cache"))}
    for name in [k for k in env if k.startswith("AWS_")]:
        del env[name]  # never needed: every provider is mocked
    with tempfile.TemporaryDirectory(prefix="pdr-contract-") as tmp:
        infra = Path(tmp) / "infra"
        shutil.copytree(ROOT / "infra", infra, ignore=shutil.ignore_patterns(".terraform", "tests"))
        if (ROOT / "lifecycle").is_dir():
            shutil.copytree(ROOT / "lifecycle", Path(tmp) / "lifecycle", ignore=shutil.ignore_patterns("__pycache__"))
        root = infra / "terraform/roots/campaign"
        (root / "tests").mkdir()
        (root / "tests/render.tftest.hcl").write_text(test_file(smart))
        (Path(tmp) / "vars.tfvars.json").write_text(json.dumps(tfvars))
        tf = iam_render.terraform()
        subprocess.run([tf, f"-chdir={root}", "init", "-backend=false", "-input=false", "-no-color"],
                       env=env, check=True, capture_output=True, text=True)
        r = subprocess.run([tf, f"-chdir={root}", "test", "-json", "-verbose", f"-var-file={tmp}/vars.tfvars.json"],
                           env=env, capture_output=True, text=True)
    events = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    state = next((e["test_state"] for e in events if e.get("type") == "test_state"), None)
    if r.returncode or state is None:
        diags = [e["diagnostic"] for e in events if e.get("type") == "diagnostic"]
        raise SystemExit("terraform test failed:\n" + "\n".join(
            f"{d['summary']}: {d.get('detail', '')}" for d in diags[:8]) + r.stderr[-2000:])
    values = state.get("values") or state
    found: dict[str, dict] = {}
    for res in walk(values["root_module"]):
        if res.get("mode", "managed") == "managed" and res["type"] in WANTED:
            found.setdefault(res["type"], {})[str(res.get("index", ""))] = res["values"]
    return contract(found, smart)


def contract(found: dict, smart: dict) -> dict:
    tasks = {k: {f: v[f] for f in ("family", "arn", "cpu", "memory", "task_role_arn", "execution_role_arn", "volume",
                                   "runtime_platform", "ephemeral_storage")}
             | {"containers": json.loads(v["container_definitions"])} for k, v in found["aws_ecs_task_definition"].items()}
    return {
        "schema": "pdr-task-contract/1", "source": "terraform test, mocked providers, smoke profile",
        "deployment_id": DEPLOYMENT, "name_prefix": PREFIX, "region": REGION, "account": ACCOUNT,
        "tasks": tasks,
        "machines": {k: json.loads(v["definition"]) for k, v in found["aws_sfn_state_machine"].items()},
        "policies": {k: json.loads(v["policy"]) for k, v in found["aws_iam_role_policy"].items()},
        "buckets": {k: v["bucket"] for k, v in found["aws_s3_bucket"].items()},
        "databases": {k: {"address": v["address"], "name": v["db_name"], "username": v["username"],
                          "secret_arn": v["master_user_secret"][0]["secret_arn"]}
                      for k, v in found["aws_db_instance"].items()},
        "smart_secrets": {k: v["arn"] for k, v in found["aws_secretsmanager_secret"].items()},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    doc = render()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(f"{args.out}: {len(doc['tasks'])} task definitions, {len(doc['machines'])} state machines, "
          f"{len(doc['policies'])} role policies")
    return 0


if __name__ == "__main__":
    sys.exit(main())
