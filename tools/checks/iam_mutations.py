#!/usr/bin/env python3
"""Mutation runs for the G1, G2, A-70, A-71, F-12 and ADR 0014 guardrails (D-76), offline only.

Each mutation weakens one safeguard in a scratch copy of infra/terraform, then runs the module's
`terraform test` with mocked providers. A mutation is *detected* when the tests fail. The run
fails if any mutation survives. No credentials and no AWS calls: like tools/terraform/check.sh,
it refuses to start with AWS credentials in the environment.

    tools/terraform/install.sh && python tools/checks/iam_mutations.py [--only NAME] [--jobs N]

Backlog 0.8-75 phase 2: `terraform init` runs once per test directory, in a prepared copy, before
any mutation (the shared plugin cache is not safe for concurrent installs); each mutation then gets
its own copy of that prepared tree, mutated, and runs only `terraform test`, several at a time. No
two mutations share a directory; the providers come from the one prepared `.terraform` per
directory, read only.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TF = ROOT / "infra" / "terraform"
IAM = "modules/iam-guardrails"
CAMPAIGN = "roots/campaign"
BUDGET = "modules/budget-guardrails"
LEASE_TPL = f"{BUDGET}/lease-protection.json.tftpl"
REGISTRY = "modules/image-registry"


@dataclass(frozen=True)
class Mutation:
    name: str
    path: str  # relative to infra/terraform
    old: str  # must occur exactly once
    new: str
    test_dir: str  # where `terraform test` detects it


MUTATIONS = [
    Mutation("g1-no-deployment-id-condition", f"{IAM}/main.tf",
             'Null         = { "aws:ResourceTag/pdr:deployment-id" = "false" }\n  }\n\n  # G2', "}\n\n  # G2", IAM),
    Mutation("g1-other-project-tag", f"{IAM}/main.tf",
             'StringEquals = { "aws:ResourceTag/pdr:project" = "payer-data-readiness", "aws:RequestedRegion" = var.region }',
             'StringEquals = { "aws:RequestedRegion" = var.region }', IAM),
    Mutation("g1-unconditioned-delete-vpc", f"{IAM}/main.tf",
             '"ec2:CreateVpc", "ec2:ModifyVpcAttribute",', '"ec2:CreateVpc", "ec2:DeleteVpc", "ec2:ModifyVpcAttribute",', IAM),
    Mutation("g1-cleanup-extra-ec2-write", f"{IAM}/main.tf",
             '"ec2:ReleaseAddress", "ec2:DeleteNatGateway",\n  ]', '"ec2:ReleaseAddress", "ec2:DeleteNatGateway", "ec2:DeleteNetworkInterface",\n  ]', IAM),
    Mutation("g2-deploy-delete-tags", f"{IAM}/main.tf",
             '"ec2:AllocateAddress", "ec2:CreateNatGateway",\n      ]', '"ec2:AllocateAddress", "ec2:CreateNatGateway", "ec2:DeleteTags",\n      ]', IAM),
    Mutation("g2-tags-after-creation", f"{IAM}/main.tf",
             'Condition = { StringEquals = { "ec2:CreateAction" = local.ec2_create_actions, "aws:RequestedRegion" = var.region } }',
             "Condition = local.in_region", IAM),
    Mutation("g2-no-tag-removal-deny", f"{IAM}/main.tf", 'Sid      = "DenyTagRemoval"', 'Sid      = "TagRemoval"', IAM),
    Mutation("g2-lifecycle-not-a-control-tag", f"{IAM}/main.tf",
             'control_tag_keys = ["pdr:project", "pdr:deployment-id", "pdr:expires-at", "pdr:lifecycle"]',
             'control_tag_keys = ["pdr:project", "pdr:deployment-id", "pdr:expires-at"]', IAM),
    Mutation("g2-run-may-write-tags", f"{IAM}/main.tf",
             '      { Sid = "RegistryRead", Effect = "Allow", Action = ["s3:GetObject"], Resource = [local.registry] },\n      {\n        # A-58/D-69',
             '      { Sid = "RegistryRead", Effect = "Allow", Action = ["s3:GetObject"], Resource = [local.registry] },\n'
             '      { Sid = "Tagging", Effect = "Allow", Action = ["ecs:TagResource"], Resource = "*" },\n      {\n        # A-58/D-69', IAM),
    Mutation("d1-default-vpc-pattern", f"{IAM}/main.tf",
             'Condition = { ArnEquals = { "ec2:Vpc" = local.default_vpc_arns } }',
             'Condition = { ArnLike = { "ec2:Vpc" = "arn:aws:ec2:*:*:vpc/none" } }', IAM),
    Mutation("d2-no-permanent-protection", f"{IAM}/main.tf",
             'Condition = { StringEquals = { "aws:ResourceTag/pdr:lifecycle" = "permanent" } }',
             'Condition = { StringEquals = { "aws:ResourceTag/pdr:lifecycle" = "retained" } }', IAM),
    # --- W1 and W2 (D-79): the watchdog's own policy -------------------------------------------
    Mutation("w1-watchdog-no-deployment-id", f"{IAM}/main.tf",
             "        Action    = local.watchdog_actions\n        Resource  = \"*\"\n        Condition = local.campaign_tagged",
             "        Action    = local.watchdog_actions\n        Resource  = \"*\"\n        Condition = { StringEquals = merge(local.tagged.StringEquals, local.in_region.StringEquals) }", IAM),
    Mutation("w1-watchdog-wider-actions", f"{IAM}/main.tf",
             '"elasticloadbalancing:DeleteLoadBalancer", "ec2:ReleaseAddress"]',
             '"elasticloadbalancing:DeleteLoadBalancer", "ec2:ReleaseAddress", "ec2:DeleteVpc"]', IAM),
    Mutation("w1-watchdog-permanent-not-denied", f"{IAM}/main.tf",
             'watchdog_permanent      = { StringEquals = { "aws:ResourceTag/pdr:lifecycle" = "permanent" } }',
             'watchdog_permanent      = { StringEquals = { "aws:ResourceTag/pdr:lifecycle" = "retained" } }', IAM),
    Mutation("w1-watchdog-default-vpc-not-denied", f"{IAM}/main.tf",
             'watchdog_in_default_vpc = { ArnEquals = { "ec2:Vpc" = local.default_vpc_arns } }',
             'watchdog_in_default_vpc = { ArnEquals = { "ec2:Vpc" = ["arn:aws:ec2:*:*:vpc/none"] } }', IAM),
    Mutation("c95-boundary-refuses-list-executions", f"{IAM}/main.tf",
             '          "states:ListExecutions", # 0.8-95', "          # 0.8-95", IAM),
    Mutation("w2-watchdog-stops-executions", f"{IAM}/main.tf",
             'Action    = ["states:ListTagsForResource", "states:ListExecutions"]',
             'Action    = ["states:ListTagsForResource", "states:ListExecutions", "states:StopExecution"]', IAM),
    Mutation("w2-watchdog-reads-every-state-machine", f"{IAM}/main.tf",
             ':stateMachine:pdr-*"]\n        Condition = { StringEquals = merge(local.tagged.StringEquals, local.in_region.StringEquals) }',
             ':stateMachine:*"]\n        Condition = { StringEquals = merge(local.tagged.StringEquals, local.in_region.StringEquals) }', IAM),
    Mutation("a71-cleanup-deletes-leases", f"{IAM}/main.tf",
             '{ Sid = "Leases", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [local.leases] },\n    {\n      Sid    = "StopRunningWork"',
             '{ Sid = "Leases", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = [local.leases] },\n'
             '    {\n      Sid    = "StopRunningWork"', IAM),
    Mutation("a71-leases-deletable", f"{IAM}/main.tf",
             "Resource = [local.registry, local.leases]\n    },\n    {\n      # W4: no blind overwrite",
             "Resource = [local.registry]\n    },\n    {\n      # W4: no blind overwrite", IAM),
    Mutation("cleanup-missing-refresh-read", f"{IAM}/main.tf",
             '"s3:GetAccelerateConfiguration", "s3:GetReplicationConfiguration", "s3:ListBucket", "s3:ListBucketVersions"]',
             '"s3:GetAccelerateConfiguration", "s3:ListBucket", "s3:ListBucketVersions"]', IAM),
    Mutation("shared-denies-not-on-cleanup", f"{IAM}/github.tf",
             "resource \"aws_iam_role_policy_attachment\" \"github_guardrails\" {\n  for_each   = local.github_roles",
             "resource \"aws_iam_role_policy_attachment\" \"github_guardrails\" {\n"
             "  for_each   = { for k, v in local.github_roles : k => v if k != \"cleanup\" }", IAM),
    # --- A-81: the persistent image registry ----------------------------------------------------
    Mutation("a81-registry-tags-mutable", f"{REGISTRY}/main.tf",
             'image_tag_mutability = "IMMUTABLE"', 'image_tag_mutability = "MUTABLE"', REGISTRY),
    Mutation("a81-registry-force-delete", f"{REGISTRY}/main.tf",
             "force_delete         = false", "force_delete         = true", REGISTRY),
    Mutation("a81-registry-not-scanned", f"{REGISTRY}/main.tf", "scan_on_push = true", "scan_on_push = false", REGISTRY),
    Mutation("a81-registry-not-permanent", f"{REGISTRY}/main.tf",
             '"pdr:lifecycle" = "permanent"', '"pdr:lifecycle" = "retained"', REGISTRY),
    Mutation("a81-retention-unbounded", f"{REGISTRY}/main.tf",
             'countType = "imageCountMoreThan", countNumber = var.keep_releases',
             'countType = "imageCountMoreThan", countNumber = 1000', REGISTRY),
    Mutation("a81-k6-in-the-registry", f"{REGISTRY}/variables.tf",
             'contains(["pipeline", "api"], i)', 'contains(["pipeline", "api", "k6"], i)', REGISTRY),
    Mutation("a81-other-role-may-push", f"{IAM}/main.tf",
             'publish_role       = "arn:${local.p}:iam::${local.acct}:role/pdr/pdr-github-publish"',
             'publish_role       = "arn:${local.p}:iam::${local.acct}:role/pdr/pdr-github-*"', IAM),
    Mutation("a81-registry-changes-not-denied", f"{IAM}/main.tf",
             "      Resource = [local.image_registry]\n    },\n    {\n      # A-81: publication",
             "      Resource = [\"arn:aws:ecr:*:*:repository/none\"]\n    },\n    {\n      # A-81: publication", IAM),
    Mutation("a81-registry-emptied-by-campaign", f"{IAM}/main.tf",
             '"ecr:CreateRepository", "ecr:DeleteRepository", "ecr:BatchDeleteImage", "ecr:PutLifecyclePolicy",',
             '"ecr:CreateRepository", "ecr:DeleteRepository", "ecr:PutLifecyclePolicy",', IAM),
    Mutation("a81-publish-pushes-campaign-repositories", f"{IAM}/main.tf",
             '"ecr:UploadLayerPart"]\n        Resource = [local.image_registry]',
             '"ecr:UploadLayerPart"]\n        Resource = ["arn:${local.p}:ecr:${local.reg}:${local.acct}:repository/pdr-*"]', IAM),
    Mutation("a81-tag-reference-accepted", f"{CAMPAIGN}/guard.tf",
             "/pdr-images/[a-z][a-z0-9-]*@sha256:[0-9a-f]{64}$", "/pdr-images/.*$", CAMPAIGN),
    Mutation("a81-images-outside-the-registry", f"{CAMPAIGN}/variables.tf",
             'split(":", a)[5] == "repository/pdr-images/${k}"', 'startswith(split(":", a)[5], "repository/")', CAMPAIGN),
    Mutation("a81-campaign-repositories-kept", f"{CAMPAIGN}/main.tf",
             "count  = length(var.image_repository_arns) == 0 ? 1 : 0", "count  = 1", CAMPAIGN),
    Mutation("a70-default-group-tagged", f"{CAMPAIGN}/main.tf",
             "  vpc_id  = module.network.vpc_id\n  ingress = []\n  egress  = []\n}",
             "  vpc_id  = module.network.vpc_id\n  ingress = []\n  egress  = []\n  tags    = { Name = \"locked\" }\n}", CAMPAIGN),
    Mutation("a70-default-group-open", f"{CAMPAIGN}/main.tf",
             "  vpc_id  = module.network.vpc_id\n  ingress = []\n  egress  = []\n}",
             "  vpc_id  = module.network.vpc_id\n  ingress = []\n  egress {\n    protocol    = \"-1\"\n    from_port   = 0\n"
             "    to_port     = 0\n    cidr_blocks = [\"0.0.0.0/0\"]\n  }\n}", CAMPAIGN),
    # W4: lease writes must be conditional and leases are never deleted, for every role and principal.
    Mutation("w4-shared-blind-lease-write", f"{IAM}/main.tf",
             '      Sid       = "DenyUnconditionalLeaseWrites"\n      Effect    = "Deny"\n      Action    = ["s3:PutObject"]',
             '      Sid       = "DenyUnconditionalLeaseWrites"\n      Effect    = "Deny"\n      Action    = ["s3:GetObject"]', IAM),
    Mutation("w4-condition-ignores-if-none-match", f"{IAM}/main.tf",
             'lease_unconditional_write = { Null = { "s3:if-match" = "true", "s3:if-none-match" = "true" } }',
             'lease_unconditional_write = { Null = { "s3:if-match" = "true" } }', IAM),
    Mutation("w4-watchdog-may-remove-lease-versions", f"{IAM}/main.tf",
             '        Action   = ["s3:DeleteObject", "s3:DeleteObjectVersion"]\n        Resource = [local.leases]',
             '        Action   = ["s3:DeleteObject"]\n        Resource = [local.leases]', IAM),
    Mutation("w4-watchdog-blind-lease-write", f"{IAM}/main.tf",
             '        Sid       = "DenyUnconditionalLeaseWrites"\n        Effect    = "Deny"',
             '        Sid       = "DenyUnconditionalLeaseWrites"\n        Effect    = "Allow"', IAM),
    Mutation("w4-bucket-blind-lease-write", LEASE_TPL, '"Condition": {"Null": {"s3:if-match": "true", "s3:if-none-match": "true"}}',
             '"Condition": {"Null": {"s3:if-match": "true", "s3:if-none-match": "false"}}', BUDGET),
    Mutation("w4-bucket-wildcard-if-match", LEASE_TPL, '{"StringEquals": {"s3:if-match": "*"}}',
             '{"StringEquals": {"s3:if-match": "never"}}', BUDGET),
    Mutation("w4-bucket-if-none-match-any-value", LEASE_TPL, '"StringNotEquals": {"s3:if-none-match": "*"}',
             '"StringNotEquals": {"s3:if-none-match": ["*", "\\"etag-1\\""]}', BUDGET),
    Mutation("w4-bucket-lease-versions-removable", LEASE_TPL, '"Action": ["s3:DeleteObject", "s3:DeleteObjectVersion"]',
             '"Action": ["s3:DeleteObject"]', BUDGET),
    Mutation("w4-bucket-statements-dropped", f"{BUDGET}/main.tf",
             'jsondecode(templatefile("${path.module}/lease-protection.json.tftpl", { leases = "${aws_s3_bucket.state.arn}/leases/*" }))',
             "[]", BUDGET),
]


# F-12 (2026-12-12): NAT gateways and VPC endpoints, whose removals have no ec2:Vpc key.
F12_JSON = f"{IAM}/nat-endpoint-protection.json"
F12_LOAD = 'f12_denies = jsondecode(file("${path.module}/nat-endpoint-protection.json"))'
MUTATIONS += [
    Mutation("f12-project-tag-absence-allowed", F12_JSON,
             '"aws:ResourceTag/pdr:project": "true"', '"aws:ResourceTag/pdr:project": "false"', IAM),
    Mutation("f12-other-project-allowed", F12_JSON,
             '"aws:ResourceTag/pdr:project": "payer-data-readiness"', '"aws:ResourceTag/pdr:project": "*"', IAM),
    Mutation("f12-deployment-tag-absence-allowed", F12_JSON,
             '"aws:ResourceTag/pdr:deployment-id": "true"', '"aws:ResourceTag/pdr:deployment-id": "false"', IAM),
    Mutation("f12-any-deployment-id-accepted", F12_JSON, '"local-????????-*"', '"*"', IAM),
    Mutation("f12-name-absence-allowed", F12_JSON,
             '"aws:ResourceTag/Name": "true"', '"aws:ResourceTag/Name": "false"', IAM),
    Mutation("f12-any-name-accepted", F12_JSON, '"pdr-local-????????-*"', '"*"', IAM),
    Mutation("f12-conditions-combined", F12_JSON,
             '"aws:ResourceTag/pdr:project": "payer-data-readiness"\n      }',
             '"aws:ResourceTag/pdr:project": "payer-data-readiness"\n      },\n'
             '      "Null": {\n        "aws:ResourceTag/pdr:deployment-id": "true"\n      }', IAM),
    Mutation("f12-statement-dropped", f"{IAM}/main.tf", F12_LOAD,
             'f12_denies = slice(jsondecode(file("${path.module}/nat-endpoint-protection.json")), 1, 6)', IAM),
    Mutation("f12-endpoints-left-out", f"{IAM}/main.tf", F12_LOAD,
             'f12_denies = [for s in jsondecode(file("${path.module}/nat-endpoint-protection.json")) : '
             'merge(s, { Action = ["ec2:DeleteNatGateway"] })]', IAM),
    Mutation("f12-watchdog-without-the-denies", f"{IAM}/main.tf",
             "      ], local.f12_denies, [\n", "      ], [\n", IAM),
    Mutation("f12-cleanup-role-not-attached", f"{IAM}/github.tf",
             "resource \"aws_iam_role_policy_attachment\" \"github_network_guardrails\" {\n  for_each   = local.github_roles",
             "resource \"aws_iam_role_policy_attachment\" \"github_network_guardrails\" {\n"
             "  for_each   = { for k, v in local.github_roles : k => v if k != \"cleanup\" }", IAM),
    Mutation("f12-watchdog-default-vpc-deny-dropped", f"{IAM}/main.tf",
             "    }], 0, length(local.default_vpc_arns) == 0 ? 0 : 1))", "    }], 0, 0))", IAM),
]

# ADR 0014 (rc.2): the inventory reads, the alert topic, the destroy of bucket configuration and
# the service-linked roles. Each weakening must fail a module or root test.
GUARDRAILS = "roots/guardrails"
MUTATIONS += [
    Mutation("adr0014-kms-write-in-inventory-reads", f"{IAM}/main.tf",
             'Action = ["kms:DescribeKey", "kms:ListResourceTags", "sqs:ListQueueTags"]',
             'Action = ["kms:DescribeKey", "kms:ListResourceTags", "sqs:ListQueueTags", "kms:ScheduleKeyDeletion"]', IAM),
    Mutation("adr0014-inventory-listings-any-region", f"{IAM}/main.tf",
             'Action = ["kms:ListKeys", "sqs:ListQueues"], Resource = "*", Condition = local.in_region }',
             'Action = ["kms:ListKeys", "sqs:ListQueues"], Resource = "*" }', IAM),
    Mutation("adr0014-inventory-tag-reads-any-resource", f"{IAM}/main.tf",
             'Resource = [local.kms_keys, local.sqs_queues] }', 'Resource = "*" }', IAM),
    Mutation("adr0014-inventory-reads-for-deploy", f"{IAM}/main.tf",
             'deploy_policy = { Version = "2012-10-17", Statement = local.deploy_allow }',
             'deploy_policy = { Version = "2012-10-17", Statement = concat(local.deploy_allow, local.inventory_reads) }', IAM),
    Mutation("adr0014-topic-any-name", f"{IAM}/main.tf",
             'campaign_topics = [for c in local.campaign_prefixes : "arn:${local.p}:sns:${local.reg}:${local.acct}:${c}*-alerts"]',
             'campaign_topics = ["arn:${local.p}:sns:${local.reg}:${local.acct}:*"]', IAM),
    Mutation("adr0014-topic-created-without-tags", f"{IAM}/main.tf",
             'Condition = { StringEquals = { "aws:RequestTag/pdr:project" = "payer-data-readiness" }, Null = { "aws:RequestTag/pdr:deployment-id" = "false" } }',
             'Condition = local.in_region', IAM),
    Mutation("adr0014-topic-changed-untagged", f"{IAM}/main.tf",
             'Resource = local.campaign_topics, Condition = local.campaign_tagged }', 'Resource = local.campaign_topics }', IAM),
    Mutation("adr0014-guardrails-topic-removable", f"{IAM}/main.tf",
             '"sns:DeleteTopic", "ecs:PutClusterCapacityProviders", "rds:DeleteDBInstance"',
             '"ecs:PutClusterCapacityProviders", "rds:DeleteDBInstance"', IAM),
    Mutation("adr0014-bucket-configuration-on-any-bucket", f"{IAM}/main.tf",
             '"s3:PutLifecycleConfiguration", "s3:PutBucketVersioning"]\n      Resource = local.campaign_bucket_arns',
             '"s3:PutLifecycleConfiguration", "s3:PutBucketVersioning"]\n      Resource = "*"', IAM),
    Mutation("adr0014-audit-reads-objects", f"{IAM}/main.tf",
             'Action = ["s3:GetBucketTagging", "s3:ListBucketVersions"], Resource = local.campaign_bucket_arns',
             'Action = ["s3:GetBucketTagging", "s3:ListBucketVersions", "s3:GetObject"], Resource = local.campaign_buckets', IAM),
    Mutation("adr0014-database-key-write", f"{IAM}/main.tf",
             'Action = ["kms:DescribeKey"], Resource = [local.kms_keys] }',
             'Action = ["kms:DescribeKey", "kms:CreateGrant"], Resource = [local.kms_keys] }', IAM),
    Mutation("adr0014-service-linked-role-for-any-service", f"{GUARDRAILS}/variables.tf",
             'contains(["ecs.amazonaws.com", "rds.amazonaws.com", "elasticloadbalancing.amazonaws.com"], s)',
             'can(regex(".", s))', GUARDRAILS),
]

# ADR 0015 (D-97): the control-tag denies allow tagging at creation and still refuse a rewrite.
_TAG_CONTROL_ANCHOR = "    # G2 control-tag rewrites: see deploy_tag_control (ADR 0015). Every other GitHub role keeps\n"
_OLD_SHARED_DENY = ('    { Sid = "DenyControlTagRewrite", Effect = "Deny", Action = local.tag_write_actions, Resource = "*",\n'
                    '      Condition = { "ForAnyValue:StringEquals" = { "aws:TagKeys" = local.control_tag_keys }, '
                    'Null = { "aws:ResourceTag/pdr:deployment-id" = "false" } } },\n')
_COMPARISON = """      StringNotEquals            = { "aws:ResourceTag/${k}" = "$${aws:RequestTag/${k}, 'absent'}" }\n"""
MUTATIONS += [
    Mutation("adr0015-old-shared-deny-restored", f"{IAM}/main.tf", _TAG_CONTROL_ANCHOR, _OLD_SHARED_DENY + _TAG_CONTROL_ANCHOR, IAM),
    Mutation("adr0015-deny-any-tagged-resource", f"{IAM}/main.tf", _COMPARISON, "", IAM),
    Mutation("adr0015-variable-without-default", f"{IAM}/main.tf",
             """"$${aws:RequestTag/${k}, 'absent'}\"""", """"$${aws:RequestTag/${k}}\"""", IAM),
    Mutation("adr0015-attached-to-another-role", f"{IAM}/github.tf",
             'role       = aws_iam_role.github["deploy"].name\n  policy_arn = aws_iam_policy.deploy_tag_control.arn',
             'role       = aws_iam_role.github["run"].name\n  policy_arn = aws_iam_policy.deploy_tag_control.arn', IAM),
]

# 0.8-66 (C1 rc.3 cycle 1): the state machine definition check, alone, in the region, on the two roles
# that run terraform plans (deploy; cleanup, whose destroy plans first) and on no other.
_VALIDATE = '{ Sid = "ValidateStateMachines", Effect = "Allow", Action = ["states:ValidateStateMachineDefinition"], Resource = "*", Condition = local.in_region },'
_DEPLOY_VALIDATE = '    # touched): "*" in this region is the narrowest scope AWS supports.\n    ' + _VALIDATE
_CLEANUP_VALIDATE = "    # (cleanup execute 49459007598 stopped there). Read-only; same narrowest scope as deploy's.\n    " + _VALIDATE
_AUDIT_READ = 'concat(local.read_only_actions, ["iam:GetRole", "iam:ListRoles", "iam:ListRoleTags"])'
MUTATIONS += [
    Mutation("rc4-validate-any-region", f"{IAM}/main.tf", _DEPLOY_VALIDATE, _DEPLOY_VALIDATE.replace(", Condition = local.in_region", ""), IAM),
    Mutation("rc4-validate-widened", f"{IAM}/main.tf", _DEPLOY_VALIDATE,
             _DEPLOY_VALIDATE.replace('["states:ValidateStateMachineDefinition"]', '["states:ValidateStateMachineDefinition", "states:CreateStateMachine"]'), IAM),
    Mutation("rc4-validate-cleanup-any-region", f"{IAM}/main.tf", _CLEANUP_VALIDATE, _CLEANUP_VALIDATE.replace(", Condition = local.in_region", ""), IAM),
    Mutation("rc4-validate-on-audit", f"{IAM}/main.tf", _AUDIT_READ,
             _AUDIT_READ.replace('"iam:ListRoleTags"]', '"iam:ListRoleTags", "states:ValidateStateMachineDefinition"]'), IAM),
]

# 0.8-77 (C1 rc.4 cycle 1): versioned reads of campaign evidence objects by the cleanup role only.
_EV_READ = '      Action   = ["s3:GetObjectVersion"]\n      Resource = local.campaign_evidence_objects'
MUTATIONS += [
    Mutation("rc5-evidence-version-read-removed", f"{IAM}/main.tf", _EV_READ,
             '      Action   = ["s3:GetObject"]\n      Resource = local.campaign_evidence_objects', IAM),
    Mutation("rc5-evidence-version-read-any-campaign-object", f"{IAM}/main.tf", _EV_READ,
             '      Action   = ["s3:GetObjectVersion"]\n      Resource = local.campaign_buckets', IAM),
    Mutation("rc5-evidence-version-read-any-key", f"{IAM}/main.tf",
             '"arn:${local.p}:s3:::${c}*-ev-*/evidence/*"', '"arn:${local.p}:s3:::${c}*-ev-*/*"', IAM),
    Mutation("rc5-deploy-reads-object-versions", f"{IAM}/main.tf",
             '"s3:DeleteObject", "s3:DeleteObjectVersion", "s3:GetObject", "s3:PutObject"]',
             '"s3:DeleteObject", "s3:DeleteObjectVersion", "s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"]', IAM),
]


def check_applicable(tf_root: Path = TF) -> list[str]:
    """Problems with the mutation list against the current files (each `old` exactly once)."""
    problems = []
    for m in MUTATIONS:
        text = (tf_root / m.path).read_text()
        if text.count(m.old) != 1:
            problems.append(f"{m.name}: expected 1 occurrence in {m.path}, found {text.count(m.old)}")
    if len({m.name for m in MUTATIONS}) != len(MUTATIONS):
        problems.append("duplicate mutation names")
    return problems


def prepare(test_dirs: set[str], base: Path, env: dict) -> str | None:
    """One copy of infra/ with `terraform init` done in every test directory; None or an error."""
    # The whole infra/ tree (the campaign root reads infra/smart-keys.json) and lifecycle/, which the
    # watchdog module archives (budget-guardrails: source_dir ../../../../lifecycle). Without it those
    # tests fail whatever the mutation, so a "detection" there proved nothing (0.8-78); the baseline
    # below now refuses such a run.
    shutil.copytree(TF.parent, base / "infra", ignore=shutil.ignore_patterns(".terraform"))
    shutil.copytree(ROOT / "lifecycle", base / "lifecycle", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for t in sorted(test_dirs):
        d = base / "infra" / "terraform" / t
        init = subprocess.run(["terraform", f"-chdir={d}", "init", "-backend=false", "-input=false", "-no-color"],
                              capture_output=True, text=True, env=env)
        if init.returncode != 0:
            return f"init failed in {t}: {init.stderr[-500:]}"
    return None


def run(m: Mutation, env: dict, prepared: Path) -> bool:
    """True when the mutation is detected (the tests fail). Runs in a private copy of `prepared`."""
    with tempfile.TemporaryDirectory(prefix=f"pdr-mut-{m.name}-") as tmp:
        shutil.copytree(prepared / "infra", Path(tmp) / "infra", symlinks=True)
        shutil.copytree(prepared / "lifecycle", Path(tmp) / "lifecycle")
        copy = Path(tmp) / "infra" / "terraform"
        target = copy / m.path
        target.write_text(target.read_text().replace(m.old, m.new, 1))
        d = copy / m.test_dir
        filters = ["-filter=tests/guard.tftest.hcl"] if m.test_dir == CAMPAIGN else []
        test = subprocess.run(["terraform", f"-chdir={d}", "test", "-no-color", *filters], capture_output=True, text=True, env=env)
        return test.returncode != 0


def baseline(test_dirs: set[str], env: dict, prepared: Path) -> list[str]:
    """Test directories whose tests fail without any mutation (a detection would mean nothing)."""
    broken = []
    for t in sorted(test_dirs):
        filters = ["-filter=tests/guard.tftest.hcl"] if t == CAMPAIGN else []
        r = subprocess.run(["terraform", f"-chdir={prepared / 'infra' / 'terraform' / t}", "test", "-no-color", *filters],
                           capture_output=True, text=True, env=env)
        if r.returncode != 0:
            broken.append(t)
    return broken


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", help="run one mutation by name")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="mutations at the same time (default: CPUs)")
    args = ap.parse_args(argv)
    for v in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_PROFILE"):
        if os.environ.get(v):
            print(f"refusing to run with {v} set", file=sys.stderr)
            return 1
    problems = check_applicable()
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 2
    env = dict(os.environ, TF_IN_AUTOMATION="1", CHECKPOINT_DISABLE="1",
               TF_PLUGIN_CACHE_DIR=os.environ.get("TF_PLUGIN_CACHE_DIR", str(ROOT / ".tools" / "plugin-cache")),
               PATH=f"{ROOT / '.tools' / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}")
    selected = [m for m in MUTATIONS if not args.only or m.name == args.only]
    if not selected:  # a run that tests nothing proves nothing
        print(f"no mutation named {args.only!r}", file=sys.stderr)
        return 2
    survived = []
    with tempfile.TemporaryDirectory(prefix="pdr-mut-prepared-") as base:
        prepared = Path(base)
        dirs = {m.test_dir for m in selected}
        err = prepare(dirs, prepared, env)
        if err:
            print(err, file=sys.stderr)
            return 2
        broken = baseline(dirs, env, prepared)
        if broken:
            print(f"BASELINE FAILED in {', '.join(broken)} (fails without any mutation)", file=sys.stderr)
            return 1
        with ThreadPoolExecutor(max_workers=max(1, min(args.jobs, len(selected)))) as pool:
            futures = [(m, pool.submit(run, m, env, prepared)) for m in selected]
            for m, f in futures:  # results in the declared order
                ok = f.result()
                print(f"{'detected' if ok else 'SURVIVED'}  {m.name}", flush=True)
                if not ok:
                    survived.append(m.name)
    print(f"{len(selected) - len(survived)} of {len(selected)} mutations detected")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())

