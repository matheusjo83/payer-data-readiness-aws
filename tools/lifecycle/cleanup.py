#!/usr/bin/env python3
"""Emergency cleanup of one registered deployment (0.8-04, document 19): plan, execute, verify.

    cleanup.py plan    --deployment-id ID --out DIR
    cleanup.py execute --deployment-id ID --confirm ID --plan DIR/plan.json --out DIR [--evidence ...]
    cleanup.py verify  --deployment-id ID --execute DIR/execute.json --out DIR

Run by `cleanup.yml` (infra/github/templates, not runnable from there) and by the owner's
break-glass session (`--expected-role` names the owner's role). The account comes from the role
ARN secret (`PDR_ROLE_ARN`) and is never printed. The state bucket is found by listing (exactly
one `pdr-tfstate-*`), so no new secret is needed. Exit codes: clean 0, residual or incomplete
1, refused 2, inconsistent 3, locked 4.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import cleanup as C
from pdr_lifecycle import costmeter, inventory, teardown
from pdr_lifecycle import lease as L

from tools.lifecycle import schema

EXECUTE_TIMEOUT_S = 45 * 60  # job timeout: the platform bound recorded in the lease
INTERNAL_DEADLINE_S = 30 * 60  # no new deletion starts after it; the rest is for verify
LEASE_TTL_S, LEASE_SAFETY_S, HEARTBEAT_S = 600, 180, 120
REPORT_SCHEMA = ROOT / "schemas" / "cleanup-report.schema.json"
FINAL = {"deleted", "Deleted", "DELETED", "INACTIVE", "STOPPED", "terminated"}


# --- GitHub (actions: read) -----------------------------------------------------------------------

class GitHub:
    """Runs of campaign.yml and cleanup.yml; `None` when the API cannot be read (never 'idle')."""

    def __init__(self, repo: str, token: str, opener=urllib.request.urlopen):
        self.repo, self.token, self.opener = repo, token, opener

    def _get(self, path: str):
        req = urllib.request.Request(f"https://api.github.com/repos/{self.repo}/{path}",
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Accept": "application/vnd.github+json"})
        with self.opener(req, timeout=20) as r:
            return json.loads(r.read())

    def runs_in_progress(self, exclude_run: str | None) -> list[dict] | None:
        out = []
        try:
            for wf in ("campaign.yml", "cleanup.yml"):
                for status in ("in_progress", "queued", "waiting", "pending", "requested"):
                    for run in self._get(f"actions/workflows/{wf}/runs?status={status}&per_page=50").get("workflow_runs", []):
                        if str(run["id"]) != str(exclude_run):
                            out.append({"workflow": wf, "run_id": run["id"], "status": run["status"]})
        except Exception:  # noqa: BLE001  (unknown is never "nothing in progress")
            return None
        return out

    def run_terminal(self, run_id: str) -> bool | None:
        if not re.fullmatch(r"\d{1,20}", str(run_id or "")):
            return None
        try:
            return self._get(f"actions/runs/{run_id}").get("status") == "completed"
        except Exception:  # noqa: BLE001
            return None


class NoGitHub:
    """Break-glass without a token: in progress is unknown, so execute refuses."""

    def runs_in_progress(self, exclude_run):
        return None

    def run_terminal(self, run_id):
        return None


# --- AWS reads --------------------------------------------------------------------------------------

def account_from_role_arn(arn: str) -> str:
    m = re.fullmatch(r"arn:aws:iam::" r"(\d{12}):role/.+", arn or "")
    if not m:
        raise C.Refused("PDR_ROLE_ARN is not a role ARN")
    return m.group(1)


def read_json(s3, bucket: str, key: str) -> dict | None:
    try:
        return json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    except Exception as exc:
        if isinstance(L.S3Store._classify(exc), L.NotFound):
            return None
        raise


def read_text(s3, bucket: str, key: str) -> str | None:
    try:
        return s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()
    except Exception as exc:
        if isinstance(L.S3Store._classify(exc), L.NotFound):
            return None
        raise


def _code(exc) -> str:
    return str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))


def probe_factory(session, region: str = C.REGION):
    """Whether a state resource still exists: True, False, or None when unknown."""
    c = lambda n: session.client(n, region_name=region)
    ec2_ops = {"vpc": ("describe_vpcs", "VpcIds", "Vpcs"), "subnet": ("describe_subnets", "SubnetIds", "Subnets"),
               "security-group": ("describe_security_groups", "GroupIds", "SecurityGroups"),
               "internet-gateway": ("describe_internet_gateways", "InternetGatewayIds", "InternetGateways"),
               "route-table": ("describe_route_tables", "RouteTableIds", "RouteTables"),
               "vpc-endpoint": ("describe_vpc_endpoints", "VpcEndpointIds", "VpcEndpoints"),
               "nat-gateway": ("describe_nat_gateways", "NatGatewayIds", "NatGateways"),
               "elastic-ip": ("describe_addresses", "AllocationIds", "Addresses")}

    def probe(item: C.StateItem) -> bool | None:
        try:
            k = item.kind
            if k in ec2_ops:
                op, param, key = ec2_ops[k]
                items = getattr(c("ec2"), op)(**{param: [item.id]}).get(key, [])
                return any(i.get("State") not in teardown.GONE for i in items)
            if k == "db-instance":
                return bool(c("rds").describe_db_instances(DBInstanceIdentifier=item.id)["DBInstances"])
            if k == "db-subnet-group":
                return bool(c("rds").describe_db_subnet_groups(DBSubnetGroupName=item.id)["DBSubnetGroups"])
            if k == "db-parameter-group":
                return bool(c("rds").describe_db_parameter_groups(DBParameterGroupName=item.id)["DBParameterGroups"])
            if k == "cluster":
                cl = c("ecs").describe_clusters(clusters=[item.id])["clusters"]
                return any(x.get("status") not in teardown.GONE for x in cl)
            if k == "log-group":
                groups = c("logs").describe_log_groups(logGroupNamePrefix=item.id)["logGroups"]
                return any(g["logGroupName"] == item.id for g in groups)
            if k == "state-machine" and item.arn:
                c("stepfunctions").describe_state_machine(stateMachineArn=item.arn)
                return True
            if k == "function":
                c("lambda").get_function(FunctionName=item.id)
                return True
            if k == "repository":
                return bool(c("ecr").describe_repositories(repositoryNames=[item.id])["repositories"])
            if k == "bucket":
                c("s3").head_bucket(Bucket=item.id)
                return True
            if k == "secret":
                return not c("secretsmanager").describe_secret(SecretId=item.id).get("DeletedDate")
            if k in ("load-balancer", "target-group"):
                elb = c("elbv2")
                if k == "load-balancer":
                    return bool(elb.describe_load_balancers(LoadBalancerArns=[item.id])["LoadBalancers"])
                return bool(elb.describe_target_groups(TargetGroupArns=[item.id])["TargetGroups"])
            if k == "schedule-group":
                c("scheduler").get_schedule_group(Name=item.id)
                return True
            if k == "topic":
                # Listed, not read: a read of a deleted topic is authorized against tags it no longer has.
                sns, kw = c("sns"), {}
                while True:
                    page = sns.list_topics(**kw)
                    if any(t.get("TopicArn") == item.id for t in page.get("Topics", [])):
                        return True
                    if not page.get("NextToken"):
                        return False
                    kw = {"NextToken": page["NextToken"]}
        except Exception as exc:  # noqa: BLE001
            code = _code(exc)
            if "NotFound" in code or "DoesNotExist" in code or code.startswith("NoSuch") or code in ("404", "ResourceNotFoundException",
                                                                            "RepositoryNotFoundException"):
                return False
            return None
        return None
    return probe


def task_definition_describer(session, region: str = C.REGION):
    ecs = session.client("ecs", region_name=region)

    def describe(arn: str) -> dict | None:
        try:
            td = ecs.describe_task_definition(taskDefinition=arn, include=["TAGS"])
        except Exception:  # noqa: BLE001  (ClientException: unknown or deleted)
            return None
        return None if td["taskDefinition"].get("status") == "DELETE_IN_PROGRESS" else td
    return describe


def default_vpcs(session, region: str = C.REGION) -> set:
    ec2 = session.client("ec2", region_name=region)
    return {v["VpcId"] for v in ec2.describe_vpcs(Filters=[{"Name": "is-default", "Values": ["true"]}])["Vpcs"]}


def hourly_cost(resources: list, now: dt.datetime) -> float | None:
    try:
        prices = json.loads((ROOT / "cost/prices.us-east-1.json").read_text())["prices"]
    except OSError:
        return None
    total = 0.0
    for r in resources:
        try:
            total += sum(costmeter.resource_cost(r, now, now + dt.timedelta(hours=1), False, prices).values())
        except Exception:  # noqa: BLE001, S112  (an unpriced kind is left out, the report says so)
            continue
    return round(total, 4)


# --- context ----------------------------------------------------------------------------------------

class Context:
    def __init__(self, args, session, github, clock=L.utcnow, monotonic=time.monotonic, sleep=time.sleep):
        self.args, self.session, self.github, self.clock, self.monotonic = args, session, github, clock, monotonic
        self.sleep = sleep
        self.report: dict = {"stage": args.stage, "deployment_id": args.deployment_id, "guards": [],
                             "inconsistencies": [], "actions": [], "failures": {}, "in_flight": [],
                             "retained": [], "waits": [], "lease": None, "registry": None, "verdict": None}

    def guard(self, name: str, ok: bool, detail: str = "") -> None:
        self.report["guards"].append({"guard": name, "ok": ok, "detail": "" if ok else detail})
        if not ok:
            raise C.Refused(f"{name}: {detail}")

    def identity(self) -> str:
        account = account_from_role_arn(os.environ.get("PDR_ROLE_ARN", ""))
        ident = self.session.client("sts").get_caller_identity()
        errors = C.check_identity(ident, account, self.args.expected_role)
        self.guard("identity", not errors, "; ".join(errors))
        return account

    def load(self, account: str):
        s3 = self.session.client("s3")
        bucket = C.find_state_bucket(s3)
        doc = read_json(s3, bucket, C.REGISTRY_KEY)
        self.guard("registry", doc is not None, "registry not found")
        entry = C.registry_entry(doc, self.args.deployment_id)
        state_text = read_text(s3, bucket, f"campaigns/{entry.deployment_id}.tfstate")
        state = C.parse_state(state_text) if state_text else None
        return s3, bucket, entry, state

    def assess(self, account, bucket, entry, state):
        inv = inventory.collect(self.session, C.REGION, entry.deployment_id, entry.name_prefix)
        a = C.assess(entry, inv, state, account, default_vpcs(self.session), bucket, probe_factory(self.session),
                     task_definition_describer(self.session))
        return inv, a


def write(out: Path, name: str, doc: dict) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    p = out / name
    p.write_text(json.dumps(doc, indent=2, default=str) + "\n")
    return p


def finish(ctx: Context, out: Path, name: str, verdict: str) -> int:
    ctx.report["verdict"] = verdict
    ctx.report["finished_at"] = ctx.clock().isoformat()
    errors = schema.validate(ctx.report, json.loads(REPORT_SCHEMA.read_text()))
    if errors:
        ctx.report["schema_errors"] = errors
    write(out, name, ctx.report)
    print(f"{ctx.args.stage}: {verdict}")
    return C.EXIT[verdict] if not errors else max(C.EXIT[verdict], 1)


# --- stages -----------------------------------------------------------------------------------------

def stage_plan(ctx: Context) -> int:
    a = ctx.args
    errs = C.check_inputs(a.deployment_id, "plan", "", a.evidence, a.evidence_run_id or "")
    ctx.guard("inputs", not errs, "; ".join(errs))
    account = ctx.identity()
    s3, bucket, entry, state = ctx.load(account)
    runs = ctx.github.runs_in_progress(os.environ.get("GITHUB_RUN_ID"))
    ctx.report["runs_in_progress"] = runs
    ctx.report["lease"] = L.read(L.S3Store(s3, bucket), entry.deployment_id)
    _inv, asm = ctx.assess(account, bucket, entry, state)
    plan = C.plan_document(entry, asm, ctx.clock(), hourly_cost(asm.eligible, ctx.clock()))
    write(Path(a.out), "plan.json", plan)  # full, stays on the runner (break-glass uses it directly)
    salt = os.environ.get("PDR_PLAN_SALT")
    if salt:  # cleanup.yml: only the keyed handoff leaves the job
        write(Path(a.out), "handoff.json", C.handoff(plan, salt))
    ctx.report.update(inconsistencies=asm.inconsistencies, retained=plan["retained"], waits=plan["waits"],
                      plan_digest=plan["digest"], eligible=len(plan["eligible"]))
    return finish(ctx, Path(a.out), "plan-report.json", "inconsistent" if asm.inconsistencies else "clean")


def stage_execute(ctx: Context, terraform: str = "terraform") -> int:
    a, out = ctx.args, Path(ctx.args.out)
    errs = C.check_inputs(a.deployment_id, "execute", a.confirm, a.evidence, a.evidence_run_id or "")
    ctx.guard("inputs", not errs, "; ".join(errs))
    plan = json.loads(Path(a.plan).read_text())
    ctx.guard("plan", plan.get("deployment_id") == a.deployment_id, "the plan names another deployment")
    started = ctx.monotonic()
    account = ctx.identity()
    s3, bucket, entry, state = ctx.load(account)
    runs = ctx.github.runs_in_progress(os.environ.get("GITHUB_RUN_ID"))
    ctx.guard("no campaign or cleanup run in progress", runs == [],
              "unknown (GitHub API unreadable)" if runs is None else f"{len(runs)} in progress")

    def inactive(rec: dict):
        h = rec.get("holder") or {}
        return ctx.github.run_terminal(h.get("run_id")) if h.get("kind") in ("campaign", "cleanup") else None

    holder = L.Holder("cleanup", os.environ.get("GITHUB_RUN_ID", "break-glass"), EXECUTE_TIMEOUT_S)
    lease = L.Lease(L.S3Store(s3, bucket), entry.deployment_id, holder, LEASE_TTL_S, LEASE_SAFETY_S,
                    ctx.clock, ctx.monotonic)
    try:
        lease.acquire(holder_inactive=inactive)
    except (L.LeaseBusy, L.LeaseCorrupt, L.LeaseUnavailable) as exc:
        ctx.guard("lease", False, str(exc))
    ctx.report["lease"] = {**lease.ownership(), "acquired": True}
    write(out, "ownership.json", lease.ownership())

    _inv, asm = ctx.assess(account, bucket, entry, state)
    salt = os.environ.get("PDR_PLAN_SALT")
    problems = asm.inconsistencies + C.compare_with_plan(plan, asm, salt)
    ctx.report.update(retained=[{"resource": s, "reason": r} for s, r in asm.retained],
                      waits=[{"resource": s, "reason": r} for s, r in asm.waits])
    if problems:
        ctx.report["inconsistencies"] = problems
        return finish(ctx, out, "execute.json", "inconsistent")  # the lease stays held: verify releases it

    allowed = C.allowed_keys(plan, asm, salt)
    ex = C.Executor(ctx.session, lease, started + INTERNAL_DEADLINE_S, monotonic=ctx.monotonic)
    stopped = None
    try:
        evidence = [r for r in asm.eligible if C.is_evidence_bucket(r, entry.name_prefix)]
        keep_evidence = True
        if a.evidence == "delete-verified" and evidence:
            sums = os.environ.get("PDR_EVIDENCE_SUMS_FILE")
            text = Path(sums).read_text() if sums and Path(sums).exists() else None
            problems = [p for r in evidence for p in C.verify_evidence(s3, r.id, text)]
            keep_evidence = bool(problems)
            ctx.report["evidence_verification"] = problems or "verified"
        # ADR 0015 S-1: an empty evidence bucket holds nothing to keep
        if keep_evidence and evidence and all(C.bucket_is_empty(s3, r.id) for r in evidence):
            keep_evidence = False
            ctx.report["evidence_retention"] = {"decision": "not retained", "reason": "the evidence bucket is empty"}
        elif keep_evidence and evidence:
            ctx.report["evidence_retention"] = {"decision": "retained", "buckets": sorted(r.id for r in evidence)}
        targets = [r for r in asm.eligible if not (keep_evidence and C.is_evidence_bucket(r, entry.name_prefix))]
        ctx.report["retained"] += [{"resource": r.summary(), "reason": "evidence bucket kept (A-67)"}
                                   for r in asm.eligible if keep_evidence and C.is_evidence_bucket(r, entry.name_prefix)]
        # Terraform state lock first (5.5): a lock that may not be released stops the run before
        # any destructive step, including stopping work.
        tfvars = read_text(s3, bucket, f"campaigns/{entry.deployment_id}.tfvars.json") if state is not None else None
        root, init = str(ROOT / "infra/terraform/roots/campaign"), None
        if state is not None and tfvars is None:
            ctx.report["destroy"] = "skipped: no variable file (A-65)"
        if tfvars is not None:
            init = C.terraform_init(root, bucket, entry.deployment_id, terraform)
            ctx.report["terraform_init"] = {"exit": init["exit"]}
            lock1 = C.read_lock(s3, bucket, entry.deployment_id)
            if lock1 is not None:
                lock2 = C.read_lock(s3, bucket, entry.deployment_id)
                runs = ctx.github.runs_in_progress(os.environ.get("GITHUB_RUN_ID"))
                ok, why = C.may_force_unlock(lease.held, runs if runs is not None else [None], lock1, lock2,
                                             ctx.clock())
                ctx.report["terraform_lock"] = {"id": lock1.get("ID"), "created": lock1.get("Created"),
                                                "force_unlock": ok, "reasons": why}
                if not ok:
                    ctx.report.update(**ex.journal.as_dict())
                    return finish(ctx, out, "execute.json", "locked")  # the lease stays held: verify releases it
                ex._guard(f"terraform force-unlock {lock1.get('ID')}")
                ctx.report["terraform_lock"]["result"] = C.terraform_force_unlock(root, lock1["ID"], terraform)["exit"]
        ex.stop_work(targets)
        if init is not None:
            if init["exit"] != 0:
                ctx.report["destroy"] = "skipped: terraform init failed; the sweep continues"
            else:
                if keep_evidence and evidence:
                    # ADR 0015 S-1: force_destroy would delete the kept bucket with the rest
                    kept = C.terraform_retain_evidence(root, terraform)
                    ctx.report["evidence_retention"] = {**ctx.report.get("evidence_retention", {}), "state_removed": kept["removed"]}
                    if kept["exit"] != 0 or not kept["removed"]:
                        ctx.report["destroy"] = "skipped: the kept evidence bucket could not leave the state; the sweep keeps it"
                        init = {"exit": "evidence-retention-failed"}
                if init["exit"] == 0:
                    with tempfile.TemporaryDirectory() as tmp:
                        vf = Path(tmp) / "campaign.tfvars.json"
                        vf.write_text(tfvars)
                        result = ex.destroy(C.terraform_runner(root, str(vf), terraform), HEARTBEAT_S)
                    ctx.report["destroy"] = {k: result.get(k) for k in ("exit", "lease_lost")}
                    if result.get("lease_lost"):
                        raise L.LeaseLost(result["lease_lost"])

        def refresh():
            return [r for r in inventory.collect(ctx.session, C.REGION, entry.deployment_id, entry.name_prefix).resources
                    if not (keep_evidence and C.is_evidence_bucket(r, entry.name_prefix))]
        ex.sweep(targets, allowed, refresh)
        for arn in asm.task_definitions:
            if f"ecs:task-definition:{arn}" in allowed and task_definition_describer(ctx.session)(arn):
                ex.delete_task_definition(arn)
    except (L.LeaseLost, L.LeaseUnavailable) as exc:
        stopped = f"lease: {exc}"
    except C.DeadlineReached as exc:
        stopped = str(exc)
    ctx.report.update(**ex.journal.as_dict(), stopped=stopped)
    return finish(ctx, out, "execute.json", "residual" if stopped or ex.journal.failures else "clean")


def stage_verify(ctx: Context) -> int:
    a, out = ctx.args, Path(ctx.args.out)
    errs = C.check_inputs(a.deployment_id, "plan", "", "keep", "")
    ctx.guard("inputs", not errs, "; ".join(errs))
    account = ctx.identity()
    s3, bucket, entry, _ = ctx.load(account)
    # The execute job's verdict and failure count arrive as job outputs (no identifier); the
    # file is accepted for break-glass. Retained items and in-flight deletions are read again.
    executed = json.loads(Path(a.execute).read_text()) if a.execute and Path(a.execute).exists() else None
    if executed is None and a.execute_verdict:
        executed = {"verdict": a.execute_verdict, "failures": {str(i): "" for i in range(a.execute_failures)}}
    waited, budget = 0, a.wait_seconds
    default = default_vpcs(ctx.session)
    while True:  # asynchronous deletions must be gone, not just "deleting"
        audit = teardown.audit(ctx.session, C.REGION, entry.deployment_id, entry.name_prefix)
        inv = inventory.collect(ctx.session, C.REGION, entry.deployment_id, entry.name_prefix)
        kept = {r.id for r in inv.resources if C.protected_reason(r, bucket, default) or
                C.is_evidence_bucket(r, entry.name_prefix)}
        pending = sorted(r.key() for r in inv.resources if r.state in teardown.GONE and r.state not in FINAL)
        if not pending or waited >= budget:
            break
        ctx.sleep(30)
        waited += 30
    residual = [r for r in audit["residual"] if r["id"] not in kept]
    residual += [{"id": k, "state": "deletion still in progress"} for k in pending]
    # 0.8-70: the inventory lists no IAM; a role left in the state was not destroyed
    state_text = read_text(s3, bucket, f"campaigns/{entry.deployment_id}.tfstate")
    roles = C.roles_left(C.parse_state(state_text) if state_text else None)
    residual += roles
    audit = {**audit, "residual": residual, "in_flight_pending": pending, "waited_s": waited, "roles_left": roles}
    ctx.report.update(audit=audit, in_flight=pending, retained=[{"resource": {"id": k}, "reason": "retained"}
                                                                for k in sorted(kept)])
    v_exec = (executed or {}).get("verdict")
    if v_exec in ("inconsistent", "refused", "locked"):
        v = v_exec
    else:
        v = C.verdict(False, False, False, audit, (executed or {}).get("failures", {}))
    # ADR 0015 S-1 (D-97): a deployment whose evidence bucket is still retained is never audited-clean;
    # the evidence=delete-verified run closes it.
    evidence_left = sorted(r.id for r in inv.resources if C.is_evidence_bucket(r, entry.name_prefix))
    ctx.report["result"] = ("cleanup incomplete" if v != "clean" else
                            "evidence retained" if evidence_left else "destroyed completely")
    status = "audited-clean" if v == "clean" and not evidence_left else "destroyed" if executed and v_exec not in (
        "inconsistent", "refused", "locked") else None
    if status:
        ctx.report["registry"] = {"status": status, "result": C.update_registry(s3, bucket, entry.deployment_id, status)}
    own = Path(a.ownership) if a.ownership else None
    if own and own.exists():
        ownership = json.loads(own.read_text())
        holder = L.Holder("cleanup", os.environ.get("GITHUB_RUN_ID", "break-glass"), EXECUTE_TIMEOUT_S,
                          owner_id=ownership["owner_id"])
        try:
            L.Lease.adopt(L.S3Store(s3, bucket), ownership, holder, LEASE_TTL_S, LEASE_SAFETY_S, ctx.clock,
                          ctx.monotonic).release(v)
            ctx.report["lease"] = {**ownership, "released": True}
        except (L.LeaseLost, L.LeaseUnavailable, L.LeaseCorrupt) as exc:
            ctx.report["lease"] = {**ownership, "released": False, "reason": str(exc)}
            if v == "clean":
                v = "incomplete"
    return finish(ctx, out, "verify.json", v)


def main(argv=None, session=None, github=None, clock=L.utcnow, monotonic=time.monotonic, terraform="terraform",
         sleep=time.sleep) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("stage", choices=("plan", "execute", "verify"))
    ap.add_argument("--deployment-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--confirm", default="")
    ap.add_argument("--plan")
    ap.add_argument("--execute")
    ap.add_argument("--ownership")
    ap.add_argument("--evidence", choices=("keep", "delete-verified"), default="keep")
    ap.add_argument("--evidence-run-id", default="")
    ap.add_argument("--expected-role", default=C.ROLE_NAME)
    ap.add_argument("--wait-seconds", type=int, default=720, help="verify: time for in-flight deletions")
    ap.add_argument("--execute-verdict", default="", help="verify: the execute job's verdict (job output)")
    ap.add_argument("--execute-failures", type=int, default=0, help="verify: the execute job's failure count")
    args = ap.parse_args(argv)
    if session is None:
        import boto3
        session = boto3.Session(region_name=C.REGION)
    if github is None:
        token, repo = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
        github = GitHub(repo, token) if token and repo else NoGitHub()
    ctx = Context(args, session, github, clock, monotonic, sleep)
    try:
        if args.stage == "plan":
            return stage_plan(ctx)
        if args.stage == "execute":
            return stage_execute(ctx, terraform)
        return stage_verify(ctx)
    except C.Refused as exc:
        ctx.report["refusal"] = str(exc)
        return finish(ctx, Path(args.out), f"{args.stage}-refused.json", "refused")
    except Exception as exc:  # noqa: BLE001  (an unexpected error is never "clean")
        ctx.report["error"] = f"{type(exc).__name__}: {exc}"[:500]
        return finish(ctx, Path(args.out), f"{args.stage}-error.json", "incomplete")


if __name__ == "__main__":
    sys.exit(main())
