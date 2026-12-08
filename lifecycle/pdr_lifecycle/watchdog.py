"""Independent watchdog (ADR 0008, D-42): hourly, dry-run by default.

Selection rule: a resource is selected only if
  1. its pdr:project tag is payer-data-readiness and its pdr:deployment-id names a registry entry
     (inventory.collect lists nothing else), in the entry's region;
  2. its own pdr:expires-at tag is a valid time that has passed (missing or invalid: never).
Untagged, foreign, unregistered and unexpired resources are never selected (tests/test_lifecycle.py).

Actions (only the hourly charges; the rest is terraform destroy's): stop ECS tasks, delete RDS
instances without a final snapshot together with their automated backups, delete NAT gateways,
interface VPC endpoints and load balancers, release Elastic IPs. They run only in mode "act",
which nothing sets in v0.4.0: any other value of PDR_WATCHDOG_MODE is a dry run.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
from dataclasses import dataclass, field

from . import inventory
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


@dataclass
class Plan:
    mode: str
    now: str
    selected: list[dict] = field(default_factory=list)
    not_expired: int = 0
    invalid_expiry: list[dict] = field(default_factory=list)
    left_to_destroy: int = 0
    errors: dict = field(default_factory=dict)
    done: list[dict] = field(default_factory=list)


def select(resources: list[inventory.Resource], now: dt.datetime, plan: Plan, deployment_id: str) -> list:
    chosen = []
    for r in resources:
        if r.kind not in ACTIONS:
            plan.left_to_destroy += 1
            continue
        if r.state in SKIP_STATES:
            continue
        exp = parse_time(r.tags.get(EXPIRES_KEY))
        if exp is None:
            plan.invalid_expiry.append({**r.summary(), "deployment_id": deployment_id})
        elif exp > now:
            plan.not_expired += 1
        else:
            chosen.append(r)
            plan.selected.append({**r.summary(), "deployment_id": deployment_id, "action": ACTIONS[r.kind]})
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


def run(session, registry: Registry, now: dt.datetime, mode: str = "dry-run") -> Plan:
    mode = "act" if mode == "act" else "dry-run"
    plan = Plan(mode, now.isoformat())
    for dep in registry.deployments:
        if dep.status not in ("active", "destroyed"):
            continue  # audited clean: nothing left to watch
        inv = inventory.collect(session, dep.region, dep.deployment_id, dep.name_prefix, services=INVENTORY)
        plan.errors.update({f"{dep.deployment_id}/{k}": v for k, v in inv.errors.items()})
        for r in select(inv.resources, now, plan, dep.deployment_id):
            if mode == "act":
                try:
                    act(session, dep.region, r)
                    plan.done.append(r.summary())
                except Exception as exc:  # noqa: BLE001  (one failure must not stop the others)
                    plan.errors[r.key()] = f"{type(exc).__name__}: {exc}"[:300]
    return plan


def handler(event, context):
    """Lambda entry point. Registry: s3://bucket/key in PDR_REGISTRY_URI. Alerts: PDR_ALERT_TOPIC."""
    uri = os.environ.get("PDR_REGISTRY_URI", "")
    if not uri.startswith("s3://") or "/" not in uri.removeprefix("s3://"):
        result = {"mode": "dry-run", "error": "no registry configured (PDR_REGISTRY_URI): nothing selected"}
        logger.error(json.dumps(result))
        return result
    import boto3

    session = boto3.Session()
    bucket, key = uri.removeprefix("s3://").split("/", 1)
    registry = Registry.loads(session.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read().decode())
    plan = run(session, registry, dt.datetime.now(dt.UTC), os.environ.get("PDR_WATCHDOG_MODE", "dry-run"))
    result = plan.__dict__
    logger.info(json.dumps(result, default=str))
    topic = os.environ.get("PDR_ALERT_TOPIC")
    if topic and (plan.selected or plan.errors or plan.invalid_expiry):
        session.client("sns").publish(TopicArn=topic, Subject=f"pdr watchdog ({plan.mode})",
                                      Message=json.dumps(result, default=str)[:250000])
    return result
