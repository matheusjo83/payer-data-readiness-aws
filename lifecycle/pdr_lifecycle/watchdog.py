"""Independent watchdog (ADR 0008, D-42): hourly, dry-run by default; lease protocol of D-79.

Selection rule: a resource is selected only if
  1. its pdr:project tag is payer-data-readiness and its pdr:deployment-id names a registry entry
     (inventory.collect lists nothing else), in the entry's region;
  2. its own pdr:expires-at tag is a valid time that has passed (missing or invalid: never);
  3. it is not protected: pdr:lifecycle = permanent, a guardrail or state name, a default VPC or
     a resource inside one (cleanup.protected_reason, the rule the emergency cleanup uses).
Untagged, foreign, unregistered, unexpired and protected resources are never selected.

Acting on a deployment (document 21, sections 3 and 4; D-79) needs all of:
  - its lease: absent, released, or expired AND proven inactive by its holder's runtime bound
    (expiry alone is never proof); taken with a conditional write, held for this invocation only;
  - no activity signal: no Step Functions execution RUNNING on a state machine tagged for the
    deployment, no ECS task started (or starting) within the activity window, every listing
    complete. Any signal, and any read that failed, blocks every action for the deployment;
  - an intent write on the lease immediately before each call (ownership re-checked each time).
Losing the lease stops every later call. At most ACTION_LIMIT calls per invocation.

Actions (only the hourly charges; the rest is terraform destroy's): stop ECS tasks, delete RDS
instances without a final snapshot together with their automated backups, delete NAT gateways,
interface VPC endpoints and load balancers, release Elastic IPs. They run only in mode "act",
which nothing sets (D-79: the watchdog stays disabled and in dry run until the act criteria of
document 21, section 9): any other value of PDR_WATCHDOG_MODE is a dry run. A dry run takes and
releases the lease and writes "dry-run: ..." intents, so that the protocol is exercised, but it
makes no destructive call.

The watchdog never writes the registry: a cost reduction is not an audited-clean deployment.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from . import inventory
from . import lease as leases
from .cleanup import VPC_BOUND, protected_reason
from .tags import EXPIRES_KEY, Registry, parse_time

logger = logging.getLogger()
logger.setLevel(logging.INFO)

ACTIONS = {
    "task": "ecs:StopTask",
    "db-instance": "rds:DeleteDBInstance (no final snapshot, automated backups deleted)",
    "nat-gateway": "ec2:DeleteNatGateway",
    "vpc-endpoint": "ec2:DeleteVpcEndpoints",
    "load-balancer": "elasticloadbalancing:DeleteLoadBalancer",
    "elastic-ip": "ec2:ReleaseAddress",
}
# D-62: the services of the resources in ACTIONS, the only ones the watchdog reads (its role has
# no other read permission); everything else is left to terraform destroy and the residual audit.
INVENTORY = ("ec2", "elbv2", "rds", "ecs")
SKIP_STATES = {"STOPPED", "DEPROVISIONING", "deleted", "deleting", "deleting-db-instance"}

# Lease parameters (document 21, section 3.1). MAX_RUNTIME_S is the Lambda timeout
# (infra/terraform/modules/budget-guardrails/main.tf), which the platform enforces.
MAX_RUNTIME_S = 120
LEASE_TTL_S = 300
LEASE_SAFETY_S = 60
MIN_REMAINING_S = 60  # no call starts with less lease validity left (the fencing window, section 6.2)
ACTION_LIMIT = 25  # destructive calls per invocation, then a hard stop with an alert
TIME_RESERVE_S = 20  # no new call when less than this is left of the invocation

# Activity window for ECS (A-73): a task started within it is a sign that a campaign is working.
# 900 s is four times the longest gap between task starts of one state machine run (the Step
# Functions service integration starts the next task within seconds; retries back off at most
# 120 s in the definitions) plus the hourly schedule's own jitter. Configurable within bounds.
ECS_WINDOW_S = 900
ECS_WINDOW_BOUNDS = (300, 3600)
STARTING = {"PROVISIONING", "PENDING", "ACTIVATING"}


class ConfigError(ValueError):
    pass


def ecs_window(env: dict | None = None) -> int:
    """PDR_WATCHDOG_ECS_WINDOW_S, or 900. Out of bounds or not an integer: a configuration error,
    which stops every action (fail closed), never a silent default."""
    raw = (env if env is not None else os.environ).get("PDR_WATCHDOG_ECS_WINDOW_S", "")
    if raw == "":
        return ECS_WINDOW_S
    try:
        v = int(raw)
    except ValueError as exc:
        raise ConfigError(f"PDR_WATCHDOG_ECS_WINDOW_S is not an integer: {raw!r}") from exc
    lo, hi = ECS_WINDOW_BOUNDS
    if not lo <= v <= hi:
        raise ConfigError(f"PDR_WATCHDOG_ECS_WINDOW_S {v} is outside {lo}..{hi}")
    return v


@dataclass
class Plan:
    mode: str
    now: str
    selected: list[dict] = field(default_factory=list)
    not_expired: int = 0
    invalid_expiry: list[dict] = field(default_factory=list)
    protected: list[dict] = field(default_factory=list)
    left_to_destroy: int = 0
    errors: dict = field(default_factory=dict)
    done: list[dict] = field(default_factory=list)
    would_act: list[dict] = field(default_factory=list)
    alerts: list[dict] = field(default_factory=list)
    leases: dict = field(default_factory=dict)  # deployment ID -> what happened to its lease
    calls: int = 0
    note: str = "the watchdog reduces cost; it never marks a deployment clean (only destroy and audit do)"

    def alert(self, deployment_id: str, kind: str, detail: str = "") -> None:
        self.alerts.append({"deployment_id": deployment_id, "alert": kind, "detail": detail[:300]})


def vpc_bound_reason(r: inventory.Resource, deployment_vpcs: set, name_prefix: str | None) -> str | None:
    """F-12: a NAT gateway or VPC endpoint is acted on only inside a VPC of the deployment itself
    (tagged for it, not a default VPC) and under the registry's name prefix. IAM cannot check
    either (no ec2:Vpc key, no comparison between tags); anything unknown keeps the resource."""
    if r.kind not in VPC_BOUND:
        return None
    if r.attrs.get("vpc_id") not in deployment_vpcs:
        return "not inside a VPC of the deployment (F-12, fail closed)"
    name = str(r.tags.get("Name", ""))
    if not name_prefix or not (name == name_prefix or name.startswith(name_prefix + "-")):
        return "Name does not start with the registry's prefix (F-12, fail closed)"
    return None


def select(resources: list[inventory.Resource], now: dt.datetime, plan: Plan, deployment_id: str,
           state_bucket: str = "", default_vpcs: set | None = None, name_prefix: str | None = None) -> list:
    """`default_vpcs` None (unknown) and `name_prefix` None keep every VPC-bound resource."""
    chosen = []
    # the deployment's own VPCs (the inventory lists only resources tagged for it)
    deployment_vpcs = {r.id for r in resources if r.kind == "vpc" and r.state != "deleted"
                       and not protected_reason(r, state_bucket, default_vpcs)}
    for r in resources:
        if r.kind not in ACTIONS:
            plan.left_to_destroy += 1
            continue
        if r.state in SKIP_STATES:
            continue
        why = protected_reason(r, state_bucket, default_vpcs) or vpc_bound_reason(r, deployment_vpcs, name_prefix)
        if why:
            plan.protected.append({**r.summary(), "deployment_id": deployment_id, "reason": why})
            continue
        exp = parse_time(r.tags.get(EXPIRES_KEY))
        if exp is None:
            plan.invalid_expiry.append({**r.summary(), "deployment_id": deployment_id})
        elif exp > now:
            plan.not_expired += 1
        else:
            chosen.append(r)
    return chosen


def act(session, region: str, r: inventory.Resource) -> None:
    c = lambda n: session.client(n, region_name=region)
    if r.kind == "task":
        c("ecs").stop_task(cluster=r.attrs["cluster"], task=r.id, reason="pdr watchdog: expired")
    elif r.kind == "db-instance":
        c("rds").delete_db_instance(DBInstanceIdentifier=r.id, SkipFinalSnapshot=True, DeleteAutomatedBackups=True)
    elif r.kind == "nat-gateway":
        c("ec2").delete_nat_gateway(NatGatewayId=r.id)
    elif r.kind == "vpc-endpoint":
        c("ec2").delete_vpc_endpoints(VpcEndpointIds=[r.id])
    elif r.kind == "load-balancer":
        c("elbv2").delete_load_balancer(LoadBalancerArn=r.id)
    elif r.kind == "elastic-ip":
        c("ec2").release_address(AllocationId=r.id)


# --- activity signals (A-73) -----------------------------------------------------------------
def _all_pages(client, op: str, key: str, **kw) -> list:
    """Every page, or an exception: a listing that stops early is a failure, never a short list."""
    out, token, seen = [], None, set()
    while True:
        resp = getattr(client, op)(**kw, **({"nextToken": token} if token else {}))
        out.extend(resp.get(key, []))
        token = resp.get("nextToken")
        if not token:
            return out
        if token in seen:
            raise RuntimeError(f"{op}: pagination token repeated")
        seen.add(token)


def running_executions(session, region: str, deployment_id: str) -> list[str]:
    """Executions RUNNING on the deployment's state machines (W2: read only). The state machines
    are the pdr-* ones whose tags name this project and deployment."""
    sfn = session.client("stepfunctions", region_name=region)
    running = []
    for sm in _all_pages(sfn, "list_state_machines", "stateMachines"):
        if not sm["name"].startswith("pdr-"):
            continue  # W2 grants the tag and execution reads on pdr-* only
        tags = {t["key"]: t["value"] for t in sfn.list_tags_for_resource(resourceArn=sm["stateMachineArn"]).get("tags", [])}
        if not inventory.belongs(tags, deployment_id):
            continue
        running += [e["executionArn"] for e in _all_pages(sfn, "list_executions", "executions",
                                                          stateMachineArn=sm["stateMachineArn"], statusFilter="RUNNING")]
    return running


def recent_tasks(resources: list[inventory.Resource], now: dt.datetime, window_s: int) -> list[str]:
    """ECS tasks starting, or started within the window. A task whose start time is unknown and
    that is not stopped counts as recent (fail closed)."""
    out = []
    for r in resources:
        if r.kind != "task" or r.state in SKIP_STATES:
            continue
        if r.state in STARTING or r.started_at is None or (now - r.started_at).total_seconds() < window_s:
            out.append(r.id)
    return out


def default_vpcs(session, region: str) -> set:
    ec2 = session.client("ec2", region_name=region)
    vpcs = inventory._pages(ec2, "describe_vpcs", "Vpcs", Filters=[{"Name": "is-default", "Values": ["true"]}])
    return {v["VpcId"] for v in vpcs}


@dataclass
class Assessment:
    chosen: list = field(default_factory=list)
    blocked: str = ""  # why nothing may be done for the deployment
    findings: Plan | None = None  # what select() recorded (not-expired, protected, invalid expiry)


def assess(session, dep, now: dt.datetime, mode: str, *, state_bucket: str, window_s: int) -> Assessment:
    """Inventory, protection, expiry and activity for one deployment; reads only."""
    found = Plan(mode, now.isoformat())
    try:
        vpcs = default_vpcs(session, dep.region)
    except Exception as exc:  # noqa: BLE001  (unknown default VPCs: nothing is provably outside them)
        return Assessment(blocked=f"read-failed: default VPCs: {type(exc).__name__}: {exc}", findings=found)
    inv = inventory.collect(session, dep.region, dep.deployment_id, dep.name_prefix, services=INVENTORY)
    if inv.errors:
        found.errors.update({f"{dep.deployment_id}/{k}": v for k, v in inv.errors.items()})
        return Assessment(blocked="read-failed: " + ", ".join(sorted(inv.errors)), findings=found)
    chosen = select(inv.resources, now, found, dep.deployment_id, state_bucket, vpcs, dep.name_prefix)
    if not chosen:
        return Assessment(findings=found)
    try:
        execs = running_executions(session, dep.region, dep.deployment_id)
    except Exception as exc:  # noqa: BLE001  (an unreadable signal is never "no activity")
        return Assessment(chosen, f"read-failed: step functions: {type(exc).__name__}: {exc}", found)
    tasks = recent_tasks(inv.resources, now, window_s)
    if execs or tasks:
        return Assessment(chosen, f"expired-but-active: {len(execs)} running executions, {len(tasks)} recent tasks",
                          found)
    return Assessment(chosen, findings=found)


def _merge(plan: Plan, a: Assessment) -> None:
    f = a.findings
    if f is None:
        return
    plan.not_expired += f.not_expired
    plan.left_to_destroy += f.left_to_destroy
    plan.invalid_expiry += f.invalid_expiry
    plan.protected += f.protected
    plan.errors.update(f.errors)


# --- the invocation --------------------------------------------------------------------------
def run(session, registry: Registry, now: dt.datetime, mode: str = "dry-run", *,
        store: leases.Store | None = None, state_bucket: str = "", run_id: str = "local",
        window_s: int = ECS_WINDOW_S, deadline: float | None = None,
        clock: Callable[[], dt.datetime] | None = None, monotonic: Callable[[], float] = time.monotonic) -> Plan:
    mode = "act" if mode == "act" else "dry-run"
    plan = Plan(mode, now.isoformat())
    clock = clock or (lambda: now)
    for dep in registry.deployments:
        if dep.status == "audited-clean":
            continue  # audited clean: nothing left to watch. Any other status is watched, audit-failed
            # (A-78: the independent audit did not confirm the clean) and unknown statuses included
        _deployment(session, dep, now, plan, store=store, state_bucket=state_bucket, run_id=run_id,
                    window_s=window_s, deadline=deadline, clock=clock, monotonic=monotonic)
    return plan


def _deployment(session, dep, now, plan: Plan, *, store, state_bucket, run_id, window_s, deadline, clock, monotonic):
    d = dep.deployment_id
    # 1. Reads only: is there anything to do at all? (No lease write when there is nothing.)
    pre = assess(session, dep, now, plan.mode, state_bucket=state_bucket, window_s=window_s)
    if not pre.chosen or pre.blocked:
        # Nothing expired, a read failed, or the deployment is active: no lease write at all.
        _merge(plan, pre)
        if pre.blocked:
            plan.alert(d, pre.blocked.split(":", 1)[0], pre.blocked)
        plan.leases[d] = f"not taken: {pre.blocked}" if pre.blocked else "not needed: nothing expired"
        return
    # 2. The lease. Without a store there is no proof of ownership: report, never act.
    if store is None:
        _merge(plan, pre)
        plan.selected += [{**r.summary(), "deployment_id": d, "action": ACTIONS[r.kind]} for r in pre.chosen]
        plan.alert(d, "no-lease-store", "no lease store configured: no action")
        plan.leases[d] = "not taken: no store"
        return
    holder = leases.Holder("watchdog", run_id, MAX_RUNTIME_S)
    lease = leases.Lease(store, d, holder, LEASE_TTL_S, LEASE_SAFETY_S, clock=clock, monotonic=monotonic)
    try:
        rec = lease.acquire()  # no external check (no GitHub token): the runtime bound is the only proof
        plan.leases[d] = f"acquired (generation {rec['generation']}, {rec['history'][-1]['event']})"
    except leases.LeaseBusy as exc:
        plan.leases[d] = f"busy: {exc}"
        stale = "not proven inactive" in str(exc) or "still active" in str(exc)
        plan.alert(d, "stale-lease" if stale else "expired-but-held", f"{len(pre.chosen)} expired: {exc}")
        _merge(plan, pre)
        return
    except leases.LeaseCorrupt as exc:
        plan.leases[d] = f"corrupt: {exc}"
        plan.alert(d, "lease-corrupt", str(exc))
        _merge(plan, pre)
        return
    except leases.LeaseError as exc:
        plan.leases[d] = f"unavailable: {exc}"
        plan.alert(d, "lease-unavailable", str(exc))
        _merge(plan, pre)
        return
    outcome = "watchdog: nothing done"
    try:
        # 3. Under the lease: assess again (the authoritative pass), then act.
        a = assess(session, dep, now, plan.mode, state_bucket=state_bucket, window_s=window_s)
        _merge(plan, a)
        plan.selected += [{**r.summary(), "deployment_id": d, "action": ACTIONS[r.kind]} for r in a.chosen]
        if a.blocked:
            plan.alert(d, a.blocked.split(":", 1)[0], a.blocked)
            outcome = f"watchdog: no action ({a.blocked.split(':', 1)[0]})"
            return
        n_done, n_err = 0, 0
        for r in a.chosen:
            entry = {**r.summary(), "deployment_id": d, "action": ACTIONS[r.kind]}
            if plan.calls >= ACTION_LIMIT:
                plan.alert(d, "action-limit", f"{ACTION_LIMIT} calls in this invocation; the rest waits")
                break
            if deadline is not None and deadline - monotonic() < TIME_RESERVE_S:
                plan.alert(d, "time-limit", "the invocation is about to time out; the rest waits")
                break
            op = f"{'' if plan.mode == 'act' else 'dry-run: '}{ACTIONS[r.kind]} {r.key()}"
            try:
                lease.intent(op, min_remaining_s=MIN_REMAINING_S)
            except leases.LeaseError as exc:
                plan.alert(d, "lease-lost", f"{type(exc).__name__}: {exc}; no later call")
                plan.leases[d] += f"; lost before {r.key()}"
                break
            if plan.mode != "act":
                plan.would_act.append(entry)
                continue
            plan.calls += 1
            try:
                act(session, dep.region, r)
                plan.done.append(r.summary())
                n_done += 1
            except Exception as exc:  # noqa: BLE001  (one failure must not stop the others)
                plan.errors[r.key()] = f"{type(exc).__name__}: {exc}"[:300]
                n_err += 1
        outcome = f"watchdog: {n_done} actions, {n_err} errors" if plan.mode == "act" else \
            f"watchdog dry run: {len([w for w in plan.would_act if w['deployment_id'] == d])} would act"
    finally:
        if lease.held:
            try:
                lease.release(outcome)
                plan.leases[d] += "; released"
            except leases.LeaseError as exc:
                plan.alert(d, "release-failed", f"{exc}; the lease expires after {LEASE_TTL_S} s")
        elif "lost" not in plan.leases[d]:
            plan.leases[d] += "; expired or lost before release"


def handler(event, context):
    """Lambda entry point. Registry: s3://bucket/key in PDR_REGISTRY_URI (its bucket also holds the
    leases). Alerts: PDR_ALERT_TOPIC."""
    uri = os.environ.get("PDR_REGISTRY_URI", "")
    if not uri.startswith("s3://") or "/" not in uri.removeprefix("s3://"):
        result = {"mode": "dry-run", "error": "no registry configured (PDR_REGISTRY_URI): nothing selected"}
        logger.error(json.dumps(result))
        return result
    try:
        window = ecs_window()
    except ConfigError as exc:
        result = {"mode": "dry-run", "error": f"{exc}: nothing selected"}
        logger.error(json.dumps(result))
        return result
    import boto3

    session = boto3.Session()
    bucket, key = uri.removeprefix("s3://").split("/", 1)
    s3 = session.client("s3")
    registry = Registry.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode())
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    deadline = time.monotonic() + remaining() / 1000 if remaining else None
    plan = run(session, registry, dt.datetime.now(dt.UTC), os.environ.get("PDR_WATCHDOG_MODE", "dry-run"),
               store=leases.S3Store(s3, bucket), state_bucket=bucket,
               run_id=getattr(context, "aws_request_id", "") or "lambda", window_s=window, deadline=deadline,
               clock=leases.utcnow)
    result = plan.__dict__
    logger.info(json.dumps(result, default=str))
    topic = os.environ.get("PDR_ALERT_TOPIC")
    if topic and (plan.selected or plan.errors or plan.invalid_expiry or plan.alerts):
        session.client("sns").publish(TopicArn=topic, Subject=f"pdr watchdog ({plan.mode})",
                                      Message=json.dumps(result, default=str)[:250000])
    return result
