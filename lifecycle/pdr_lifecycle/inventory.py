"""Per-service inventory of one deployment's resources (ADR 0008 residual audit list).

Each lister reads one service and keeps only resources whose tags match the deployment
(tags.belongs); the filter is applied here, on what the API returned, so a foreign resource is
never part of a result. A lister that fails is recorded in `errors`: a service that could not be
read is never reported as clean.

RDS automated backups carry no tags; they are matched by the deployment's name prefix
(pdr-<env>-<experiment>-), the only kind matched by name.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from .tags import belongs, parse_time


@dataclass
class Resource:
    service: str
    kind: str
    id: str
    tags: dict
    state: str | None = None
    started_at: dt.datetime | None = None
    stopped_at: dt.datetime | None = None
    attrs: dict = field(default_factory=dict)

    def key(self) -> str:
        return f"{self.service}:{self.kind}:{self.id}"

    def summary(self) -> dict:
        return {"service": self.service, "kind": self.kind, "id": self.id, "state": self.state,
                "expires_at": self.tags.get("pdr:expires-at")}


@dataclass
class Inventory:
    resources: list[Resource] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)

    def of(self, kind: str) -> list[Resource]:
        return [r for r in self.resources if r.kind == kind]


def _tags(items) -> dict:
    """[{'Key': k, 'Value': v}] or [{'key':..., 'value':...}] or {k: v} -> {k: v}."""
    if isinstance(items, dict):
        return dict(items)
    out = {}
    for t in items or []:
        k = t.get("Key", t.get("key"))
        if k is not None:
            out[k] = t.get("Value", t.get("value", ""))
    return out


def _pages(client, op: str, key: str, **kw):
    if client.can_paginate(op):
        for page in client.get_paginator(op).paginate(**kw):
            yield from page.get(key, [])
    else:
        yield from getattr(client, op)(**kw).get(key, [])


class Lister:
    def __init__(self, session, region: str, deployment_id: str, name_prefix: str | None = None):
        self.session, self.region, self.dep, self.prefix = session, region, deployment_id, name_prefix

    def c(self, name: str):
        return self.session.client(name, region_name=self.region)

    def keep(self, tags: dict) -> bool:
        return belongs(tags, self.dep)

    # --- EC2 and VPC -------------------------------------------------------------------------
    def ec2(self) -> list[Resource]:
        ec2, out = self.c("ec2"), []
        simple = [("describe_nat_gateways", "NatGateways", "nat-gateway", "NatGatewayId", "State"),
                  ("describe_vpc_endpoints", "VpcEndpoints", "vpc-endpoint", "VpcEndpointId", "State"),
                  ("describe_vpcs", "Vpcs", "vpc", "VpcId", "State"),
                  ("describe_subnets", "Subnets", "subnet", "SubnetId", "State"),
                  ("describe_security_groups", "SecurityGroups", "security-group", "GroupId", None),
                  ("describe_internet_gateways", "InternetGateways", "internet-gateway", "InternetGatewayId", None),
                  ("describe_route_tables", "RouteTables", "route-table", "RouteTableId", None),
                  ("describe_volumes", "Volumes", "ebs-volume", "VolumeId", "State")]
        for op, key, kind, idk, statek in simple:
            for it in _pages(ec2, op, key):
                tags = _tags(it.get("Tags"))
                if not self.keep(tags):
                    continue
                if kind == "nat-gateway" and it.get("State") in ("deleted",):
                    continue
                attrs = {}
                if kind == "vpc-endpoint":
                    attrs = {"type": it.get("VpcEndpointType"), "subnets": len(it.get("SubnetIds", []))}
                # The VPC of an unnamed EC2 resource: the cleanup selects one only inside an eligible VPC.
                vpc_of = it.get("VpcId") or next((a.get("VpcId") for a in it.get("Attachments", []) if a.get("VpcId")), None)
                if vpc_of and kind != "vpc":
                    attrs["vpc_id"] = vpc_of
                if kind == "vpc":
                    attrs["is_default"] = bool(it.get("IsDefault"))
                if kind == "ebs-volume":
                    attrs = {"size_gb": it.get("Size")}
                out.append(Resource("ec2", kind, it[idk], tags, it.get(statek) if statek else None,
                                    parse_time(it.get("CreateTime") or it.get("CreationTimestamp")), attrs=attrs))
        for it in ec2.describe_addresses().get("Addresses", []):
            tags = _tags(it.get("Tags"))
            if self.keep(tags):
                out.append(Resource("ec2", "elastic-ip", it.get("AllocationId") or it["PublicIp"], tags, "allocated"))
        for it in _pages(ec2, "describe_network_interfaces", "NetworkInterfaces"):
            tags = _tags(it.get("TagSet"))
            if self.keep(tags):
                out.append(Resource("ec2", "network-interface", it["NetworkInterfaceId"], tags, it.get("Status"),
                                    attrs={"vpc_id": it.get("VpcId"), "requester_managed": bool(it.get("RequesterManaged")),
                                           "interface_type": it.get("InterfaceType")}))
        for it in _pages(ec2, "describe_snapshots", "Snapshots", OwnerIds=["self"]):
            tags = _tags(it.get("Tags"))
            if self.keep(tags):
                out.append(Resource("ec2", "ebs-snapshot", it["SnapshotId"], tags, it.get("State"),
                                    parse_time(it.get("StartTime")), attrs={"size_gb": it.get("VolumeSize")}))
        for res in _pages(ec2, "describe_instances", "Reservations"):
            for it in res.get("Instances", []):
                tags = _tags(it.get("Tags"))
                if self.keep(tags) and it["State"]["Name"] != "terminated":
                    out.append(Resource("ec2", "instance", it["InstanceId"], tags, it["State"]["Name"],
                                        parse_time(it.get("LaunchTime")), attrs={"type": it.get("InstanceType")}))
        return out

    def elbv2(self) -> list[Resource]:
        elb, out = self.c("elbv2"), []
        for kind, op, key, arnk in (("load-balancer", "describe_load_balancers", "LoadBalancers", "LoadBalancerArn"),
                                    ("target-group", "describe_target_groups", "TargetGroups", "TargetGroupArn")):
            items = list(_pages(elb, op, key))
            for i in range(0, len(items), 20):
                batch = items[i:i + 20]
                descs = elb.describe_tags(ResourceArns=[x[arnk] for x in batch])["TagDescriptions"]
                tagmap = {d["ResourceArn"]: _tags(d.get("Tags")) for d in descs}
                for x in batch:
                    tags = tagmap.get(x[arnk], {})
                    if self.keep(tags):
                        out.append(Resource("elbv2", kind, x[arnk], tags, (x.get("State") or {}).get("Code"),
                                            parse_time(x.get("CreatedTime")), attrs={"type": x.get("Type")}))
        return out

    # --- RDS ---------------------------------------------------------------------------------
    def rds(self) -> list[Resource]:
        rds, out = self.c("rds"), []
        for it in _pages(rds, "describe_db_instances", "DBInstances"):
            tags = _tags(it.get("TagList"))
            if self.keep(tags):
                out.append(Resource("rds", "db-instance", it["DBInstanceIdentifier"], tags, it.get("DBInstanceStatus"),
                                    parse_time(it.get("InstanceCreateTime")),
                                    attrs={"class": it.get("DBInstanceClass"), "multi_az": bool(it.get("MultiAZ")),
                                           "storage_gb": it.get("AllocatedStorage"), "arn": it.get("DBInstanceArn")}))
        for it in _pages(rds, "describe_db_snapshots", "DBSnapshots"):
            tags = _tags(it.get("TagList") or rds.list_tags_for_resource(ResourceName=it["DBSnapshotArn"])["TagList"])
            if self.keep(tags):
                out.append(Resource("rds", "db-snapshot", it["DBSnapshotIdentifier"], tags, it.get("Status"),
                                    parse_time(it.get("SnapshotCreateTime")),
                                    attrs={"type": it.get("SnapshotType"), "storage_gb": it.get("AllocatedStorage")}))
        for op, key, kind, idk, arnk in (("describe_db_subnet_groups", "DBSubnetGroups", "db-subnet-group",
                                          "DBSubnetGroupName", "DBSubnetGroupArn"),
                                         ("describe_db_parameter_groups", "DBParameterGroups", "db-parameter-group",
                                          "DBParameterGroupName", "DBParameterGroupArn")):
            for it in _pages(rds, op, key):
                tags = _tags(rds.list_tags_for_resource(ResourceName=it[arnk])["TagList"])
                if self.keep(tags):
                    out.append(Resource("rds", kind, it[idk], tags))
        if self.prefix:
            for it in _pages(rds, "describe_db_instance_automated_backups", "DBInstanceAutomatedBackups"):  # A-78: every page
                if it.get("DBInstanceIdentifier", "").startswith(self.prefix + "-"):
                    out.append(Resource("rds", "db-automated-backup", it.get("DbiResourceId", it["DBInstanceIdentifier"]),
                                        {}, it.get("Status"), attrs={"instance": it["DBInstanceIdentifier"],
                                                                     "matched_by": "name prefix (untaggable)"}))
        return out

    # --- Containers and compute ---------------------------------------------------------------
    def ecs(self) -> list[Resource]:
        ecs, out = self.c("ecs"), []
        clusters = list(_pages(ecs, "list_clusters", "clusterArns"))
        for i in range(0, len(clusters), 100):
            for cl in ecs.describe_clusters(clusters=clusters[i:i + 100], include=["TAGS"])["clusters"]:
                tags = _tags(cl.get("tags"))
                if self.keep(tags):
                    out.append(Resource("ecs", "cluster", cl["clusterArn"], tags, cl.get("status")))
        for cl in clusters:
            for status in ("RUNNING", "STOPPED"):
                arns = list(_pages(ecs, "list_tasks", "taskArns", cluster=cl, desiredStatus=status))
                for i in range(0, len(arns), 100):
                    for t in ecs.describe_tasks(cluster=cl, tasks=arns[i:i + 100], include=["TAGS"])["tasks"]:
                        tags = _tags(t.get("tags"))
                        if not self.keep(tags):
                            continue
                        arch = next((a.get("value") for a in t.get("attributes") or []
                                     if a.get("name") == "ecs.cpu-architecture"), None)
                        if not t.get("cpu") or not t.get("memory") or arch is None:  # from the task definition
                            try:
                                td = ecs.describe_task_definition(taskDefinition=t["taskDefinitionArn"])["taskDefinition"]
                            except Exception:  # noqa: BLE001  (deleted: size unknown, priced as x86 with 0 cpu)
                                td = {}
                            t = {**t, "cpu": t.get("cpu") or td.get("cpu"), "memory": t.get("memory") or td.get("memory")}
                            arch = arch or (td.get("runtimePlatform") or {}).get("cpuArchitecture", "").lower() or None
                        out.append(Resource("ecs", "task", t["taskArn"], tags, t.get("lastStatus"),
                                            parse_time(t.get("startedAt") or t.get("createdAt")),
                                            parse_time(t.get("stoppedAt")),
                                            attrs={"cluster": cl, "cpu": int(t.get("cpu") or 0),
                                                   "memory_mb": int(t.get("memory") or 0),
                                                   # unknown architecture priced as x86 (the dearer)
                                                   "arch": "arm" if arch == "arm64" else "x86"}))
            for svc in _pages(ecs, "list_services", "serviceArns", cluster=cl):
                d = ecs.describe_services(cluster=cl, services=[svc], include=["TAGS"])["services"][0]
                tags = _tags(d.get("tags"))
                if self.keep(tags):
                    out.append(Resource("ecs", "service", svc, tags, d.get("status"), attrs={"cluster": cl}))
        return out

    def ecr(self) -> list[Resource]:
        ecr, out = self.c("ecr"), []
        for r in _pages(ecr, "describe_repositories", "repositories"):
            tags = _tags(ecr.list_tags_for_resource(resourceArn=r["repositoryArn"]).get("tags"))
            if self.keep(tags):
                out.append(Resource("ecr", "repository", r["repositoryName"], tags))
        return out

    def awslambda(self) -> list[Resource]:
        lam, out = self.c("lambda"), []
        for f in _pages(lam, "list_functions", "Functions"):
            tags = lam.list_tags(Resource=f["FunctionArn"]).get("Tags", {})
            if self.keep(tags):
                out.append(Resource("lambda", "function", f["FunctionName"], tags))
        return out

    # --- Storage and data ----------------------------------------------------------------------
    def s3(self) -> list[Resource]:
        s3, out = self.c("s3"), []
        for b in s3.list_buckets().get("Buckets", []):
            try:
                tags = _tags(s3.get_bucket_tagging(Bucket=b["Name"]).get("TagSet"))
            except s3.exceptions.ClientError as exc:
                if exc.response["Error"]["Code"] in ("NoSuchTagSet", "NoSuchTagSetError", "AccessDenied"):
                    continue  # untagged (or not ours to read): never listed
                raise
            if not self.keep(tags):
                continue
            size = objects = 0
            for o in _pages(s3, "list_object_versions", "Versions", Bucket=b["Name"]):
                size, objects = size + o.get("Size", 0), objects + 1
            out.append(Resource("s3", "bucket", b["Name"], tags, None, parse_time(b.get("CreationDate")),
                                attrs={"bytes": size, "objects": objects}))
        return out

    def logs(self) -> list[Resource]:
        logs, out = self.c("logs"), []
        for g in _pages(logs, "describe_log_groups", "logGroups"):
            tags = logs.list_tags_log_group(logGroupName=g["logGroupName"]).get("tags", {})
            if self.keep(tags):
                out.append(Resource("logs", "log-group", g["logGroupName"], tags,
                                    attrs={"bytes": g.get("storedBytes", 0)}))
        return out

    def secrets(self) -> list[Resource]:
        sm, out = self.c("secretsmanager"), []
        for s in _pages(sm, "list_secrets", "SecretList"):
            tags = _tags(s.get("Tags"))
            if self.keep(tags):
                out.append(Resource("secretsmanager", "secret", s["Name"], tags))
        return out

    # --- Orchestration and messaging -------------------------------------------------------------
    def states(self) -> list[Resource]:
        sfn, out = self.c("stepfunctions"), []
        for m in _pages(sfn, "list_state_machines", "stateMachines"):
            tags = _tags(sfn.list_tags_for_resource(resourceArn=m["stateMachineArn"]).get("tags"))
            if self.keep(tags):
                running = list(_pages(sfn, "list_executions", "executions", stateMachineArn=m["stateMachineArn"],
                                      statusFilter="RUNNING"))
                out.append(Resource("stepfunctions", "state-machine", m["name"], tags,
                                    attrs={"arn": m["stateMachineArn"], "running_executions": len(running)}))
        return out

    def scheduler(self) -> list[Resource]:
        sch, out = self.c("scheduler"), []
        for g in _pages(sch, "list_schedule_groups", "ScheduleGroups"):
            tags = _tags(sch.list_tags_for_resource(ResourceArn=g["Arn"]).get("Tags"))
            if self.keep(tags):
                out.append(Resource("scheduler", "schedule-group", g["Name"], tags, g.get("State")))
        return out

    def messaging(self) -> list[Resource]:
        sqs, sns, out = self.c("sqs"), self.c("sns"), []
        for url in sqs.list_queues().get("QueueUrls", []):
            tags = sqs.list_queue_tags(QueueUrl=url).get("Tags", {})
            if self.keep(tags):
                out.append(Resource("sqs", "queue", url.rsplit("/", 1)[-1], tags, attrs={"url": url}))
        for t in _pages(sns, "list_topics", "Topics"):
            tags = _tags(sns.list_tags_for_resource(ResourceArn=t["TopicArn"]).get("Tags"))
            if self.keep(tags):
                out.append(Resource("sns", "topic", t["TopicArn"], tags))
        return out

    def kms(self) -> list[Resource]:
        kms, out = self.c("kms"), []
        for k in _pages(kms, "list_keys", "Keys"):
            meta = kms.describe_key(KeyId=k["KeyId"])["KeyMetadata"]
            if meta.get("KeyManager") != "CUSTOMER" or meta.get("KeyState") == "PendingDeletion":
                continue
            tags = _tags(kms.list_resource_tags(KeyId=k["KeyId"]).get("Tags"))
            if self.keep(tags):
                out.append(Resource("kms", "key", k["KeyId"], tags, meta.get("KeyState")))
        return out

    SERVICES = ("ec2", "elbv2", "rds", "ecs", "ecr", "awslambda", "s3", "logs", "secrets", "states", "scheduler",
                "messaging", "kms")


def collect(session, region: str, deployment_id: str, name_prefix: str | None = None,
            services: tuple[str, ...] = Lister.SERVICES) -> Inventory:
    lister, inv = Lister(session, region, deployment_id, name_prefix), Inventory()
    for name in services:
        try:
            inv.resources.extend(getattr(lister, name)())
        except Exception as exc:  # noqa: BLE001  (recorded: an unreadable service is never "clean")
            inv.errors[name] = f"{type(exc).__name__}: {exc}"[:500]
    return inv


def as_dict(inv: Inventory) -> dict[str, Any]:
    return {"resources": [r.summary() for r in inv.resources], "errors": inv.errors}
