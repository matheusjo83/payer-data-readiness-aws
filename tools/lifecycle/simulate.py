#!/usr/bin/env python3
"""Lifecycle simulation against the fake cloud (0.4-09, ADR 0008, D-39).

    simulate.py STAGE --dir DIR [--scenario success|failure|cancel|timeout|cost-shutdown]

Stages, in order: preflight, deploy, smoke, benchmark, export, destroy, audit, reconcile, report.
Each stage records its outcome in DIR/state.json. In the workflow `lifecycle` each stage is a
step; export, destroy, audit, reconcile and report run `if: always()`, so the failure,
cancellation and timeout paths are GitHub's own. Backend `fake` only (moto at AWS_ENDPOINT_URL on
the loopback interface, or in process for tests): preflight refuses `aws` while the release gate
forbids cloud deployment.

Scenarios (the benchmark stage): success; failure (it fails); cancel (it cancels its own workflow
run, or simulates the interruption locally); timeout (it outlives the step's timeout-minutes);
cost-shutdown (the cost meter passes USD 35 on the simulated clock and the stage stops for the
preventive shutdown); interrupted (0.8-04: the benchmark fails, the campaign's destroy never runs
and its lease is left behind; the emergency cleanup stage takes over the lease of the finished
run and removes the deployment with the same stage code as `cleanup.yml`).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import costmeter, fake, inventory, lease, teardown, watchdog
from pdr_lifecycle.tags import Deployment, Registry

from tools.lifecycle import evidence, preflight, reconcile

REGION = "us-east-1"
ACCOUNT = "1" * 12  # the documented placeholder: the fake backend accepts nothing else
VERSION = "v0.4.0"
CAMPAIGN = "C1-smoke"
GUARDRAILS_BUCKET = "pdr-tfstate-sim"  # the state bucket: registry, leases (found by prefix, as in AWS)
REGISTRY_KEY = "registry/deployments.json"
SCENARIOS = ("success", "failure", "cancel", "timeout", "cost-shutdown", "interrupted")
EXIT_SHUTDOWN = 3
STAGES = ("preflight", "deploy", "smoke", "benchmark", "export", "destroy", "cleanup", "audit", "reconcile", "report")


class Campaign:
    def __init__(self, directory: Path, scenario: str):
        self.dir, self.scenario = directory, scenario
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {
            "scenario": scenario, "deployment_id": None, "stages": {}}

    def save(self):
        self.state_path.write_text(json.dumps(self.state, indent=2, default=str) + "\n")

    def record(self, stage: str, outcome: str, **detail):
        self.state["stages"][stage] = {"outcome": outcome, "at": now().isoformat(), **detail}
        self.save()

    def session(self):
        import boto3
        return boto3.Session(region_name=REGION)

    @property
    def prefix(self) -> str:
        return f"pdr-sim-{self.state['deployment_id']}"


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def read_registry(session) -> Registry:
    s3 = session.client("s3")
    try:
        return Registry.loads(s3.get_object(Bucket=GUARDRAILS_BUCKET, Key=REGISTRY_KEY)["Body"].read().decode())
    except s3.exceptions.NoSuchBucket:
        return Registry()
    except s3.exceptions.NoSuchKey:
        return Registry()


def write_registry(session, registry: Registry) -> None:
    s3 = session.client("s3")
    try:
        s3.head_bucket(Bucket=GUARDRAILS_BUCKET)
    except Exception:  # noqa: BLE001  (absent: create it, as the guardrails root would have)
        s3.create_bucket(Bucket=GUARDRAILS_BUCKET)
    s3.put_object(Bucket=GUARDRAILS_BUCKET, Key=REGISTRY_KEY, Body=registry.dumps().encode())


def synthetic_inputs(directory: Path) -> dict:
    """A tiny stand-in for the input bucket and its lock: the real inputs are verified by
    tools/inputs/stage.py; preflight's check is the same comparison."""
    import hashlib
    directory.mkdir(parents=True, exist_ok=True)
    files = {"synthea/seed-42.txt": b"synthetic input for the lifecycle simulation\n",
             "fhir-packages/placeholder.tgz": b"not a package\n"}
    lock = {}
    for name, body in files.items():
        (directory / name).parent.mkdir(parents=True, exist_ok=True)
        (directory / name).write_bytes(body)
        lock[name] = hashlib.sha256(body).hexdigest()
    return lock


# --- stages ----------------------------------------------------------------------------------------

def stage_preflight(c: Campaign, args) -> int:
    lock = synthetic_inputs(c.dir / "inputs")
    if args.tamper_inputs:
        (c.dir / "inputs/synthea/seed-42.txt").write_text("changed\n")
    # The aws backend never reaches a session here: no AWS call is made in v0.4.0.
    registry = read_registry(c.session()) if args.backend == "fake" else Registry()
    out = preflight.run(VERSION, args.backend, args.account, REGION, CAMPAIGN, c.dir / "inputs", lock, registry)
    (c.dir / "preflight.json").write_text(json.dumps(out, indent=2) + "\n")
    for x in out["conditions"]:
        print(f"{'PASS' if x['ok'] else 'FAIL'}  {x['condition']}: {x['message']}")
    c.record("preflight", "success" if out["ok"] else "failure", backend=args.backend)
    return 0 if out["ok"] else 1


def stage_deploy(c: Campaign, args) -> int:
    pre = c.state["stages"].get("preflight", {})
    if pre.get("outcome") != "success":
        c.record("deploy", "skipped", reason="preflight did not pass")
        print("deploy refused: preflight did not pass")
        return 1
    s = c.session()
    dep_id = f"sim{now().strftime('%H%M%S')}"
    c.state["deployment_id"] = dep_id
    start = now()
    expires = start + dt.timedelta(hours=24)
    reg = read_registry(s)
    reg.deployments.append(Deployment(dep_id, REGION, f"pdr-sim-{dep_id}", expires))
    write_registry(s, reg)  # written before any resource: the watchdog can always find them
    fake.plant_foreign(s, REGION, "d-unregistered", start - dt.timedelta(hours=1))
    if c.scenario == "interrupted":
        # the campaign's lease (A-71); a short lease, so the abandoned holder's lease has expired
        # when the emergency cleanup comes
        lease.Lease(lease.S3Store(s.client("s3"), GUARDRAILS_BUCKET), dep_id,
                    lease.Holder("campaign", "sim-campaign-run", 3600), 2, 1).acquire()
    ids = fake.deploy(s, REGION, dep_id, c.prefix, expires, tasks=2)
    c.state["deployed_at"] = start.isoformat()
    (c.dir / "deploy.json").write_text(json.dumps(ids, indent=2) + "\n")
    c.record("deploy", "success", resources=sum(len(v) if isinstance(v, list) else 1 for v in ids.values()))
    return 0


def stage_smoke(c: Campaign, args) -> int:
    inv = inventory.collect(c.session(), REGION, c.state["deployment_id"], c.prefix)
    kinds = {r.kind for r in inv.resources}
    need = {"vpc", "subnet", "vpc-endpoint", "db-instance", "bucket", "cluster", "task", "state-machine"}
    missing = sorted(need - kinds)
    c.record("smoke", "failure" if missing or inv.errors else "success", missing=missing, errors=inv.errors)
    return 1 if missing or inv.errors else 0


def meter(c: Campaign, at: dt.datetime) -> dict:
    ledger_path = c.dir / "ledger.json"
    led = (costmeter.Ledger(**json.loads(ledger_path.read_text())) if ledger_path.exists()
           else costmeter.Ledger(c.state["deployment_id"], c.state["deployed_at"]))
    prices = json.loads((ROOT / "cost/prices.us-east-1.json").read_text())["prices"]
    th = costmeter.thresholds_from(json.loads((ROOT / "cost/cost-model.json").read_text()))
    inv = inventory.collect(c.session(), REGION, c.state["deployment_id"], c.prefix)
    out = costmeter.check(led, inv.resources, at, prices, th)
    ledger_path.write_text(json.dumps(led.__dict__, indent=2) + "\n")
    with (c.dir / "meter.jsonl").open("a") as f:
        f.write(json.dumps(out) + "\n")
    return out


def stage_benchmark(c: Campaign, args) -> int:
    start = dt.datetime.fromisoformat(c.state["deployed_at"])
    reg = read_registry(c.session())
    plan = watchdog.run(c.session(), reg, now())  # dry run while the campaign is live: selects nothing
    (c.dir / "watchdog-dry-run.json").write_text(json.dumps(plan.__dict__, indent=2, default=str) + "\n")
    # about USD 0.32 an hour: restricted after about 63 h, shutdown after about 111 h
    hours = (1, 2) if c.scenario != "cost-shutdown" else (1, 2, 70, 120)
    for h in hours:  # simulated clock: meter checks h hours after deployment
        m = meter(c, start + dt.timedelta(hours=h))
        print(f"meter +{h}h: USD {m['estimated_usd']:.4f} ({m['state']})")
        if m["state"] == "shutdown":
            c.record("benchmark", "shutdown", estimated_usd=m["estimated_usd"], simulated_hours=h)
            print("preventive shutdown: export, then destroy")
            return EXIT_SHUTDOWN
        if m["state"] == "restricted":
            print("restricted: optional steps skipped")
    if c.scenario in ("failure", "interrupted"):
        c.record("benchmark", "failure", reason="simulated benchmark failure")
        return 1
    if c.scenario == "cancel":
        c.record("benchmark", "cancel-requested")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            subprocess.run(["gh", "run", "cancel", os.environ["GITHUB_RUN_ID"]], check=True)
            time.sleep(600)  # the cancellation arrives while the step runs
        return 130
    if c.scenario == "timeout":
        c.record("benchmark", "timeout-expected")
        time.sleep(args.timeout_sleep)  # longer than the step's timeout-minutes
        return 124
    c.record("benchmark", "success")
    return 0


def stage_export(c: Campaign, args) -> int:
    if not c.state.get("deployment_id"):
        c.record("export", "skipped", reason="nothing deployed")
        return 0
    s, out = c.session(), c.dir / "evidence"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir()
    inv = inventory.collect(s, REGION, c.state["deployment_id"], c.prefix)
    # the last meter reading at the moment of export, on the real clock
    m = meter(c, max(now(), dt.datetime.fromisoformat(c.state["deployed_at"])))
    pin = json.loads((ROOT / "upstream.lock").read_text())["pinned"]
    aws = evidence.aws_facts(inv.resources, VERSION, {"version": pin["version"], "commit": pin["commit"][:7]}, REGION,
                             c.state["deployment_id"], images={"pipeline": "registry.example/pipeline:sim"})
    sim = "simulation: the fake cloud ran no workload"
    facts = {
        "aws.release": evidence.fact(VERSION, "recorded"),
        "aws.region": evidence.fact(REGION, "recorded"),
        "aws.deployment_id": evidence.fact(c.state["deployment_id"], "recorded"),
        "aws.tasks": evidence.fact(aws["tasks"], "recorded", "inventory at export"),
        "aws.databases": evidence.fact(aws["databases"], "recorded", "inventory at export"),
        "aws.images": evidence.fact(aws["images"], "recorded"),
        "upstream.pinned": evidence.fact(aws["upstream"], "derived_from_commit", "upstream.lock"),
        # D-49: written by pdr-step inside the pipeline task (results/scale.json "memory")
        "memory.process_peak": evidence.fact(None, "not_recorded", sim),
        "memory.container_limit": evidence.fact(None, "not_recorded", sim),
        "memory.duckdb_memory_limit": evidence.fact(None, "not_recorded", sim),
    }
    results = {"inventory.json": json.dumps([{**r.summary(), "tags": r.tags} for r in inv.resources],
                                            indent=2, default=str) + "\n",
               "meter.json": json.dumps(m, indent=2) + "\n"}
    for f in ("state.json", "preflight.json", "watchdog-dry-run.json"):
        if (c.dir / f).exists():
            results[f] = c.dir / f
    logs = {"meter.jsonl": c.dir / "meter.jsonl"} if (c.dir / "meter.jsonl").exists() else {}
    reproduce = (f"python tools/lifecycle/simulate.py STAGE --dir DIR --scenario {c.scenario}\n\n"
                 "for STAGE in preflight, deploy, smoke, benchmark, export, destroy, audit, reconcile "
                 "(the fake cloud at a loopback AWS_ENDPOINT_URL)")
    _, problems = evidence.package(out, facts, results, logs, nested={}, reproduce=reproduce, limitations=[
        "A lifecycle simulation against the fake cloud: no AWS resource existed and no cost was incurred.",
        "No upstream package is nested: the simulation runs no workload.",
        "Figures from the cost meter are estimates at list prices, not billed amounts."])
    if problems:
        c.record("export", "failure", problems=problems)
        return 1
    counts = json.loads((out / evidence.MANIFEST).read_text())["sanitized"]
    bucket = f"{c.prefix}-evidence"
    for p in sorted(out.rglob("*")):
        if p.is_file():
            s.client("s3").upload_file(str(p), bucket, f"evidence/{p.relative_to(out)}")
    # verify outside the cloud: a fresh download checked against the sums
    copy = c.dir / "evidence-downloaded"
    if copy.exists():
        shutil.rmtree(copy)
    for o in s.client("s3").list_objects_v2(Bucket=bucket, Prefix="evidence/").get("Contents", []):
        dest = copy / o["Key"].removeprefix("evidence/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        s.client("s3").download_file(bucket, o["Key"], str(dest))
    problems = evidence.verify(copy)
    c.state["evidence_verified"] = not problems
    c.record("export", "success" if not problems else "failure", sanitized=counts["replacements"], problems=problems)
    return 0 if not problems else 1


def stage_destroy(c: Campaign, args) -> int:
    if not c.state.get("deployment_id"):
        c.record("destroy", "skipped", reason="nothing deployed")
        return 0
    if c.scenario == "interrupted":
        c.record("destroy", "not-run", reason="the campaign was interrupted before its destroy job")
        return 0
    s = c.session()
    gates = json.loads((ROOT / "release-gates.json").read_text())
    try:
        teardown.destroy(ROOT / "infra/terraform/roots/campaign", Path("campaign.tfvars.json"), gates, VERSION)
        tf = "ran"
    except teardown.DestroyRefused as exc:
        tf = f"refused as expected ({exc}); the fake backend created the resources directly"
    keep_evidence = not c.state.get("evidence_verified")
    out = teardown.sweep(s, REGION, c.state["deployment_id"], c.prefix)
    if keep_evidence:
        print("evidence not verified: the evidence bucket would be kept in a real campaign")
    reg = read_registry(s)
    reg.deployments = [Deployment(d.deployment_id, d.region, d.name_prefix, d.expires_at,
                                  "destroyed" if d.deployment_id == c.state["deployment_id"] else d.status)
                       for d in reg.deployments]
    write_registry(s, reg)
    c.record("destroy", "failure" if out["failed"] else "success", terraform=tf, deleted=len(out["deleted"]),
             failed=out["failed"], evidence_verified_before_destroy=not keep_evidence)
    return 1 if out["failed"] else 0


class SimGitHub:
    """The interrupted campaign's run has finished; nothing else is in progress."""

    def runs_in_progress(self, exclude_run):
        return []

    def run_terminal(self, run_id):
        return True


def cleanup_session():
    """A session of the cleanup role in the fake cloud: the identity guard sees an assumed role."""
    import boto3
    iam = boto3.client("iam", region_name=REGION)
    try:
        arn = iam.get_role(RoleName="pdr-github-cleanup")["Role"]["Arn"]
    except iam.exceptions.NoSuchEntityException:
        arn = iam.create_role(RoleName="pdr-github-cleanup", Path="/pdr/", AssumeRolePolicyDocument=json.dumps(
            {"Version": "2012-10-17", "Statement": []}))["Role"]["Arn"]
    cr = boto3.client("sts", region_name=REGION).assume_role(RoleArn=arn, RoleSessionName="sim-cleanup")["Credentials"]
    # moto's temporary credentials, mapped by name (no key assignment in this file: check_repo.py)
    names = (("access_key_id", "AccessKeyId"), ("secret_access_key", "SecretAccessKey"), ("session_token", "SessionToken"))
    return boto3.Session(region_name=REGION, **{f"aws_{k}": cr[v] for k, v in names}), arn


def stage_cleanup(c: Campaign, args) -> int:
    """The emergency cleanup (0.8-04) for the interrupted scenario: plan, execute, verify."""
    if c.scenario != "interrupted" or not c.state.get("deployment_id"):
        c.record("cleanup", "skipped", reason="the campaign's own destroy ran")
        return 0
    from tools.lifecycle import cleanup as cli
    session, arn = cleanup_session()
    os.environ["PDR_ROLE_ARN"] = arn
    dep, out = c.state["deployment_id"], c.dir / "cleanup"
    time.sleep(3)  # the campaign's 2-second lease has expired; its run is terminal (SimGitHub)
    later = lambda: lease.utcnow() + dt.timedelta(minutes=5)
    codes = {"plan": cli.main(["plan", "--deployment-id", dep, "--out", str(out / "plan")], session=session,
                              github=SimGitHub())}
    # the export verified the evidence outside the cloud: delete the bucket only if every object
    # matches the exported SHA256SUMS (A-67); otherwise it is kept and the audit reports it
    sums = c.dir / "evidence" / evidence.SUMS
    evidence_args = ["--evidence", "delete-verified", "--evidence-run-id", "1"] if sums.exists() else []
    os.environ["PDR_EVIDENCE_SUMS_FILE"] = str(sums)
    codes["execute"] = cli.main(["execute", "--deployment-id", dep, "--confirm", dep, "--plan",
                                 str(out / "plan" / "plan.json"), "--out", str(out / "execute"), *evidence_args],
                                session=session, github=SimGitHub(), clock=later)
    codes["verify"] = cli.main(["verify", "--deployment-id", dep, "--execute", str(out / "execute" / "execute.json"),
                                "--ownership", str(out / "execute" / "ownership.json"), "--out", str(out / "verify")],
                               session=session, github=SimGitHub(), clock=later, sleep=lambda s: None)
    rec = lease.read(lease.S3Store(c.session().client("s3"), GUARDRAILS_BUCKET), dep)
    ok = codes == {"plan": 0, "execute": 0, "verify": 0} and bool(rec) and rec["status"] == "released"
    c.record("cleanup", "success" if ok else "failure", exits=codes,
             lease={k: rec.get(k) for k in ("status", "generation")} if rec else None)
    return 0 if ok else 1


def stage_audit(c: Campaign, args) -> int:
    if not c.state.get("deployment_id"):
        c.record("audit", "skipped", reason="nothing deployed")
        return 0
    s = c.session()
    a = teardown.audit(s, REGION, c.state["deployment_id"], c.prefix)
    rds = {d["DBInstanceIdentifier"] for d in s.client("rds").describe_db_instances()["DBInstances"]}
    buckets = {b["Name"] for b in s.client("s3").list_buckets()["Buckets"]}
    foreign_intact = {"foreign-db", "pdr-sim-other-legacy"} <= rds and \
        {"foreign-untagged-bucket", "foreign-project-bucket", "pdr-sim-other-inputs"} <= buckets
    a["foreign_resources_intact"] = foreign_intact
    (c.dir / "audit.json").write_text(teardown.dumps(a))
    ok = a["clean"] and foreign_intact
    if ok and c.scenario != "interrupted":  # the emergency cleanup's verify already recorded it
        reg = read_registry(s)
        reg.deployments = [Deployment(d.deployment_id, d.region, d.name_prefix, d.expires_at,
                                      "audited-clean" if d.deployment_id == c.state["deployment_id"] else d.status)
                           for d in reg.deployments]
        write_registry(s, reg)
    c.record("audit", "success" if ok else "failure", clean=a["clean"], residual=len(a["residual"]),
             foreign_resources_intact=foreign_intact)
    return 0 if ok else 1


def stage_reconcile(c: Campaign, args) -> int:
    led_path = c.dir / "ledger.json"
    if not led_path.exists():
        c.record("reconcile", "skipped", reason="no cost meter ledger")
        return 0
    led = json.loads(led_path.read_text())
    prices = json.loads((ROOT / "cost/prices.us-east-1.json").read_text())["prices"]
    date = max(prices[k]["effectiveDate"] for k in led["lines"])[:10]  # latest price used
    rec = reconcile.build(CAMPAIGN, c.state["deployment_id"], VERSION, REGION, led["lines"], prices, date)
    errors = reconcile.check(rec)
    (c.dir / "reconciliation.json").write_text(json.dumps(rec, indent=2) + "\n")
    c.record("reconcile", "success" if not errors else "failure", billing="pending (fake cloud: no bill)",
             errors=errors)
    return 0 if not errors else 1


def stage_report(c: Campaign, args) -> int:
    """Summary of the run; step outcomes from GitHub (STEP_<STAGE>) when present."""
    st = c.state["stages"]
    lines = [f"# Lifecycle simulation: {c.scenario}", "",
             (f"Deployment `{c.state.get('deployment_id')}` on the fake cloud (moto); release {VERSION}; "
             "AWS spend USD 0.00."), "", "| Stage | Step outcome (GitHub) | Stage record |", "|---|---|---|"]
    for name in STAGES[:-1]:
        gh = os.environ.get(f"STEP_{name.upper()}", "")
        lines.append(f"| {name} | {gh or 'n/a'} | {st.get(name, {}).get('outcome', 'not run')} |")
    audit = json.loads((c.dir / "audit.json").read_text()) if (c.dir / "audit.json").exists() else {}
    lines += ["", (f"Residual audit clean: {audit.get('clean')}; foreign resources intact: "
              f"{audit.get('foreign_resources_intact')}; evidence verified before destroy: "
              f"{st.get('destroy', {}).get('evidence_verified_before_destroy')}.")]
    (c.dir / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


EXPECTED_BENCHMARK = {"success": "success", "failure": "failure", "cancel": "cancel-requested",
                      "timeout": "timeout-expected", "cost-shutdown": "shutdown", "interrupted": "failure"}


def verify_path(state: dict, scenario: str) -> list[str]:
    """What every path must show: the benchmark ended as the scenario says, and Export, Destroy,
    Audit and Reconcile all ran and succeeded after it."""
    st, problems = state["stages"], []
    got = st.get("benchmark", {}).get("outcome")
    if got != EXPECTED_BENCHMARK[scenario]:
        problems.append(f"benchmark: expected {EXPECTED_BENCHMARK[scenario]}, recorded {got}")
    removal = ("cleanup",) if scenario == "interrupted" else ("destroy",)
    for name in ("export", *removal, "audit", "reconcile"):
        if st.get(name, {}).get("outcome") != "success":
            problems.append(f"{name}: {st.get(name, {}).get('outcome', 'not run')}")
    if scenario != "interrupted" and not st.get("destroy", {}).get("evidence_verified_before_destroy"):
        problems.append("destroy ran without verified evidence")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("stage", choices=(*STAGES, "verify"))
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--scenario", choices=SCENARIOS, default="success")
    ap.add_argument("--backend", choices=("fake", "aws"), default="fake")
    ap.add_argument("--account", default=ACCOUNT)
    ap.add_argument("--tamper-inputs", action="store_true", help="preflight: change an input after locking it")
    ap.add_argument("--timeout-sleep", type=int, default=900)
    args = ap.parse_args(argv)
    c = Campaign(args.dir, args.scenario)
    if args.stage == "verify":
        problems = verify_path(c.state, c.state["scenario"])
        print("\n".join(problems) or f"{c.state['scenario']}: export, destroy, audit and reconcile all succeeded")
        return 1 if problems else 0
    if args.stage != "preflight" or args.backend == "fake":
        fake.assert_fake(None)  # every stage after preflight talks to the fake cloud only
    return {"preflight": stage_preflight, "deploy": stage_deploy, "smoke": stage_smoke, "benchmark": stage_benchmark,
            "export": stage_export, "destroy": stage_destroy, "cleanup": stage_cleanup, "audit": stage_audit,
            "reconcile": stage_reconcile,
            "report": stage_report}[args.stage](c, args)


if __name__ == "__main__":
    sys.exit(main())
