#!/usr/bin/env python3
"""What each step of the C1 workload needs, against what Terraform gives it (no container, no AWS call).

NEEDS is written from the code each step runs; the other side is the rendered contract
(render.py). A variable, secret, bucket permission or role the infrastructure does not provide is
reported by step, before any image is built. Every campaign role carries the permissions boundary
of the guardrails root, so a permission counts only when the role's policy and the boundary both
allow it (0.8-95). Run by tools/terraform/check.sh.

    python tools/contract/requirements.py [--contract FILE] [--markdown]
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters"))

from pdr_adapters import artifacts, inputs

from tools.checks import iam_eval, iam_render
from tools.lifecycle import campaign as K

LEGACY = {f"LEGACY_PG_{k}" for k in ("HOST", "DBNAME", "SSLMODE", "USER", "PASSWORD")}
CATALOG = {f"LAKEHOUSE_CATALOG_{k}" for k in ("HOST", "DBNAME", "SSLMODE", "USER", "PASSWORD")}
LAKE = CATALOG | {"LAKEHOUSE_DATA_PATH"}
# step -> variables (the external inputs and the artifacts between tasks are added from the adapters'
# own tables), and what it does to the lakehouse bucket.
NEEDS = {
    "seed": (LEGACY, ""), "pbm": (LEGACY, ""), "synthea": (set(), ""),
    "cdc-sync": (LEGACY | LAKE, "rw"), "load-fhir": (LAKE, "rw"), "load-pbm": (LAKE, "rw"),
    "load-terminology": (LAKE, "rw"), "views-check": (set(), ""),
    "dbt-build": (LAKE | {"DBT_TARGET"}, "rw"), "dbt-coverage": (LAKE | {"DBT_TARGET"}, "r"),
    "fhir-clients": (LAKE | {"PDR_SMART_KEYS", "PDR_SMART_SECRETS"}, "r"),
}


# Calls a state makes itself (no task): resource -> (action, parameter that holds the ARN).
STATE_CALLS = {"aws-sdk:sfn:listExecutions": ("states:ListExecutions", "StateMachineArn"),
               "lambda:invoke": ("lambda:InvokeFunction", "FunctionName")}


def boundary() -> dict:
    return json.loads(iam_render.SNAPSHOT.read_text())["boundary"]


def allowed(contract: dict, role: str, action: str, arn: str, ctx: dict | None = None) -> bool:
    ctx = {"aws:RequestedRegion": contract["region"], **(ctx or {})}
    return all(iam_eval.evaluate([p], action, arn, ctx).result == iam_eval.ALLOW
               for p in (contract["policies"][role], contract.get("boundary") or boundary()))


def call_problems(c: dict) -> list[tuple[str, str, str]]:
    """(state machine, state, problem) for the calls the state machines make themselves."""
    out = []
    for machine, definition in sorted(c["machines"].items()):
        for name, state in definition["States"].items():
            resource = str(state.get("Resource", "")).split(":::", 1)[-1]
            if state["Type"] in ("Parallel", "Map"):
                out.append((machine, name, "nested states are not covered by this check"))
            if state["Type"] != "Task" or resource == "ecs:runTask.sync":
                continue
            if resource not in STATE_CALLS:
                out.append((machine, name, f"no entry in STATE_CALLS for {resource}"))
                continue
            action, parameter = STATE_CALLS[resource]
            arn = state["Parameters"].get(parameter)
            if state["Parameters"].get(f"{parameter}.$") == "$$.StateMachine.Id":  # the run's own machine
                arn = f"arn:aws:states:{c['region']}:{c['account']}:stateMachine:{c['name_prefix']}-{machine}"
            if not arn:
                out.append((machine, name, f"{parameter} is not known before the run"))
            elif not allowed(c, "states", action, arn):
                out.append((machine, name, f"the states role may not {action} (policy and boundary)"))
    return out


def ceiling_problems(c: dict) -> list[tuple[str, str, str]]:
    """What a campaign role's own policy grants and the boundary refuses: a grant without effect."""
    out = []
    for role, policy in sorted(c["policies"].items()):
        for st in policy["Statement"]:
            if st["Effect"] != "Allow":
                continue
            ctx = {k: v for block in st.get("Condition", {}).values() for k, v in block.items()}
            for action in iam_eval._list(st["Action"]):
                out += [(role, st.get("Sid", "?"), f"the boundary refuses {action} on {arn}")
                        for arn in iam_eval._list(st["Resource"]) if not allowed(c, role, action, arn.replace("*", "x"), ctx)]
    return out


def step_problems(c: dict, state: dict) -> tuple[str, str, list[str], list[str]]:
    """(step, family, what it needs, what is missing) for one ecs:runTask state."""
    params = state["Parameters"]
    override = params["Overrides"]["ContainerOverrides"][0]
    step = override["Command"][0]
    family = next((f for f, t in c["tasks"].items() if t["arn"] == params["TaskDefinition"]), None)
    if family is None or step not in NEEDS:
        return step, family or "?", [], [f"no task definition or no entry in NEEDS for {step}"]
    task, role = c["tasks"][family], f"task-{family}"
    missing = []
    container = next((x for x in task["containers"] if x["name"] == override["Name"]), None)
    if container is None:
        return step, family, [], [f"no container {override['Name']}"]
    env = {e["name"]: e["value"] for e in container.get("environment", [])}
    secret = {s["name"]: s["valueFrom"] for s in container.get("secrets", [])}
    variables, lake = NEEDS[step]
    variables = set(variables)
    objects = []  # (action, S3 location)
    if step in inputs.STEP_INPUTS:
        variables.add("PDR_INPUTS")
        objects.append(("s3:GetObject", env.get("PDR_INPUTS")))
    if step in artifacts.PRODUCES or step in artifacts.CONSUMES:
        variables.add("PDR_ARTIFACTS")
        objects.append(("s3:PutObject" if step in artifacts.PRODUCES else "s3:GetObject", env.get("PDR_ARTIFACTS")))
    if lake:
        objects += [(a, env.get("LAKEHOUSE_DATA_PATH")) for a, m in (("s3:GetObject", "r"), ("s3:PutObject", "w")) if m in lake]
    missing += [f"variable {v} not set" for v in sorted(variables - set(env) - set(secret))]
    missing += [f"{role} may not {a} on {loc}" for a, loc in objects
                if loc and not allowed(c, role, a, "arn:aws:s3:::" + loc.removeprefix("s3://").rstrip("/") + "/x")]
    execution = "execution" if task["execution_role_arn"].endswith("-task-exec") else f"exec-{family}"
    missing += [f"{execution} may not read the secret of {n}" for n, ref in sorted(secret.items())
                if not allowed(c, execution, "secretsmanager:GetSecretValue", ":".join(ref.split(":")[:7]))]
    if step == "fhir-clients":
        missing += [f"{role} may not store {n}" for n, arn in json.loads(env.get("PDR_SMART_SECRETS", "{}")).items()
                    if not allowed(c, role, "secretsmanager:PutSecretValue", arn)]
    cluster = {"ecs:cluster": params["Cluster"]}
    if not allowed(c, "states", "ecs:RunTask", task["arn"], cluster):
        missing.append("the states role may not run this task definition")
    missing += [f"the states role may not pass {r.rsplit('/', 1)[-1]}" for r in (task["task_role_arn"], task["execution_role_arn"])
                if not allowed(c, "states", "iam:PassRole", r, {"iam:PassedToService": "ecs-tasks.amazonaws.com"})]
    if not container["readonlyRootFilesystem"] or "/scratch" not in [m["containerPath"] for m in container["mountPoints"]]:
        missing.append("not the read-only root with a /scratch volume the image is tested with")
    return step, family, sorted(variables) + [f"{a} {loc}" for a, loc in objects], missing


def check(contract: dict) -> list[tuple[str, str, str, list[str], list[str]]]:
    rows = []
    for machine, _ in K.SPECS["C1-smoke"].workload:
        if machine not in contract["machines"]:
            rows.append((machine, "", "", [], ["state machine not deployed"]))
            continue
        rows += [(machine, *step_problems(contract, s)) for s in contract["machines"][machine]["States"].values()
                 if str(s.get("Resource", "")).endswith("ecs:runTask.sync")]
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--contract", type=Path, help="a rendered contract; default: render it now")
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args(argv)
    if args.contract:
        contract = json.loads(args.contract.read_text())
    else:
        from tools.contract import render
        with tempfile.TemporaryDirectory() as tmp:
            render.main(["--out", f"{tmp}/contract.json"])
            contract = json.loads(Path(tmp, "contract.json").read_text())
    rows = check(contract)
    bad = [(m, s, p) for m, s, _, _, missing in rows for p in missing] + call_problems(contract) + ceiling_problems(contract)
    if args.markdown:
        print("| State machine | Step | Family | Needs | Delivered |\n|---|---|---|---|---|")
        for m, s, f, needs, missing in rows:
            print(f"| {m} | {s} | {f} | {', '.join(needs) or 'nothing'} | {'; '.join(missing) or 'all'} |")
    for m, s, p in bad:
        print(f"MISSING {m}/{s}: {p}", file=sys.stderr)
    print(f"{len(rows)} steps, {len(bad)} missing", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
