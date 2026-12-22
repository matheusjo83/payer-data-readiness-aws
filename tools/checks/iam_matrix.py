#!/usr/bin/env python3
"""AWS calls against IAM permissions, offline (ADR 0014 D2 and the cross-cutting review).

Each row names a code path or Terraform operation, the AWS API, the IAM action, the role that
makes the call, a representative resource ARN (placeholder account), the request context, why
the call is needed, the expected decision and the decision of tools/checks/iam_eval.py on the
rendered policies (infra/terraform/modules/iam-guardrails/rendered-policies.json).

Sources of the rows:
- lifecycle code (inventory, deletion, cleanup probes, the run stages): the calls are extracted
  from the code by AST (`extract_calls`), and tests/test_iam_matrix.py fails when a call has no row;
- the campaign root: every resource type, with the API operations of AWS provider 6.75.0 for
  create, read and delete (from the provider source for SNS, the S3 bucket configuration
  resources and ECS capacity providers; otherwise the provider's documented calls: a
  hypothesis until the authenticated validation, labelled `basis` in each row).

    python tools/checks/iam_matrix.py [--markdown] [--only-c1]
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.checks import iam_eval

RENDERED = ROOT / "infra/terraform/modules/iam-guardrails/rendered-policies.json"
A, R = "111111111111", "us-east-1"
DEP, PFX = "smoke-12131709-1158", "pdr-smoke-12131709-1158"
PROJECT = "payer-data-readiness"
ROLE_ARN = "arn:aws:iam::111111111111:role/pdr/pdr-github-{role}"
BOUNDARY = "arn:aws:iam::111111111111:policy/pdr/pdr-boundary"

# Representative resources of one C1 deployment (names as the modules build them).
ARN = {
    "vpc": f"arn:aws:ec2:{R}:{A}:vpc/vpc-0a1b2c3d4e5f60718", "subnet": f"arn:aws:ec2:{R}:{A}:subnet/subnet-0a1b2c3d4e5f60718",
    "igw": f"arn:aws:ec2:{R}:{A}:internet-gateway/igw-0a1b2c3d4e5f60718",
    "rtb": f"arn:aws:ec2:{R}:{A}:route-table/rtb-0a1b2c3d4e5f60718", "sg": f"arn:aws:ec2:{R}:{A}:security-group/sg-0a1b2c3d4e5f60718",
    "sgr": f"arn:aws:ec2:{R}:{A}:security-group-rule/sgr-0a1b2c3d4e5f60718",
    "vpce": f"arn:aws:ec2:{R}:{A}:vpc-endpoint/vpce-0a1b2c3d4e5f60718", "eip": f"arn:aws:ec2:{R}:{A}:elastic-ip/eipalloc-0a1b2c3d4e5f6071",
    "nat": f"arn:aws:ec2:{R}:{A}:natgateway/nat-0a1b2c3d4e5f60718",
    "bucket": f"arn:aws:s3:::{PFX}-in-20261213170900000000000001", "objects": f"arn:aws:s3:::{PFX}-in-20261213170900000000000001/x",
    "ev_bucket": f"arn:aws:s3:::{PFX}-ev-20261213170900000000000002", "ev_objects": f"arn:aws:s3:::{PFX}-ev-20261213170900000000000002/evidence/x",
    "secret": f"arn:aws:secretsmanager:{R}:{A}:secret:{PFX}/smart/writer-AbCdEf",
    "rds_secret": f"arn:aws:secretsmanager:{R}:{A}:secret:rds!db-0a1b2c3d-AbCdEf",
    "role": f"arn:aws:iam::111111111111:role/pdr/{PFX}-states", "exec_role": f"arn:aws:iam::111111111111:role/pdr/{PFX}-exec-pipeline",
    "task_role": f"arn:aws:iam::111111111111:role/pdr/{PFX}-task-pipeline",
    "db": f"arn:aws:rds:{R}:{A}:db:{PFX}-legacy", "subgrp": f"arn:aws:rds:{R}:{A}:subgrp:{PFX}", "pg": f"arn:aws:rds:{R}:{A}:pg:{PFX}-legacy",
    "cluster": f"arn:aws:ecs:{R}:{A}:cluster/{PFX}", "taskdef": f"arn:aws:ecs:{R}:{A}:task-definition/{PFX}-pipeline:1",
    "task": f"arn:aws:ecs:{R}:{A}:task/{PFX}/0123456789abcdef0123456789abcdef",
    "service": f"arn:aws:ecs:{R}:{A}:service/{PFX}/api",
    "loggroup": f"arn:aws:logs:{R}:{A}:log-group:/pdr/{PFX}/pipeline",
    "topic": f"arn:aws:sns:{R}:{A}:{PFX}-alerts", "guard_topic": f"arn:aws:sns:{R}:{A}:pdr-guardrails-alerts",
    "other_topic": f"arn:aws:sns:{R}:{A}:other-alerts",
    "statemachine": f"arn:aws:states:{R}:{A}:stateMachine:{PFX}-pipeline",
    "execution": f"arn:aws:states:{R}:{A}:execution:{PFX}-pipeline:smoke-pipeline-1",
    "schedule": f"arn:aws:scheduler:{R}:{A}:schedule/default/{PFX}-nightly",
    "schedule_group": f"arn:aws:scheduler:{R}:{A}:schedule-group/{PFX}",
    "repo": f"arn:aws:ecr:{R}:{A}:repository/{PFX}/pipeline",
    "lb": f"arn:aws:elasticloadbalancing:{R}:{A}:loadbalancer/app/{PFX}/0123456789abcdef",
    "tg": f"arn:aws:elasticloadbalancing:{R}:{A}:targetgroup/{PFX}-api/0123456789abcdef",
    "listener": f"arn:aws:elasticloadbalancing:{R}:{A}:listener/app/{PFX}/0123456789abcdef/0123456789abcdef",
    "function": f"arn:aws:lambda:{R}:{A}:function:{PFX}-step", "watchdog": f"arn:aws:lambda:{R}:{A}:function:pdr-watchdog",
    "watchdog_logs": f"arn:aws:logs:{R}:{A}:log-group:/aws/lambda/pdr-watchdog",
    "key": f"arn:aws:kms:{R}:{A}:key/0a1b2c3d-1111-2222-3333-4444abcdef00",
    "queue": f"arn:aws:sqs:{R}:{A}:{PFX}-work",
    "registry": f"arn:aws:s3:::pdr-tfstate-{A}/registry/deployments.json",
    "image_repo": f"arn:aws:ecr:{R}:{A}:repository/pdr-images/pipeline",
    "volume": f"arn:aws:ec2:{R}:{A}:volume/vol-0a1b2c3d4e5f60718", "instance": f"arn:aws:ec2:{R}:{A}:instance/i-0a1b2c3d4e5f60718",
    "eni": f"arn:aws:ec2:{R}:{A}:network-interface/eni-0a1b2c3d4e5f60718",
    "snapshot": f"arn:aws:ec2:{R}::snapshot/snap-0a1b2c3d4e5f60718", "db_snapshot": f"arn:aws:rds:{R}:{A}:snapshot:{PFX}-legacy-final",
    "db_backup": f"arn:aws:rds:{R}:{A}:auto-backup:ab-0a1b2c3d4e5f6071",
    "*": "*",
}

CAMPAIGN_TAGS = {"pdr:project": PROJECT, "pdr:deployment-id": DEP, "Name": f"{PFX}-x"}


def ctx_tagged(**extra) -> dict:
    """An existing campaign resource (tags from the provider's default_tags)."""
    return {"aws:RequestedRegion": R, **{f"aws:ResourceTag/{k}": v for k, v in CAMPAIGN_TAGS.items()}, **extra}


def ctx_create(**extra) -> dict:
    """A creating call that carries the deployment's tags (tag on create)."""
    tags = {"pdr:project": PROJECT, "pdr:deployment-id": DEP, "pdr:expires-at": "2026-12-14T05:00:00Z"}
    return {"aws:RequestedRegion": R, **{f"aws:RequestTag/{k}": v for k, v in tags.items()}, "aws:TagKeys": sorted(tags), **extra}


# ADR 0015: services that authorize tagging at creation put the request's tags in aws:ResourceTag/*
# (measured in C1 rc.2 cycle 1 for IAM, Logs, Secrets Manager, RDS, ECS and SNS; modelled the same,
# conservatively, for every other service whose creating call needs its tag action). EC2 (tags in
# TagSpecifications, ec2:CreateTags with ec2:CreateAction) and S3 (bucket, then tagging) were
# measured without them and keep ctx_create.
TAG_ON_CREATE_MEASURED = ("iam", "logs", "secretsmanager", "rds", "ecs", "sns")
TAG_ON_CREATE_MODELLED = ("states", "ecr", "lambda", "scheduler", "elasticloadbalancing")


def ctx_create_tagged(**extra) -> dict:
    """A creating call of a tag-on-create service: request tags, and the same tags as resource tags."""
    c = ctx_create(**extra)
    return {**c, **{k.replace("aws:RequestTag/", "aws:ResourceTag/"): v for k, v in c.items() if k.startswith("aws:RequestTag/")}}


def ctx_plain(**extra) -> dict:
    return {"aws:RequestedRegion": R, **extra}


@dataclass
class Row:
    path: str            # code path or Terraform operation
    service: str
    api: str
    action: str
    role: str
    resource: str        # key of ARN
    ctx: dict
    need: str            # why the call is made
    expected: str        # allow | deny (explicit or implicit) | not-required
    basis: str = "code"  # code | provider-source | provider-docs (hypothesis) | aws-docs
    c1: bool = True      # the C1 smoke profile makes this call
    decision: str = ""
    by: tuple = field(default_factory=tuple)

    def evaluate(self, rendered: dict) -> None:
        ctx = {"aws:PrincipalArn": ROLE_ARN.format(role=self.role), **self.ctx}
        d = iam_eval.evaluate(iam_eval.role_policies(rendered, self.role), self.action, ARN[self.resource], ctx)
        self.decision, self.by = d.result, d.by

    @property
    def ok(self) -> bool:
        if self.expected == "allow":
            return self.decision == iam_eval.ALLOW
        if self.expected == "deny":
            return self.decision != iam_eval.ALLOW
        return True  # not-required: recorded, not asserted


# --- 1. Lifecycle code: (service, boto3 operation) -> IAM action, resource, context ------------
# A row per call the code makes; the roles that run each module come from the workflows
# (campaign.yml: destroy and reconcile run as cleanup, audit as audit; cleanup.yml as cleanup).
INVENTORY_ROLES = ("cleanup", "audit")

OPS = {
    # service, operation: (IAM action, resource key, context kind)
    ("ec2", "describe_nat_gateways"): ("ec2:DescribeNatGateways", "*", "plain"),
    ("ec2", "describe_vpc_endpoints"): ("ec2:DescribeVpcEndpoints", "*", "plain"),
    ("ec2", "describe_vpcs"): ("ec2:DescribeVpcs", "*", "plain"),
    ("ec2", "describe_subnets"): ("ec2:DescribeSubnets", "*", "plain"),
    ("ec2", "describe_security_groups"): ("ec2:DescribeSecurityGroups", "*", "plain"),
    ("ec2", "describe_internet_gateways"): ("ec2:DescribeInternetGateways", "*", "plain"),
    ("ec2", "describe_route_tables"): ("ec2:DescribeRouteTables", "*", "plain"),
    ("ec2", "describe_volumes"): ("ec2:DescribeVolumes", "*", "plain"),
    ("ec2", "describe_addresses"): ("ec2:DescribeAddresses", "*", "plain"),
    ("ec2", "describe_network_interfaces"): ("ec2:DescribeNetworkInterfaces", "*", "plain"),
    ("ec2", "describe_snapshots"): ("ec2:DescribeSnapshots", "*", "plain"),
    ("ec2", "describe_instances"): ("ec2:DescribeInstances", "*", "plain"),
    ("elbv2", "describe_load_balancers"): ("elasticloadbalancing:DescribeLoadBalancers", "*", "plain"),
    ("elbv2", "describe_target_groups"): ("elasticloadbalancing:DescribeTargetGroups", "*", "plain"),
    ("elbv2", "describe_tags"): ("elasticloadbalancing:DescribeTags", "*", "plain"),
    ("rds", "describe_db_instances"): ("rds:DescribeDBInstances", "db", "tagged"),
    ("rds", "describe_db_snapshots"): ("rds:DescribeDBSnapshots", "db_snapshot", "tagged"),
    ("rds", "list_tags_for_resource"): ("rds:ListTagsForResource", "subgrp", "tagged"),
    ("rds", "describe_db_subnet_groups"): ("rds:DescribeDBSubnetGroups", "subgrp", "tagged"),
    ("rds", "describe_db_parameter_groups"): ("rds:DescribeDBParameterGroups", "pg", "tagged"),
    ("rds", "describe_db_instance_automated_backups"): ("rds:DescribeDBInstanceAutomatedBackups", "db_backup", "plain"),
    ("ecs", "list_clusters"): ("ecs:ListClusters", "*", "plain"),
    ("ecs", "describe_clusters"): ("ecs:DescribeClusters", "cluster", "tagged"),
    # ListTasks and ListServices are not scoped to the cluster ARN in IAM: the policy grants them on
    # "*" and IAM's simulator denies them on a cluster ARN (run on 2d31add).
    ("ecs", "list_tasks"): ("ecs:ListTasks", "*", "plain"),
    ("ecs", "describe_tasks"): ("ecs:DescribeTasks", "task", "tagged"),
    ("ecs", "describe_task_definition"): ("ecs:DescribeTaskDefinition", "*", "plain"),
    ("ecs", "list_services"): ("ecs:ListServices", "*", "plain"),
    ("ecs", "describe_services"): ("ecs:DescribeServices", "service", "tagged"),
    ("ecr", "describe_repositories"): ("ecr:DescribeRepositories", "repo", "tagged"),
    ("ecr", "list_tags_for_resource"): ("ecr:ListTagsForResource", "repo", "tagged"),
    ("lambda", "list_functions"): ("lambda:ListFunctions", "*", "plain"),
    ("lambda", "list_tags"): ("lambda:ListTags", "function", "tagged"),
    ("lambda", "get_function"): ("lambda:GetFunction", "function", "tagged"),
    ("s3", "list_buckets"): ("s3:ListAllMyBuckets", "*", "plain"),
    ("s3", "get_bucket_tagging"): ("s3:GetBucketTagging", "bucket", "plain"),
    ("s3", "list_object_versions"): ("s3:ListBucketVersions", "bucket", "plain"),
    ("s3", "head_bucket"): ("s3:ListBucket", "bucket", "plain"),
    ("logs", "describe_log_groups"): ("logs:DescribeLogGroups", "*", "plain"),
    ("logs", "list_tags_for_resource"): ("logs:ListTagsForResource", "loggroup", "tagged"),
    ("secretsmanager", "list_secrets"): ("secretsmanager:ListSecrets", "*", "plain"),
    ("secretsmanager", "describe_secret"): ("secretsmanager:DescribeSecret", "secret", "tagged"),
    ("stepfunctions", "list_state_machines"): ("states:ListStateMachines", "*", "plain"),
    ("stepfunctions", "list_tags_for_resource"): ("states:ListTagsForResource", "statemachine", "tagged"),
    ("stepfunctions", "list_executions"): ("states:ListExecutions", "statemachine", "tagged"),
    ("stepfunctions", "describe_state_machine"): ("states:DescribeStateMachine", "statemachine", "tagged"),
    ("scheduler", "list_schedule_groups"): ("scheduler:ListScheduleGroups", "*", "plain"),
    ("scheduler", "list_tags_for_resource"): ("scheduler:ListTagsForResource", "schedule_group", "plain"),
    ("scheduler", "get_schedule_group"): ("scheduler:GetScheduleGroup", "schedule_group", "plain"),
    ("sqs", "list_queues"): ("sqs:ListQueues", "*", "plain"),
    ("sqs", "list_queue_tags"): ("sqs:ListQueueTags", "queue", "plain"),
    ("sns", "list_topics"): ("sns:ListTopics", "*", "plain"),
    ("sns", "list_tags_for_resource"): ("sns:ListTagsForResource", "topic", "tagged"),
    ("kms", "list_keys"): ("kms:ListKeys", "*", "plain"),
    ("kms", "describe_key"): ("kms:DescribeKey", "key", "plain"),
    ("kms", "list_resource_tags"): ("kms:ListResourceTags", "key", "plain"),
}

# Deletions of lifecycle/pdr_lifecycle/teardown.py (the sweep), run by the cleanup role. A kind
# no campaign principal can create is "not-required": the row records the decision only.
DELETES = {
    ("ecs", "stop_task"): ("ecs:StopTask", "task", "allow", "tasks started by the run role"),
    ("ecs", "delete_service"): ("ecs:DeleteService", "service", "not-required", "no role creates ECS services (no aws_ecs_service)"),
    ("ecs", "delete_cluster"): ("ecs:DeleteCluster", "cluster", "allow", "campaign cluster"),
    ("stepfunctions", "delete_state_machine"): ("states:DeleteStateMachine", "statemachine", "allow", "campaign state machines"),
    ("scheduler", "delete_schedule_group"): ("scheduler:DeleteScheduleGroup", "schedule_group", "not-required", "the campaign creates no schedule group"),
    ("elbv2", "delete_load_balancer"): ("elasticloadbalancing:DeleteLoadBalancer", "lb", "not-required", "ALB profiles only (enable_alb), not C1"),
    ("elbv2", "delete_target_group"): ("elasticloadbalancing:DeleteTargetGroup", "tg", "not-required", "ALB profiles only (enable_alb), not C1"),
    ("rds", "delete_db_instance"): ("rds:DeleteDBInstance", "db", "allow", "campaign databases"),
    ("rds", "delete_db_instance_automated_backup"): ("rds:DeleteDBInstanceAutomatedBackup", "db_backup", "not-required", "ephemeral databases delete their automated backups (delete_automated_backups)"),
    ("rds", "delete_db_snapshot"): ("rds:DeleteDBSnapshot", "db_snapshot", "not-required", "ephemeral databases skip the final snapshot"),
    ("rds", "delete_db_subnet_group"): ("rds:DeleteDBSubnetGroup", "subgrp", "allow", "campaign subnet group"),
    ("rds", "delete_db_parameter_group"): ("rds:DeleteDBParameterGroup", "pg", "allow", "campaign parameter groups"),
    ("ec2", "delete_nat_gateway"): ("ec2:DeleteNatGateway", "nat", "allow", "NAT profiles (enable_nat); F-12 tag checks"),
    ("ec2", "delete_vpc_endpoints"): ("ec2:DeleteVpcEndpoints", "vpce", "allow", "the S3 gateway endpoint; F-12 tag checks"),
    ("ec2", "release_address"): ("ec2:ReleaseAddress", "eip", "allow", "NAT profiles (enable_nat)"),
    ("ec2", "delete_network_interface"): ("ec2:DeleteNetworkInterface", "eni", "not-required", "task interfaces are requester-managed and removed by AWS"),
    ("ec2", "terminate_instances"): ("ec2:TerminateInstances", "instance", "not-required", "no role starts instances"),
    ("ec2", "delete_volume"): ("ec2:DeleteVolume", "volume", "not-required", "no role creates volumes"),
    ("ec2", "delete_snapshot"): ("ec2:DeleteSnapshot", "snapshot", "not-required", "no role creates snapshots"),
    ("lambda", "delete_function"): ("lambda:DeleteFunction", "function", "allow", "campaign functions (pdr-<env>-*)"),
    ("ecr", "delete_repository"): ("ecr:DeleteRepository", "repo", "allow", "campaign repositories (without the persistent registry)"),
    ("s3", "list_object_versions"): ("s3:ListBucketVersions", "bucket", "allow", "empty a versioned campaign bucket"),
    ("s3", "delete_objects"): ("s3:DeleteObjectVersion", "objects", "allow", "empty a versioned campaign bucket"),
    ("s3", "delete_bucket"): ("s3:DeleteBucket", "bucket", "allow", "campaign buckets"),
    ("logs", "delete_log_group"): ("logs:DeleteLogGroup", "loggroup", "allow", "campaign log groups"),
    ("secretsmanager", "delete_secret"): ("secretsmanager:DeleteSecret", "secret", "allow", "SMART key secrets"),
    ("sqs", "delete_queue"): ("sqs:DeleteQueue", "queue", "not-required", "no role creates queues"),
    ("sns", "delete_topic"): ("sns:DeleteTopic", "topic", "allow", "the campaign alert topic (D2c)"),
    ("kms", "schedule_key_deletion"): ("kms:ScheduleKeyDeletion", "key", "not-required", "no role creates keys"),
    ("ec2", "delete_security_group"): ("ec2:DeleteSecurityGroup", "sg", "allow", "campaign security groups"),
    ("ec2", "delete_subnet"): ("ec2:DeleteSubnet", "subnet", "allow", "campaign subnets"),
    ("ec2", "delete_route_table"): ("ec2:DeleteRouteTable", "rtb", "allow", "campaign route tables"),
    ("ec2", "detach_internet_gateway"): ("ec2:DetachInternetGateway", "igw", "allow", "campaign internet gateway"),
    ("ec2", "delete_internet_gateway"): ("ec2:DeleteInternetGateway", "igw", "allow", "campaign internet gateway"),
    ("ec2", "delete_vpc"): ("ec2:DeleteVpc", "vpc", "allow", "campaign VPC"),
}

# The run role's calls (smoke, benchmark, export; campaign.py and the Evidence Collector).
RUN_OPS = {
    ("s3", "get_object"): ("s3:GetObject", "registry", "allow", "registry entry check"),
    ("s3", "upload_file"): ("s3:PutObject", "ev_objects", "allow", "evidence package upload"),
    ("s3", "list_objects_v2"): ("s3:ListBucket", "ev_bucket", "allow", "evidence verification"),
    ("s3", "download_file"): ("s3:GetObject", "ev_objects", "allow", "evidence verification"),
    ("resourcegroupstaggingapi", "get_resources"): ("tag:GetResources", "*", "allow", "find the evidence bucket by tags"),
    ("stepfunctions", "list_state_machines"): ("states:ListStateMachines", "*", "allow", "find the campaign state machines"),
    ("stepfunctions", "start_execution"): ("states:StartExecution", "statemachine", "allow", "run a step"),
    ("stepfunctions", "describe_execution"): ("states:DescribeExecution", "execution", "allow", "wait for a step"),
    ("stepfunctions", "get_execution_history"): ("states:GetExecutionHistory", "execution", "allow", "orchestration evidence"),
    ("logs", "describe_log_groups"): ("logs:DescribeLogGroups", "*", "allow", "step log evidence"),
    ("logs", "filter_log_events"): ("logs:FilterLogEvents", "loggroup", "allow", "step log evidence"),
}

# 0.8-24: the deploy job uploads the workload's inputs, the smoke job checks them (tools/inputs/campaign.py).
INPUT_OPS = {
    "inputs-upload": ("deploy", {("s3", "put_object"): ("s3:PutObject", "objects", "allow", "upload the workload inputs")}),
    "inputs-verify": ("run", {("s3", "head_object"): ("s3:GetObject", "objects", "allow", "check the inputs' S3 checksums")}),
    # 0.8-93: the PostgreSQL version RDS really created, before anything is processed
    "databases": ("deploy", {("rds", "describe_db_instances"): ("rds:DescribeDBInstances", "db", "allow",
                                                                "read the provisioned database version")}),
}

CTX = {"plain": ctx_plain, "tagged": ctx_tagged}


def _f12_ctx() -> dict:
    return ctx_tagged(**{"aws:ResourceTag/Name": f"{PFX}-s3"})


def code_rows() -> list[Row]:
    """One row per call the code makes (extracted by AST), per role that runs that code."""
    calls, rows = code_calls(), []
    for source, roles in (("inventory", INVENTORY_ROLES), ("probe", ("cleanup",))):
        for svc, op in sorted(calls[source]):
            action, res, kind = OPS[(svc, op)]
            for role in roles:
                rows.append(Row(f"{source} {svc}.{op}", svc, op, action, role, res, CTX[kind](),
                                "residual inventory (fail closed)" if source == "inventory" else "state probe (fail closed)", "allow"))
    for svc, op in sorted(calls["sweep"]):
        if (svc, op) in OPS:  # a read inside the sweep (internet gateway attachments)
            action, res, kind = OPS[(svc, op)]
            rows.append(Row(f"sweep {svc}.{op}", svc, op, action, "cleanup", res, CTX[kind](), "sweep read", "allow"))
            continue
        action, res, expected, need = DELETES[(svc, op)]
        ctx = _f12_ctx() if action in ("ec2:DeleteVpcEndpoints", "ec2:DeleteNatGateway") else ctx_tagged()
        rows.append(Row(f"sweep {svc}.{op}", svc, op, action, "cleanup", res, ctx, need, expected,
                        c1=expected == "allow" and res not in ("nat", "eip", "repo", "function")))
    for svc, op in sorted(calls["run"] | calls["collector"]):
        action, res, expected, need = RUN_OPS[(svc, op)]
        rows.append(Row(f"run stages {svc}.{op}", svc, op, action, "run", res, ctx_plain(), need, expected))
    for source, (role, ops) in INPUT_OPS.items():
        for svc, op in sorted(calls[source]):
            action, res, expected, need = ops[(svc, op)]
            rows.append(Row(f"{source} {svc}.{op}", svc, op, action, role, res, ctx_plain(), need, expected))
    # The negative rows that justify the code's choices (ADR 0014 D2a, D2b).
    rows += [
        Row("inventory skips the watchdog's tags", "lambda", "list_tags", "lambda:ListTags", role, "watchdog",
            ctx_plain(), "guardrail Deny on pdr-watchdog* (kept): the code identifies it instead", "deny")
        for role in INVENTORY_ROLES
    ]
    rows += [
        Row("no KMS or SQS listing outside the inventory roles", svc, op, act, role, "*", ctx_plain(),
            "least privilege", "deny")
        for role in ("deploy", "run", "publish") for svc, op, act in (("kms", "list_keys", "kms:ListKeys"),
                                                                      ("sqs", "list_queues", "sqs:ListQueues"))
    ]
    rows += [Row("no KMS or SQS write", "kms", op, act, role, "key", ctx_plain(), "least privilege", "deny")
             for role in ("deploy", "cleanup", "audit", "run", "publish")
             for op, act in (("create_key", "kms:CreateKey"), ("decrypt", "kms:Decrypt"), ("schedule_key_deletion", "kms:ScheduleKeyDeletion"))]
    rows += [Row("no SQS write", "sqs", "create_queue", "sqs:CreateQueue", role, "queue", ctx_plain(), "least privilege", "deny")
             for role in ("deploy", "cleanup", "audit", "run", "publish")]
    rows += [Row("guardrails topic stays protected", "sns", op, act, role, "guard_topic", ctx_plain(), "DenyAlertTopicChanges", "deny")
             for role in ("deploy", "cleanup", "audit", "run", "publish")
             for op, act in (("delete_topic", "sns:DeleteTopic"), ("set_topic_attributes", "sns:SetTopicAttributes"),
                             ("subscribe", "sns:Subscribe"), ("tag_resource", "sns:TagResource"),
                             ("untag_resource", "sns:UntagResource"), ("add_permission", "sns:AddPermission"))]
    # The listings return every resource in the account, permanent ones included, and the inventory
    # reads each one's tags unless the code identifies the resource first. A Deny on a read the code
    # makes leaves the eligible set untrusted (cleanup plan, run 49165544900: "listing error in
    # messaging", the guardrails topic). The watchdog function (above) and the guardrails topic are
    # identified instead; their Denies stay.
    rows += [Row("inventory reads the tags of permanent resources", svc, op, act, role, res, ctx_plain(),
                 "the listing returns them; their tags show they are permanent", "allow")
             for role in ("cleanup", "audit")
             for svc, op, act, res in (("ecr", "list_tags_for_resource", "ecr:ListTagsForResource", "image_repo"),
                                       ("logs", "list_tags_for_resource", "logs:ListTagsForResource", "watchdog_logs"))]
    rows += [Row("inventory skips the guardrails topic's tags", "sns", "list_tags_for_resource", "sns:ListTagsForResource",
                 role, "guard_topic", ctx_plain(), "DenyAlertTopicChanges (kept): the code identifies it instead", "deny")
             for role in ("cleanup", "audit")]
    # 0.8-73: the independent audit lists the campaign roles from IAM (not from the state)
    rows += [Row("independent audit lists the campaign roles", "iam", "list_roles", "iam:ListRoles", "audit", "*",
                 ctx_plain(), "ReadOnly", "allow")]
    rows += [Row("untagged topic not removable", "sns", "delete_topic", "sns:DeleteTopic", role, "topic", ctx_plain(),
                 "G1: removals need the project tags", "deny") for role in ("deploy", "cleanup")]
    rows += [Row("topic created only with the project tags", "sns", op, act, "deploy", "topic", ctx_plain(),
                 "AlertTopicCreate: aws:RequestTag", "deny") for op, act in (("create_topic", "sns:CreateTopic"), ("tag_resource", "sns:TagResource"))]
    rows += [Row("untagged topic not changed", "sns", "set_topic_attributes", "sns:SetTopicAttributes", "deploy", "topic", ctx_plain(),
                 "AlertTopicChange: aws:ResourceTag", "deny")]
    rows += [Row("no topic outside the campaign names", "sns", "create_topic", "sns:CreateTopic", "deploy", "other_topic", ctx_create(),
                 "campaign_topics", "deny")]
    rows += [Row("control tags of a topic never rewritten", "sns", "tag_resource", "sns:TagResource", "deploy", "topic",
                 {**ctx_tagged(), **ctx_create()} | {"aws:RequestTag/pdr:deployment-id": OTHER_DEP}, "DenyControlTagRewriteDeploymentId", "deny")]
    rows += _control_tag_rows()
    # 0.8-77: verify_evidence (lifecycle/pdr_lifecycle/cleanup.py) reads each version it is about to
    # delete (get_object with VersionId; tests/test_fidelity_rc4.py checks the call is still there).
    rows += [Row("evidence verification reads by version", "s3", "get_object", "s3:GetObjectVersion", "cleanup", "ev_objects",
                 ctx_plain(), "destroy of an exported evidence bucket (run 49917263176)", "allow", c1=True)]
    rows += [Row("no versioned read outside the evidence objects", "s3", "get_object", "s3:GetObjectVersion", "cleanup", "objects",
                 ctx_plain(), "least privilege", "deny")]
    rows += [Row("no versioned read of evidence by other roles", "s3", "get_object", "s3:GetObjectVersion", role, "ev_objects",
                 ctx_plain(), "least privilege", "deny") for role in ("deploy", "run", "audit", "publish")]
    rows += [Row("state bucket configuration stays protected", "s3", op, act, "cleanup", "registry", ctx_plain(), "DenyStateBucketChanges", "deny")
             for op, act in (("put_bucket_versioning", "s3:PutBucketVersioning"),)]
    return rows


OTHER_DEP = "smoke-99999999-0000"


def _control_tag_rows() -> list[Row]:
    """ADR 0015 (D-97): the deploy role tags at creation, never rewrites a control tag's value; the
    other roles write no tag. Mirrors docs/evidence/v0.8.0/adr-0015-iam-simulation.md."""
    tagged = ctx_tagged(**{"aws:ResourceTag/pdr:expires-at": "2026-12-14T05:00:00Z", "aws:ResourceTag/pdr:lifecycle": "temporary"})

    def change(key: str, value: str) -> dict:
        return {**tagged, f"aws:RequestTag/{key}": value, "aws:TagKeys": [key]}

    rows = []
    for svc, act, res in (("iam", "iam:TagRole", "role"), ("logs", "logs:TagResource", "loggroup"),
                          ("secretsmanager", "secretsmanager:TagResource", "secret"), ("rds", "rds:AddTagsToResource", "db"),
                          ("ecs", "ecs:TagResource", "cluster"), ("sns", "sns:TagResource", "topic")):
        rows.append(Row(f"ADR 0015: {svc} tag at creation allowed", svc, "tag_on_create", act, "deploy", res, ctx_create_tagged(),
                        "tag on create: resource tags equal the request tags", "allow"))
        rows.append(Row(f"ADR 0015: {svc} re-attribution denied", svc, "tag_resource", act, "deploy", res,
                        change("pdr:deployment-id", OTHER_DEP), "DenyControlTagRewriteDeploymentId", "deny"))
    rows += [Row(f"ADR 0015: {key} change denied", "iam", "tag_role", "iam:TagRole", "deploy", "role", change(key, value),
                 f"DenyControlTagRewrite{sid}", "deny")
             for key, value, sid in (("pdr:expires-at", "2027-06-01T00:00:00Z", "ExpiresAt"), ("pdr:lifecycle", "permanent", "Lifecycle"),
                                     ("pdr:project", "other", "Project"))]
    rows += [Row("ADR 0015: idempotent rewrite allowed", "iam", "tag_role", "iam:TagRole", "deploy", "role",
                 {**tagged, "aws:RequestTag/pdr:deployment-id": DEP, "aws:TagKeys": ["pdr:deployment-id"]}, "same value: a no-op", "allow"),
             Row("ADR 0015: control key without its request tag denied", "iam", "tag_role", "iam:TagRole", "deploy", "role",
                 {**tagged, "aws:TagKeys": ["pdr:deployment-id"]}, "the 'absent' default differs", "deny"),
             Row("ADR 0015: non-control key allowed", "iam", "tag_role", "iam:TagRole", "deploy", "role",
                 {**tagged, "aws:RequestTag/Name": "x", "aws:TagKeys": ["Name"]}, "no control key", "allow")]
    rows += [Row(f"ADR 0015: {role} writes no tag", "iam", "tag_role", "iam:TagRole", role, "role", ctx_create_tagged(),
                 "DenyTagWrites", "deny") for role in ("cleanup", "run", "audit")]
    return rows


# --- 2. The campaign root: resource types and the provider's calls ----------------------------
# (type, in C1, basis, [(phase, action, resource, context)]); phase create/read run as deploy,
# read/delete as cleanup (terraform destroy refreshes first).
def _c(**kw):
    return ctx_create(**kw)


def _t(**kw):
    return ctx_create_tagged(**kw)


EC2C = lambda action: _c(**{"ec2:CreateAction": action})

TERRAFORM = [
    ("aws_vpc", True, "provider-docs", [("create", "ec2:CreateVpc", "vpc", _c()), ("create", "ec2:CreateTags", "vpc", EC2C("CreateVpc")),
                                        ("create", "ec2:ModifyVpcAttribute", "vpc", ctx_tagged()), ("read", "ec2:DescribeVpcAttribute", "*", ctx_plain()),
                                        ("delete", "ec2:DeleteVpc", "vpc", ctx_tagged())]),
    ("aws_internet_gateway", True, "provider-docs", [("create", "ec2:CreateInternetGateway", "igw", _c()),
                                                     ("create", "ec2:CreateTags", "igw", EC2C("CreateInternetGateway")),
                                                     ("create", "ec2:AttachInternetGateway", "igw", ctx_tagged()),
                                                     ("read", "ec2:DescribeInternetGateways", "*", ctx_plain()),
                                                     ("delete", "ec2:DetachInternetGateway", "igw", ctx_tagged()),
                                                     ("delete", "ec2:DeleteInternetGateway", "igw", ctx_tagged())]),
    ("aws_subnet", True, "provider-docs", [("create", "ec2:CreateSubnet", "subnet", _c()), ("create", "ec2:CreateTags", "subnet", EC2C("CreateSubnet")),
                                           ("create", "ec2:ModifySubnetAttribute", "subnet", ctx_tagged()),
                                           ("read", "ec2:DescribeSubnets", "*", ctx_plain()), ("delete", "ec2:DeleteSubnet", "subnet", ctx_tagged())]),
    ("aws_route_table", True, "provider-docs", [("create", "ec2:CreateRouteTable", "rtb", _c()), ("create", "ec2:CreateTags", "rtb", EC2C("CreateRouteTable")),
                                                ("read", "ec2:DescribeRouteTables", "*", ctx_plain()), ("delete", "ec2:DeleteRouteTable", "rtb", ctx_tagged())]),
    ("aws_route", True, "provider-docs", [("create", "ec2:CreateRoute", "rtb", ctx_tagged()), ("delete", "ec2:DeleteRoute", "rtb", ctx_tagged())]),
    ("aws_route_table_association", True, "provider-docs", [("create", "ec2:AssociateRouteTable", "rtb", ctx_tagged()),
                                                            ("delete", "ec2:DisassociateRouteTable", "rtb", ctx_tagged())]),
    ("aws_vpc_endpoint", True, "provider-docs", [("create", "ec2:CreateVpcEndpoint", "vpce", _c()), ("create", "ec2:CreateTags", "vpce", EC2C("CreateVpcEndpoint")),
                                                 ("read", "ec2:DescribeVpcEndpoints", "*", ctx_plain()), ("read", "ec2:DescribePrefixLists", "*", ctx_plain()),
                                                 ("delete", "ec2:DeleteVpcEndpoints", "vpce", _f12_ctx())]),
    ("aws_security_group", True, "provider-docs", [("create", "ec2:CreateSecurityGroup", "sg", _c()), ("create", "ec2:CreateTags", "sg", EC2C("CreateSecurityGroup")),
                                                   ("create", "ec2:RevokeSecurityGroupEgress", "sg", ctx_tagged()),
                                                   ("read", "ec2:DescribeSecurityGroups", "*", ctx_plain()),
                                                   ("delete", "ec2:DescribeNetworkInterfaces", "*", ctx_plain()),
                                                   ("delete", "ec2:DeleteSecurityGroup", "sg", ctx_tagged())]),
    ("aws_vpc_security_group_ingress_rule", True, "provider-docs", [("create", "ec2:AuthorizeSecurityGroupIngress", "sg", ctx_tagged()),
                                                                    ("create", "ec2:CreateTags", "sgr", EC2C("AuthorizeSecurityGroupIngress")),
                                                                    ("read", "ec2:DescribeSecurityGroupRules", "*", ctx_plain()),
                                                                    ("delete", "ec2:RevokeSecurityGroupIngress", "sg", ctx_tagged())]),
    ("aws_vpc_security_group_egress_rule", True, "provider-docs", [("create", "ec2:AuthorizeSecurityGroupEgress", "sg", ctx_tagged()),
                                                                   ("create", "ec2:CreateTags", "sgr", EC2C("AuthorizeSecurityGroupEgress")),
                                                                   ("delete", "ec2:RevokeSecurityGroupEgress", "sg", ctx_tagged())]),
    # A-70: the campaign VPC's default group, untagged; the provider revokes its rules on create and
    # only forgets it on destroy (provider source: no delete call).
    ("aws_default_security_group", True, "provider-source", [("create", "ec2:DescribeSecurityGroups", "*", ctx_plain()),
                                                             ("create", "ec2:RevokeSecurityGroupIngress", "sg", ctx_plain()),
                                                             ("create", "ec2:RevokeSecurityGroupEgress", "sg", ctx_plain())]),
    ("aws_s3_bucket", True, "provider-docs", [("create", "s3:CreateBucket", "bucket", _c()), ("create", "s3:PutBucketTagging", "bucket", _c()),
                                              ("read", "s3:ListBucket", "bucket", ctx_plain()), ("read", "s3:GetBucketAcl", "bucket", ctx_plain()),
                                              ("read", "s3:GetBucketCORS", "bucket", ctx_plain()), ("read", "s3:GetBucketWebsite", "bucket", ctx_plain()),
                                              ("read", "s3:GetBucketVersioning", "bucket", ctx_plain()), ("read", "s3:GetAccelerateConfiguration", "bucket", ctx_plain()),
                                              ("read", "s3:GetBucketRequestPayment", "bucket", ctx_plain()), ("read", "s3:GetBucketLogging", "bucket", ctx_plain()),
                                              ("read", "s3:GetLifecycleConfiguration", "bucket", ctx_plain()), ("read", "s3:GetReplicationConfiguration", "bucket", ctx_plain()),
                                              ("read", "s3:GetEncryptionConfiguration", "bucket", ctx_plain()), ("read", "s3:GetBucketObjectLockConfiguration", "bucket", ctx_plain()),
                                              ("read", "s3:GetBucketPolicy", "bucket", ctx_plain()), ("read", "s3:GetBucketTagging", "bucket", ctx_plain()),
                                              ("delete", "s3:ListBucketVersions", "bucket", ctx_plain()), ("delete", "s3:DeleteObjectVersion", "objects", ctx_plain()),
                                              ("delete", "s3:DeleteBucket", "bucket", ctx_plain())]),
    ("aws_s3_bucket_public_access_block", True, "provider-source", [("create", "s3:PutBucketPublicAccessBlock", "bucket", ctx_plain()),
                                                                    ("read", "s3:GetBucketPublicAccessBlock", "bucket", ctx_plain()),
                                                                    ("delete", "s3:PutBucketPublicAccessBlock", "bucket", ctx_plain())]),
    ("aws_s3_bucket_ownership_controls", True, "provider-source", [("create", "s3:PutBucketOwnershipControls", "bucket", ctx_plain()),
                                                                   ("read", "s3:GetBucketOwnershipControls", "bucket", ctx_plain()),
                                                                   ("delete", "s3:PutBucketOwnershipControls", "bucket", ctx_plain())]),
    ("aws_s3_bucket_server_side_encryption_configuration", True, "provider-source", [("create", "s3:PutEncryptionConfiguration", "bucket", ctx_plain()),
                                                                                     ("read", "s3:GetEncryptionConfiguration", "bucket", ctx_plain()),
                                                                                     ("delete", "s3:PutEncryptionConfiguration", "bucket", ctx_plain())]),
    ("aws_s3_bucket_versioning", True, "provider-source", [("create", "s3:PutBucketVersioning", "bucket", ctx_plain()),
                                                           ("read", "s3:GetBucketVersioning", "bucket", ctx_plain()),
                                                           ("delete", "s3:PutBucketVersioning", "bucket", ctx_plain())]),
    ("aws_s3_bucket_lifecycle_configuration", True, "provider-source", [("create", "s3:PutLifecycleConfiguration", "bucket", ctx_plain()),
                                                                        ("read", "s3:GetLifecycleConfiguration", "bucket", ctx_plain()),
                                                                        ("delete", "s3:PutLifecycleConfiguration", "bucket", ctx_plain())]),
    ("aws_s3_bucket_policy", True, "provider-source", [("create", "s3:PutBucketPolicy", "bucket", ctx_plain()), ("read", "s3:GetBucketPolicy", "bucket", ctx_plain()),
                                                       ("delete", "s3:DeleteBucketPolicy", "bucket", ctx_plain())]),
    ("aws_secretsmanager_secret", True, "provider-docs", [("create", "secretsmanager:CreateSecret", "secret", _t()), ("create", "secretsmanager:TagResource", "secret", _t()),
                                                          ("read", "secretsmanager:DescribeSecret", "secret", ctx_tagged()),
                                                          ("read", "secretsmanager:GetResourcePolicy", "secret", ctx_tagged()),
                                                          ("delete", "secretsmanager:DeleteSecret", "secret", ctx_tagged())]),
    ("aws_iam_role", True, "provider-docs", [("create", "iam:CreateRole", "role", _t(**{"iam:PermissionsBoundary": BOUNDARY})),
                                             ("create", "iam:TagRole", "role", _t()), ("read", "iam:GetRole", "role", ctx_tagged()),
                                             ("read", "iam:ListRolePolicies", "role", ctx_tagged()), ("read", "iam:ListAttachedRolePolicies", "role", ctx_tagged()),
                                             ("delete", "iam:ListInstanceProfilesForRole", "role", ctx_tagged()), ("delete", "iam:DeleteRole", "role", ctx_tagged())]),
    ("aws_iam_role_policy", True, "provider-docs", [("create", "iam:PutRolePolicy", "role", ctx_tagged(**{"iam:PermissionsBoundary": BOUNDARY})),
                                                    ("read", "iam:GetRolePolicy", "role", ctx_tagged()), ("delete", "iam:DeleteRolePolicy", "role", ctx_tagged())]),
    ("aws_db_subnet_group", True, "provider-docs", [("create", "rds:CreateDBSubnetGroup", "subgrp", _t()), ("create", "rds:AddTagsToResource", "subgrp", _t()),
                                                    ("read", "rds:DescribeDBSubnetGroups", "subgrp", ctx_tagged()), ("read", "rds:ListTagsForResource", "subgrp", ctx_tagged()),
                                                    ("delete", "rds:DeleteDBSubnetGroup", "subgrp", ctx_tagged())]),
    ("aws_db_parameter_group", True, "provider-docs", [("create", "rds:CreateDBParameterGroup", "pg", _t()), ("create", "rds:ModifyDBParameterGroup", "pg", ctx_tagged()),
                                                       ("read", "rds:DescribeDBParameters", "pg", ctx_tagged()), ("delete", "rds:DeleteDBParameterGroup", "pg", ctx_tagged())]),
    ("aws_db_instance", True, "aws-docs", [("create", "rds:CreateDBInstance", "db", _t()), ("create", "rds:CreateDBInstance", "subgrp", ctx_tagged()),
                                           ("create", "rds:CreateDBInstance", "pg", ctx_tagged()), ("create", "rds:AddTagsToResource", "db", _t()),
                                           ("create", "secretsmanager:CreateSecret", "rds_secret", ctx_plain()),
                                           ("create", "secretsmanager:TagResource", "rds_secret", ctx_plain()),
                                           ("create", "kms:DescribeKey", "key", ctx_plain()),
                                           ("read", "rds:DescribeDBInstances", "db", ctx_tagged()),
                                           ("delete", "rds:DeleteDBInstance", "db", ctx_tagged()),
                                           ("delete", "secretsmanager:DeleteSecret", "rds_secret", ctx_plain())]),
    ("aws_ecs_cluster", True, "provider-docs", [("create", "ecs:CreateCluster", "cluster", _t()), ("create", "ecs:TagResource", "cluster", _t()),
                                                ("read", "ecs:DescribeClusters", "cluster", ctx_tagged()), ("delete", "ecs:DeleteCluster", "cluster", ctx_tagged())]),
    ("aws_ecs_cluster_capacity_providers", True, "provider-source", [("create", "ecs:PutClusterCapacityProviders", "cluster", ctx_tagged()),
                                                                     ("delete", "ecs:PutClusterCapacityProviders", "cluster", ctx_tagged())]),
    ("aws_ecs_task_definition", True, "provider-docs", [("create", "ecs:RegisterTaskDefinition", "*", ctx_plain()), ("create", "ecs:TagResource", "taskdef", _t()),
                                                        ("create", "iam:PassRole", "exec_role", ctx_plain(**{"iam:PassedToService": "ecs-tasks.amazonaws.com"})),
                                                        ("read", "ecs:DescribeTaskDefinition", "*", ctx_plain()),
                                                        ("delete", "ecs:DeregisterTaskDefinition", "*", ctx_plain())]),
    ("aws_cloudwatch_log_group", True, "provider-docs", [("create", "logs:CreateLogGroup", "loggroup", _t()), ("create", "logs:TagResource", "loggroup", _t()),
                                                         ("create", "logs:PutRetentionPolicy", "loggroup", ctx_tagged()),
                                                         ("read", "logs:DescribeLogGroups", "*", ctx_plain()), ("read", "logs:ListTagsForResource", "loggroup", ctx_tagged()),
                                                         ("delete", "logs:DeleteLogGroup", "loggroup", ctx_tagged())]),
    ("aws_sns_topic", True, "provider-source", [("create", "sns:CreateTopic", "topic", _t()), ("create", "sns:TagResource", "topic", _t()),
                                                ("create", "sns:SetTopicAttributes", "topic", ctx_tagged()),
                                                ("read", "sns:GetTopicAttributes", "topic", ctx_tagged()), ("read", "sns:ListTagsForResource", "topic", ctx_tagged()),
                                                ("update", "sns:SetTopicAttributes", "topic", ctx_tagged()),
                                                ("update", "sns:TagResource", "topic", ctx_tagged(**{"aws:RequestTag/Name": PFX + "-alerts", "aws:TagKeys": ["Name"]})),
                                                ("delete", "sns:DeleteTopic", "topic", ctx_tagged())]),
    # provider-source (v6.75.0 internal/service/sfn/state_machine.go): CustomizeDiff validates a changed,
    # known definition in every plan (C1 rc.3 cycle 1 deploy and cleanup execute 49459007598, 0.8-66),
    # and the read lists the versions.
    ("aws_sfn_state_machine", True, "provider-source", [("plan", "states:ValidateStateMachineDefinition", "*", ctx_plain()),
                                                        ("create", "states:CreateStateMachine", "statemachine", _t()), ("create", "states:TagResource", "statemachine", _t()),
                                                      ("create", "iam:PassRole", "role", ctx_plain(**{"iam:PassedToService": "states.amazonaws.com"})),
                                                      ("read", "states:DescribeStateMachine", "statemachine", ctx_tagged()),
                                                      ("read", "states:ListTagsForResource", "statemachine", ctx_tagged()),
                                                      ("read", "states:ListStateMachineVersions", "statemachine", ctx_tagged()),
                                                      ("delete", "states:DeleteStateMachine", "statemachine", ctx_tagged())]),
    ("terraform_data", True, "provider-docs", []),
    # Not created by the C1 smoke profile (schedules = {}, enable_alb = false, enable_nat = false,
    # the persistent registry replaces campaign repositories): evaluated and reported, not required.
    ("aws_scheduler_schedule", False, "provider-docs", [("create", "scheduler:CreateSchedule", "schedule", ctx_plain()),
                                                        ("delete", "scheduler:DeleteSchedule", "schedule", ctx_plain())]),
    ("aws_lb", False, "provider-docs", [("create", "elasticloadbalancing:CreateLoadBalancer", "lb", _t()),
                                        ("delete", "elasticloadbalancing:DeleteLoadBalancer", "lb", ctx_tagged())]),
    ("aws_lb_target_group", False, "provider-docs", [("create", "elasticloadbalancing:CreateTargetGroup", "tg", _t()),
                                                     ("delete", "elasticloadbalancing:DeleteTargetGroup", "tg", ctx_tagged())]),
    ("aws_lb_listener", False, "provider-docs", [("create", "elasticloadbalancing:CreateListener", "listener", _t()),
                                                 ("delete", "elasticloadbalancing:DeleteListener", "listener", ctx_tagged())]),
    ("aws_eip", False, "provider-docs", [("create", "ec2:AllocateAddress", "eip", _c()), ("create", "ec2:CreateTags", "eip", EC2C("AllocateAddress")),
                                         ("delete", "ec2:ReleaseAddress", "eip", ctx_tagged())]),
    ("aws_nat_gateway", False, "provider-docs", [("create", "ec2:CreateNatGateway", "nat", _c()), ("create", "ec2:CreateTags", "nat", EC2C("CreateNatGateway")),
                                                 ("delete", "ec2:DeleteNatGateway", "nat", _f12_ctx())]),
    ("aws_ecr_repository", False, "provider-docs", [("create", "ecr:CreateRepository", "repo", _t()), ("create", "ecr:TagResource", "repo", _t()),
                                                    ("delete", "ecr:DeleteRepository", "repo", ctx_tagged())]),
    ("aws_ecr_lifecycle_policy", False, "provider-docs", [("create", "ecr:PutLifecyclePolicy", "repo", ctx_tagged()),
                                                          ("delete", "ecr:DeleteLifecyclePolicy", "repo", ctx_tagged())]),
]

# plan: the provider's plan-time checks (CustomizeDiff), run by every plan, the one terraform destroy
# makes first included (cleanup execute 49459007598: the destroy stopped there, 0.8-66).
PHASE_ROLES = {"plan": ("deploy", "cleanup"), "create": ("deploy",), "read": ("deploy", "cleanup"), "update": ("deploy",), "delete": ("cleanup",)}


def terraform_rows() -> list[Row]:
    rows = []
    for rtype, c1, basis, calls in TERRAFORM:
        for phase, action, res, ctx in calls:
            for role in PHASE_ROLES[phase]:
                rows.append(Row(f"terraform {phase} {rtype}", action.split(":")[0], phase, action, role, res, ctx,
                                f"{rtype} ({phase})", "allow" if c1 else "not-required", basis, c1))
    return rows


def all_rows(rendered: dict | None = None) -> list[Row]:
    rendered = rendered or json.loads(RENDERED.read_text())
    rows = code_rows() + terraform_rows()
    for r in rows:
        r.evaluate(rendered)
    return rows


# --- 3. Calls in the code, by AST -------------------------------------------------------------
CLIENT_PARAMS = {"sfn": "stepfunctions", "logs": "logs", "s3": "s3", "rds": "rds"}
SOURCES = {
    "inventory": (ROOT / "lifecycle/pdr_lifecycle/inventory.py", None),
    "sweep": (ROOT / "lifecycle/pdr_lifecycle/teardown.py", {"_delete"}),
    "probe": (ROOT / "tools/lifecycle/cleanup.py", {"probe_factory"}),
    "run": (ROOT / "tools/lifecycle/campaign.py", {"stage_smoke", "wait_execution", "collect_execution", "campaign_bucket",
                                                   "stage_export", "check_registry_entry", "s3_json"}),
    "collector": (ROOT / "tools/evidence/collector.py", {"fetch_history", "fetch_step_lines"}),
    "inputs-upload": (ROOT / "tools/inputs/campaign.py", {"upload"}),
    "inputs-verify": (ROOT / "tools/inputs/campaign.py", {"verify"}),
    "databases": (ROOT / "tools/lifecycle/campaign.py", {"provisioned_databases"}),
}
NOT_CALLS = {"get_paginator", "can_paginate", "paginate", "exceptions", "meta"}
OP_NAME = re.compile(r"(describe|list|get)_[a-z0-9_]+")


def _service_of(node) -> str | None:
    # self.c("svc"), c("svc"), x.client("svc", ...)
    if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
        if name in ("c", "client"):
            return node.args[0].value
    return None


def extract_calls(path: Path, functions: set[str] | None, tuple_ops: bool = False) -> set[tuple[str, str]]:
    tree = ast.parse(path.read_text())
    found: set[tuple[str, str]] = set()
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef) or (functions is not None and fn.name not in functions):
            continue
        env = {a.arg: CLIENT_PARAMS[a.arg] for a in fn.args.args if a.arg in CLIENT_PARAMS}
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign):
                targets = node.targets[0].elts if isinstance(node.targets[0], ast.Tuple) else node.targets
                values = node.value.elts if isinstance(node.value, ast.Tuple) else [node.value]
                for t, v in zip(targets, values, strict=False):
                    svc = _service_of(v)
                    if svc and isinstance(t, ast.Name):
                        env[t.id] = svc
            if isinstance(node, ast.Dict):  # cleanup probe: {"vpc": ("describe_vpcs", ...), ...} on EC2
                for v in node.values:
                    if isinstance(v, ast.Tuple) and v.elts and isinstance(v.elts[0], ast.Constant) and str(v.elts[0].value).startswith("describe_"):
                        found.add(("ec2", v.elts[0].value))
        # Operation names held in tuples and passed on (EC2, ELB and RDS listers loop over them):
        # attributed to the function's only client.
        services = set(env.values())
        if tuple_ops and len(services) == 1:
            for node in ast.walk(fn):
                if isinstance(node, ast.Tuple):
                    for e in node.elts:
                        if isinstance(e, ast.Constant) and isinstance(e.value, str) and OP_NAME.fullmatch(e.value):
                            found.add((next(iter(services)), e.value))
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            if isinstance(f, ast.Name) and f.id == "_pages" and len(node.args) >= 2:
                svc = env.get(node.args[0].id) if isinstance(node.args[0], ast.Name) else _service_of(node.args[0])
                if svc and isinstance(node.args[1], ast.Constant):
                    found.add((svc, node.args[1].value))
            if isinstance(f, ast.Attribute):
                base = f.value
                svc = env.get(base.id) if isinstance(base, ast.Name) else _service_of(base)
                if not svc:
                    continue
                if f.attr == "get_paginator" and node.args and isinstance(node.args[0], ast.Constant):
                    found.add((svc, node.args[0].value))
                elif f.attr not in NOT_CALLS:
                    found.add((svc, f.attr))
    return {("lambda" if s == "awslambda" else s, op) for s, op in found}


def code_calls() -> dict[str, set[tuple[str, str]]]:
    return {k: extract_calls(p, fns, tuple_ops=k == "inventory") for k, (p, fns) in SOURCES.items()}


# --- Output -----------------------------------------------------------------------------------
def markdown(rows: list[Row]) -> str:
    head = "| Path | API | IAM action | Role | Resource | Need | Expected | Decision | Basis |\n|---|---|---|---|---|---|---|---|---|\n"
    lines = [f"| {r.path} | {r.service}.{r.api} | `{r.action}` | {r.role} | {r.resource} | {r.need} | {r.expected} | "
             f"{r.decision}{' (' + ', '.join(r.by) + ')' if r.by else ''} | {r.basis} |" for r in rows]
    return head + "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--only-c1", action="store_true")
    a = ap.parse_args()
    rows = [r for r in all_rows() if r.c1 or not a.only_c1]
    bad = [r for r in rows if not r.ok]
    if a.markdown:
        print(markdown(rows))
    else:
        for r in bad:
            print(f"MISMATCH {r.path}: {r.action} as {r.role} on {r.resource}: expected {r.expected}, got {r.decision}")
        print(f"{len(rows)} rows, {len(bad)} mismatches")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
