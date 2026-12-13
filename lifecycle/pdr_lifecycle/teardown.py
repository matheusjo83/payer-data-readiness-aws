"""Destroy wrapper, tag-scoped sweep and residual audit (ADR 0008, D-42).

destroy(): `terraform destroy` on the campaign state. It refuses unless the release gate permits
cloud deployment for the current release, which no release before v0.8.0 does: in v0.4.0 it runs
only with a fake `terraform` binary in tests (never against AWS, CLAUDE.md).
sweep(): deletes what Terraform does not own (tasks started by Step Functions, log groups created
by services, automated backups, ENIs, snapshots), only resources of the deployment.
audit(): the per-service listing filtered by the deployment's tags; clean only if nothing is left
and every service could be read.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import inventory

# Deletion order: what holds others first.
SWEEP_ORDER = ["task", "service", "state-machine", "schedule-group", "load-balancer", "target-group", "db-instance",
               "db-automated-backup", "db-snapshot", "db-subnet-group", "db-parameter-group", "nat-gateway",
               "vpc-endpoint", "elastic-ip", "network-interface", "instance", "ebs-volume", "ebs-snapshot", "function",
               "cluster", "repository", "bucket", "log-group", "secret", "queue", "topic", "key", "security-group",
               "subnet", "route-table", "internet-gateway", "vpc"]


# States in which a resource no longer runs or bills: a stopped task, an INACTIVE (deleted) ECS
# cluster, a deleted or deleting NAT gateway or endpoint.
GONE = {"STOPPED", "INACTIVE", "deleted", "Deleted", "deleting", "DELETED"}


class DestroyRefused(RuntimeError):
    pass


def destroy(root: Path, var_file: Path, gates: dict, version: str, terraform: str = "terraform") -> dict:
    rel = next((r for r in gates.get("releases", []) if r["version"] == version), None)
    if rel is None or rel.get("status") == "blocked" or not rel.get("cloud_deployment_permitted"):
        raise DestroyRefused(f"release {version} is blocked or does not permit cloud deployment: "
                             "terraform destroy refused")
    cmd = [terraform, f"-chdir={root}", "destroy", "-auto-approve", "-input=false", "-no-color", f"-var-file={var_file}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return {"command": cmd[1:], "exit": r.returncode, "stdout_tail": r.stdout[-4000:], "stderr_tail": r.stderr[-4000:]}


def _delete(session, region: str, r: inventory.Resource) -> None:
    c = lambda n: session.client(n, region_name=region)
    k = r.kind
    if k == "task":
        c("ecs").stop_task(cluster=r.attrs["cluster"], task=r.id, reason="pdr sweep")
    elif k == "service":
        c("ecs").delete_service(cluster=r.attrs["cluster"], service=r.id, force=True)
    elif k == "cluster":
        c("ecs").delete_cluster(cluster=r.id)
    elif k == "state-machine":
        c("stepfunctions").delete_state_machine(stateMachineArn=r.attrs["arn"])
    elif k == "schedule-group":
        c("scheduler").delete_schedule_group(Name=r.id)
    elif k == "load-balancer":
        c("elbv2").delete_load_balancer(LoadBalancerArn=r.id)
    elif k == "target-group":
        c("elbv2").delete_target_group(TargetGroupArn=r.id)
    elif k == "db-instance":
        c("rds").delete_db_instance(DBInstanceIdentifier=r.id, SkipFinalSnapshot=True, DeleteAutomatedBackups=True)
    elif k == "db-automated-backup":
        c("rds").delete_db_instance_automated_backup(DbiResourceId=r.id)
    elif k == "db-snapshot":
        c("rds").delete_db_snapshot(DBSnapshotIdentifier=r.id)
    elif k == "db-subnet-group":
        c("rds").delete_db_subnet_group(DBSubnetGroupName=r.id)
    elif k == "db-parameter-group":
        c("rds").delete_db_parameter_group(DBParameterGroupName=r.id)
    elif k == "nat-gateway":
        c("ec2").delete_nat_gateway(NatGatewayId=r.id)
    elif k == "vpc-endpoint":
        c("ec2").delete_vpc_endpoints(VpcEndpointIds=[r.id])
    elif k == "elastic-ip":
        c("ec2").release_address(AllocationId=r.id)
    elif k == "network-interface":
        c("ec2").delete_network_interface(NetworkInterfaceId=r.id)
    elif k == "instance":
        c("ec2").terminate_instances(InstanceIds=[r.id])
    elif k == "ebs-volume":
        c("ec2").delete_volume(VolumeId=r.id)
    elif k == "ebs-snapshot":
        c("ec2").delete_snapshot(SnapshotId=r.id)
    elif k == "function":
        c("lambda").delete_function(FunctionName=r.id)
    elif k == "repository":
        c("ecr").delete_repository(repositoryName=r.id, force=True)
    elif k == "bucket":
        s3 = c("s3")
        for page in s3.get_paginator("list_object_versions").paginate(Bucket=r.id):
            objs = [{"Key": o["Key"], "VersionId": o["VersionId"]}
                    for o in page.get("Versions", []) + page.get("DeleteMarkers", [])]
            if objs:
                s3.delete_objects(Bucket=r.id, Delete={"Objects": objs})
        s3.delete_bucket(Bucket=r.id)
    elif k == "log-group":
        c("logs").delete_log_group(logGroupName=r.id)
    elif k == "secret":
        c("secretsmanager").delete_secret(SecretId=r.id, ForceDeleteWithoutRecovery=True)
    elif k == "queue":
        c("sqs").delete_queue(QueueUrl=r.attrs["url"])
    elif k == "topic":
        c("sns").delete_topic(TopicArn=r.id)
    elif k == "key":
        c("kms").schedule_key_deletion(KeyId=r.id, PendingWindowInDays=7)  # mandatory wait: listed by the audit
    elif k == "security-group":
        c("ec2").delete_security_group(GroupId=r.id)
    elif k == "subnet":
        c("ec2").delete_subnet(SubnetId=r.id)
    elif k == "route-table":
        c("ec2").delete_route_table(RouteTableId=r.id)
    elif k == "internet-gateway":
        ec2 = c("ec2")
        for a in ec2.describe_internet_gateways(InternetGatewayIds=[r.id])["InternetGateways"][0].get("Attachments", []):
            ec2.detach_internet_gateway(InternetGatewayId=r.id, VpcId=a["VpcId"])
        ec2.delete_internet_gateway(InternetGatewayId=r.id)
    elif k == "vpc":
        c("ec2").delete_vpc(VpcId=r.id)
    else:
        raise ValueError(f"no deletion for kind {k}")


def sweep(session, region: str, deployment_id: str, name_prefix: str | None = None, passes: int = 3) -> dict:
    """Delete the deployment's resources in dependency order; repeated passes for what was blocked."""
    deleted, failed = [], {}
    for _ in range(passes):
        inv = inventory.collect(session, region, deployment_id, name_prefix)
        pending = [r for r in inv.resources if r.state not in GONE]
        if not pending:
            break
        pending.sort(key=lambda r: SWEEP_ORDER.index(r.kind) if r.kind in SWEEP_ORDER else len(SWEEP_ORDER))
        for r in pending:
            try:
                _delete(session, region, r)
                deleted.append(r.summary())
                failed.pop(r.key(), None)
            except Exception as exc:  # noqa: BLE001  (retried next pass; reported if it persists)
                failed[r.key()] = f"{type(exc).__name__}: {exc}"[:300]
    # A failure counts only if the resource is still there (an automated backup, for example,
    # goes with its instance after the attempt on it failed).
    remaining = {r.key() for r in inventory.collect(session, region, deployment_id, name_prefix).resources
                 if r.state not in GONE}
    return {"deleted": deleted, "failed": {k: v for k, v in failed.items() if k in remaining}}




def audit(session, region: str, deployment_id: str, name_prefix: str | None = None) -> dict:
    inv = inventory.collect(session, region, deployment_id, name_prefix)
    residual = [r.summary() for r in inv.resources
                if r.state not in GONE and not (r.kind == "key" and r.state == "PendingDeletion")]
    waiting = [r.summary() for r in inv.resources if r.kind == "key" and r.state == "PendingDeletion"]
    return {"deployment_id": deployment_id, "region": region, "clean": not residual and not inv.errors,
            "residual": residual, "mandatory_waits": waiting, "listing_errors": inv.errors,
            "services_listed": list(inventory.Lister.SERVICES),
            # ADR 0014 D2: what was not read, by rule, and why (never silently dropped)
            "protected_not_read": inv.protected, "outside_campaign_space": inv.outside_campaign_space}


def dumps(obj) -> str:
    return json.dumps(obj, indent=2, default=str) + "\n"
