# Persistent IAM of the guardrails root (item 0.2-04, ADR 0007, ADR 0008, ADR 0010 proposed):
# - the GitHub OIDC provider and one role per responsibility (deploy, remove-only cleanup, workload
#   run, audit and cost reconciliation, image publication; github.tf). Each role trusts exactly one
#   repository, its own protected environments and, by default, its workflow files on the default
#   branch (job_workflow_ref). No branch or wildcard subjects, no access keys.
# - the permissions boundary every campaign role must carry;
# - the watchdog role, whose destructive actions are limited to resources tagged for this project.
# Every GitHub role carries the same explicit Deny statements (guardrail_denies): no GitHub role
# may change identities outside the campaign roles, the watchdog, the budget and alerts, the
# Terraform state bucket or the audit trail. Roles and policies of the guardrails root are applied
# by the owner from a local session, never by a GitHub role (docs/17-oidc-iam-roles.md).
# The policies are a first version: IAM evaluation cannot be tested offline, so they are verified
# in the smoke test (v0.8.0) and then narrowed from CloudTrail with IAM Access Analyzer.

locals {
  p         = "aws"
  acct      = var.account_id
  reg       = var.region
  oidc_host = "token.actions.githubusercontent.com"
  oidc_arn  = "arn:${local.p}:iam::${local.acct}:oidc-provider/${local.oidc_host}"
  boundary  = "arn:${local.p}:iam::${local.acct}:policy/pdr/pdr-boundary"
  in_region = { StringEquals = { "aws:RequestedRegion" = local.reg } }
  tagged    = { StringEquals = { "aws:ResourceTag/pdr:project" = "payer-data-readiness" } }

  # G1 (D-76): a destructive action on a resource that supports aws:ResourceTag needs the project
  # tag and a deployment ID (shared or permanent resources carry no deployment ID), in us-east-1.
  campaign_tagged = {
    StringEquals = { "aws:ResourceTag/pdr:project" = "payer-data-readiness", "aws:RequestedRegion" = var.region }
    Null         = { "aws:ResourceTag/pdr:deployment-id" = "false" }
  }

  # G2 (D-76): the ownership and lifecycle tags read by the inventory, the cleanup and the watchdog.
  control_tag_keys = ["pdr:project", "pdr:deployment-id", "pdr:expires-at", "pdr:lifecycle"]
  control_tag_sid  = { "pdr:project" = "Project", "pdr:deployment-id" = "DeploymentId", "pdr:expires-at" = "ExpiresAt", "pdr:lifecycle" = "Lifecycle" }
  # Every tag-removing action of the services the roles reach. No GitHub role removes a tag.
  tag_remove_actions = [
    "ec2:DeleteTags", "rds:RemoveTagsFromResource", "ecs:UntagResource", "logs:UntagResource", "logs:UntagLogGroup",
    "states:UntagResource", "scheduler:UntagResource", "lambda:UntagResource", "ecr:UntagResource",
    "secretsmanager:UntagResource", "iam:UntagRole", "elasticloadbalancing:RemoveTags", "sns:UntagResource",
    "s3:DeleteBucketTagging", "s3:DeleteObjectTagging",
  ]
  # Every tag-writing action. Only the deploy role writes tags, at creation (EC2) or on campaign names.
  tag_write_actions = [
    "ec2:CreateTags", "rds:AddTagsToResource", "ecs:TagResource", "logs:TagResource", "logs:TagLogGroup",
    "states:TagResource", "scheduler:TagResource", "lambda:TagResource", "ecr:TagResource",
    "secretsmanager:TagResource", "iam:TagRole", "elasticloadbalancing:AddTags", "sns:TagResource",
    "s3:PutBucketTagging", "s3:PutObjectTagging",
  ]
  # The EC2 actions the campaign creates resources with; the provider sends tags in each of them
  # (TagSpecifications, AWS provider 6.75.0), so ec2:CreateTags is needed only with ec2:CreateAction.
  ec2_create_actions = [
    "CreateVpc", "CreateSubnet", "CreateInternetGateway", "CreateRouteTable", "CreateSecurityGroup",
    "AuthorizeSecurityGroupIngress", "AuthorizeSecurityGroupEgress", "CreateVpcEndpoint", "AllocateAddress", "CreateNatGateway",
  ]
  # The EC2 removals of a campaign network (official reference: each supports aws:ResourceTag).
  ec2_remove_actions = [
    "ec2:DeleteVpc", "ec2:DeleteSubnet", "ec2:DeleteInternetGateway", "ec2:DetachInternetGateway",
    "ec2:DeleteRouteTable", "ec2:DeleteRoute", "ec2:DisassociateRouteTable", "ec2:DeleteSecurityGroup",
    "ec2:RevokeSecurityGroupIngress", "ec2:RevokeSecurityGroupEgress", "ec2:DeleteVpcEndpoints",
    "ec2:ReleaseAddress", "ec2:DeleteNatGateway",
  ]
  # D1 (D-76): the account's default VPCs, from a read-only data source of the guardrails root at
  # plan time. Never written in the repository.
  default_vpc_arns = [for id in var.protected_vpc_ids : "arn:${local.p}:ec2:${local.reg}:${local.acct}:vpc/${id}"]

  # Campaign resources are named pdr-<environment>-<experiment>-... (modules/context); the
  # environments are the validated set of modules/context. Guardrail resources never use these
  # prefixes (pdr-github-*, pdr-watchdog*, pdr-guardrails-*, pdr-tfstate-*, pdr-boundary).
  campaign_environments = ["local", "smoke", "standard", "benchmark", "ha"]
  campaign_prefixes     = [for e in local.campaign_environments : "pdr-${e}-"]
  campaign_role_arns    = [for c in local.campaign_prefixes : "arn:${local.p}:iam::${local.acct}:role/pdr/${c}*"]
  campaign_buckets      = flatten([for c in local.campaign_prefixes : ["arn:${local.p}:s3:::${c}*", "arn:${local.p}:s3:::${c}*/*"]])
  campaign_bucket_arns  = [for c in local.campaign_prefixes : "arn:${local.p}:s3:::${c}*"] # buckets, not objects
  # The evidence package objects of campaign evidence buckets (modules/s3: <name prefix>-ev-<suffix>, keys evidence/...).
  campaign_evidence_objects = [for c in local.campaign_prefixes : "arn:${local.p}:s3:::${c}*-ev-*/evidence/*"]
  # ADR 0014 D2c: the campaign's alert topic (modules/observability, <name prefix>-alerts). The
  # guardrails topic (pdr-guardrails-*) is outside these prefixes and keeps its Deny.
  campaign_topics = [for c in local.campaign_prefixes : "arn:${local.p}:sns:${local.reg}:${local.acct}:${c}*-alerts"]
  kms_keys        = "arn:${local.p}:kms:${local.reg}:${local.acct}:key/*"
  sqs_queues      = "arn:${local.p}:sqs:${local.reg}:${local.acct}:*"

  # ADR 0014 D2a: the residual inventory (lifecycle/pdr_lifecycle/inventory.py) lists KMS keys and
  # SQS queues although no GitHub role may create either: the audit must not assume what can exist.
  # Only the roles that run the inventory (cleanup: destroy, reconcile, cleanup.yml; audit) get
  # them. ListKeys and ListQueues take no resource ("*" is the only form IAM accepts); the
  # per-resource reads are scoped to this account and region. No KMS or SQS write anywhere.
  inventory_reads = [
    { Sid = "InventoryListings", Effect = "Allow", Action = ["kms:ListKeys", "sqs:ListQueues"], Resource = "*", Condition = local.in_region },
    { Sid = "InventoryTagReads", Effect = "Allow", Action = ["kms:DescribeKey", "kms:ListResourceTags", "sqs:ListQueueTags"], Resource = [local.kms_keys, local.sqs_queues] },
  ]
  run_buckets = flatten([for c in local.campaign_prefixes : [
    "arn:${local.p}:s3:::${c}*-in-*", "arn:${local.p}:s3:::${c}*-in-*/*",
    "arn:${local.p}:s3:::${c}*-ev-*", "arn:${local.p}:s3:::${c}*-ev-*/*",
  ]])

  # Guardrails: the Terraform state bucket and the deployment registry inside it (D-62).
  state_bucket   = "arn:${local.p}:s3:::pdr-tfstate-*"
  state_objects  = "arn:${local.p}:s3:::pdr-tfstate-*/*"
  campaign_state = "arn:${local.p}:s3:::pdr-tfstate-*/campaigns/*"
  state_locks    = "arn:${local.p}:s3:::pdr-tfstate-*/campaigns/*.tflock"
  registry       = "arn:${local.p}:s3:::pdr-tfstate-*/registry/deployments.json"
  # A-71: one lease object per deployment, written with S3 conditional requests and never deleted.
  leases = "arn:${local.p}:s3:::pdr-tfstate-*/leases/*"
  # W4: a lease write with neither conditional header (a blind overwrite) is denied. IAM sees only
  # whether a header is present; S3 checks its value (412 on a wrong ETag) and the lease code checks
  # the holder. The state bucket policy (modules/budget-guardrails) adds the value checks for every
  # principal, break-glass included.
  lease_unconditional_write = { Null = { "s3:if-match" = "true", "s3:if-none-match" = "true" } }

  # A-81: the persistent image registry (modules/image-registry), pdr-images/<image>. Published only
  # by the publish role; never changed, emptied or deleted by any other GitHub role.
  image_registry     = "arn:${local.p}:ecr:${local.reg}:${local.acct}:repository/pdr-images/*"
  publish_role       = "arn:${local.p}:iam::${local.acct}:role/pdr/pdr-github-publish"
  image_push_actions = ["ecr:PutImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload"]

  # F-12 (2026-12-12): ec2:DeleteNatGateway and ec2:DeleteVpcEndpoints have no ec2:Vpc key (Service
  # Authorization Reference: aws:ResourceTag, ec2:ResourceTag and ec2:Region only), so the
  # default-VPC deny cannot reach them; the M-pre simulation showed it (W12). Instead every
  # mandatory identification is checked on its own, one Deny statement per condition: a missing
  # or wrong project tag, a missing or malformed deployment ID, a missing or foreign Name. One
  # statement holding several conditions would deny only when all of them hold (AND), so a
  # resource failing a single check would pass. A negated operator (StringNotEquals,
  # StringNotLike) is true when the key is absent, and the Null statements deny the absent key
  # explicitly as well. IAM cannot compare two tags nor tell one deployment from another: that the
  # resource belongs to the deployment being removed, sits in that deployment's VPC and outside a
  # default VPC is checked by the code (cleanup.assess, watchdog.select), fail closed.
  # The six statements live in nat-endpoint-protection.json, shared with
  # tests/test_f12_nat_endpoint.py, which evaluates them against each scenario. Their deployment-ID
  # and Name patterns follow tools/lifecycle/campaign.py new_deployment_id
  # (<profile>-<MMDDHHMM>-<token>, Name <name prefix>-<role>) for the environments above.
  f12_denies = jsondecode(file("${path.module}/nat-endpoint-protection.json"))

  read_only_actions = [
    "ec2:Describe*", "rds:Describe*", "rds:ListTagsForResource", "ecs:Describe*", "ecs:List*",
    "logs:Describe*", "logs:ListTagsForResource", "states:Describe*", "states:List*", "scheduler:Get*", "scheduler:List*",
    "lambda:Get*", "lambda:List*", "ecr:Describe*", "ecr:List*", "ecr:GetLifecyclePolicy", "ecr:GetRepositoryPolicy",
    "secretsmanager:DescribeSecret", "secretsmanager:ListSecrets", "elasticloadbalancing:Describe*",
    "cloudwatch:Describe*", "cloudwatch:List*", "sns:Get*", "sns:List*", "tag:GetResources", "sts:GetCallerIdentity",
    "s3:ListAllMyBuckets", "budgets:ViewBudget",
  ]

  # Explicit Deny statements carried by every GitHub role (D-73 proposed). An explicit Deny wins
  # over any Allow, including an Allow added later by mistake.
  guardrail_denies = concat([
    {
      # Identity: no GitHub role may write to an IAM entity other than a campaign role. This keeps
      # every role away from its own trust policy and policy, the other GitHub roles, the
      # watchdog and its scheduler role, the boundary policy, the OIDC provider and users.
      Sid         = "DenyIdentityOutsideCampaignRoles"
      Effect      = "Deny"
      Action      = ["iam:Add*", "iam:Attach*", "iam:Create*", "iam:Delete*", "iam:Detach*", "iam:PassRole", "iam:Put*", "iam:Remove*", "iam:Set*", "iam:Tag*", "iam:Untag*", "iam:Update*", "iam:Upload*"]
      NotResource = local.campaign_role_arns
    },
    {
      Sid      = "DenyIdentityEscalation"
      Effect   = "Deny"
      Action   = ["iam:CreateUser", "iam:CreateAccessKey", "iam:CreateLoginProfile", "iam:AttachUserPolicy", "iam:PutUserPolicy", "iam:DeleteRolePermissionsBoundary", "iam:CreatePolicyVersion", "iam:SetDefaultPolicyVersion", "iam:UpdateRole", "iam:CreateOpenIDConnectProvider", "iam:DeleteOpenIDConnectProvider", "iam:UpdateOpenIDConnectProviderThumbprint", "iam:AddClientIDToOpenIDConnectProvider", "iam:RemoveClientIDFromOpenIDConnectProvider", "sts:AssumeRole", "organizations:*", "account:*"]
      Resource = "*"
    },
    {
      # The watchdog (ADR 0008) must keep running whatever a campaign workflow does.
      Sid    = "DenyWatchdogChanges"
      Effect = "Deny"
      Action = ["lambda:*", "scheduler:*", "logs:Associate*", "logs:Create*", "logs:Delete*", "logs:Disassociate*", "logs:Put*", "logs:Tag*", "logs:Untag*"]
      Resource = [
        "arn:${local.p}:lambda:*:${local.acct}:function:pdr-watchdog*",
        "arn:${local.p}:scheduler:*:${local.acct}:schedule/*/pdr-watchdog*",
        "arn:${local.p}:logs:*:${local.acct}:log-group:/aws/lambda/pdr-watchdog*",
      ]
    },
    {
      # Cost controls and the audit trail: the budget, its alert topic, Cost Explorer settings and CloudTrail.
      Sid      = "DenyCostAndAuditControls"
      Effect   = "Deny"
      Action   = ["budgets:Create*", "budgets:Delete*", "budgets:Execute*", "budgets:Modify*", "budgets:Update*", "ce:Create*", "ce:Delete*", "ce:Update*", "cloudtrail:Delete*", "cloudtrail:Put*", "cloudtrail:Stop*", "cloudtrail:Update*"]
      Resource = "*"
    },
    {
      Sid      = "DenyAlertTopicChanges"
      Effect   = "Deny"
      Action   = ["sns:*"]
      Resource = ["arn:${local.p}:sns:*:${local.acct}:pdr-guardrails-*"]
    },
    {
      # The Terraform state bucket: no deletion, no configuration change, no version removal.
      Sid      = "DenyStateBucketChanges"
      Effect   = "Deny"
      Action   = ["s3:BypassGovernanceRetention", "s3:DeleteBucket*", "s3:DeleteObjectVersion*", "s3:PutBucket*", "s3:PutEncryptionConfiguration", "s3:PutLifecycleConfiguration", "s3:PutObjectAcl", "s3:PutObjectLegalHold", "s3:PutObjectRetention", "s3:PutReplicationConfiguration"]
      Resource = [local.state_bucket, local.state_objects]
    },
    {
      # A-81: no GitHub role (publish included) creates, deletes, empties or reconfigures the
      # persistent image registry; its settings change only through the guardrails root.
      Sid    = "DenyImageRegistryChanges"
      Effect = "Deny"
      Action = ["ecr:CreateRepository", "ecr:DeleteRepository", "ecr:BatchDeleteImage", "ecr:PutLifecyclePolicy",
        "ecr:DeleteLifecyclePolicy", "ecr:SetRepositoryPolicy", "ecr:DeleteRepositoryPolicy", "ecr:PutImageTagMutability",
      "ecr:PutImageScanningConfiguration", "ecr:TagResource", "ecr:UntagResource", "ecr:ReplicateImage"]
      Resource = [local.image_registry]
    },
    {
      # A-81: publication and consumption are separate. Only the publish role pushes an image,
      # anywhere; deploy, run, cleanup and audit can only read and pull.
      Sid       = "DenyImagePushExceptPublish"
      Effect    = "Deny"
      Action    = local.image_push_actions
      Resource  = "*"
      Condition = { ArnNotEquals = { "aws:PrincipalArn" = local.publish_role } }
    },
    {
      # The deployment registry and the leases are never deleted (A-71: a lease is released by an
      # overwrite, so a takeover always needs the current version's ETag).
      Sid      = "DenyRegistryDeletion"
      Effect   = "Deny"
      Action   = ["s3:DeleteObject"]
      Resource = [local.registry, local.leases]
    },
    {
      # W4: no blind overwrite of a lease (version removal is denied by DenyStateBucketChanges).
      Sid       = "DenyUnconditionalLeaseWrites"
      Effect    = "Deny"
      Action    = ["s3:PutObject"]
      Resource  = [local.leases]
      Condition = local.lease_unconditional_write
    },
    {
      Sid       = "DenyOtherRegions"
      Effect    = "Deny"
      NotAction = ["iam:*", "sts:*", "budgets:*", "ce:*", "s3:ListAllMyBuckets", "tag:GetResources"]
      Resource  = "*"
      Condition = { StringNotEquals = { "aws:RequestedRegion" = local.reg } }
    },
    {
      # G2: no GitHub role removes a tag, so no resource can be hidden from the inventory, the
      # cleanup or the watchdog by stripping its ownership tags.
      Sid      = "DenyTagRemoval"
      Effect   = "Deny"
      Action   = local.tag_remove_actions
      Resource = "*"
    },
    # G2 control-tag rewrites: see deploy_tag_control (ADR 0015). Every other GitHub role keeps
    # DenyTagWrites, which denies all tag writes.
    {
      # D2: shared or permanent resources (pdr:lifecycle = permanent) are never removed.
      Sid    = "DenyPermanentRemoval"
      Effect = "Deny"
      Action = concat(local.ec2_remove_actions, [
        "sns:DeleteTopic", "ecs:PutClusterCapacityProviders", "rds:DeleteDBInstance", "rds:DeleteDBSubnetGroup", "rds:DeleteDBParameterGroup", "ecs:DeleteCluster",
        "ecs:DeleteTaskDefinitions", "logs:DeleteLogGroup", "states:DeleteStateMachine", "lambda:DeleteFunction",
        "ecr:DeleteRepository", "ecr:DeleteLifecyclePolicy", "ecr:BatchDeleteImage", "secretsmanager:DeleteSecret",
        "iam:DeleteRole", "iam:DeleteRolePolicy", "iam:DetachRolePolicy",
      ])
      Resource  = "*"
      Condition = { StringEquals = { "aws:ResourceTag/pdr:lifecycle" = "permanent" } }
    },
    # The two default VPC statements exist only when the account has a default VPC (an empty
    # Resource list is invalid IAM).
    ], slice([
      {
        # D1: the account's default VPCs. EC2 has no condition key for "default VPC", so they are
        # named by ARN (computed at plan time, never committed); their contents through ec2:Vpc.
        Sid      = "DenyDefaultVpc"
        Effect   = "Deny"
        Action   = ["ec2:*"]
        Resource = local.default_vpc_arns
      },
      {
        # Subnets, security groups, route tables and interfaces in a default VPC (ec2:Vpc is a
        # resource key; read actions carry no resource, so they are unaffected).
        Sid       = "DenyDefaultVpcContents"
        Effect    = "Deny"
        Action    = ["ec2:*"]
        Resource  = "*"
        Condition = { ArnEquals = { "ec2:Vpc" = local.default_vpc_arns } }
      },
  ], 0, length(local.default_vpc_arns) == 0 ? 0 : 2))

  # G2, ADR 0015 (D-97): a control tag that a resource already carries is never rewritten with
  # another value (no re-attribution to another deployment, no change of project, expiry or
  # lifecycle). One statement per key compares the resource's tag with the request's. When a
  # service authorizes tagging at creation, it puts the request's tags in aws:ResourceTag (measured
  # in C1 rc.2 cycle 1 for IAM, Logs, Secrets Manager, RDS, ECS and SNS), so the two are equal
  # there and creation is allowed. A request that omits the key resolves to 'absent' and is
  # denied. Untagged resources (Null) stay taggable, as before. The deploy role alone writes tags,
  # so this is its own managed policy (github.tf): the shared one is close to 6,144 characters.
  deploy_tag_control = [for k in local.control_tag_keys : {
    Sid      = "DenyControlTagRewrite${local.control_tag_sid[k]}"
    Effect   = "Deny"
    Action   = local.tag_write_actions
    Resource = "*"
    Condition = {
      "ForAnyValue:StringEquals" = { "aws:TagKeys" = [k] }
      Null                       = { "aws:ResourceTag/${k}" = "false" }
      StringNotEquals            = { "aws:ResourceTag/${k}" = "$${aws:RequestTag/${k}, 'absent'}" }
    }
  }]

  # G2: roles other than deploy write no tag at all.
  deny_tag_writes = {
    Sid      = "DenyTagWrites"
    Effect   = "Deny"
    Action   = local.tag_write_actions
    Resource = "*"
  }

  # Roles other than deploy never write Terraform state or the registry.
  deny_state_writes = {
    Sid      = "DenyStateAndRegistryWrites"
    Effect   = "Deny"
    Action   = ["s3:DeleteObject", "s3:PutObject"]
    Resource = [local.state_objects]
  }

  deploy_allow = [
    { Sid = "ReadOnly", Effect = "Allow", Action = local.read_only_actions, Resource = "*" },
    {
      # Creation and configuration of the campaign network. IDs are unknown before creation, so
      # "*" in us-east-1; default VPCs are denied (D1). The revokes lock the VPC's own default
      # security group at creation, which is untagged by design (A-70).
      Sid    = "Network"
      Effect = "Allow"
      Action = [
        "ec2:CreateVpc", "ec2:ModifyVpcAttribute", "ec2:CreateSubnet", "ec2:ModifySubnetAttribute",
        "ec2:CreateInternetGateway", "ec2:AttachInternetGateway", "ec2:CreateRouteTable", "ec2:CreateRoute",
        "ec2:AssociateRouteTable", "ec2:CreateSecurityGroup", "ec2:AuthorizeSecurityGroupIngress",
        "ec2:AuthorizeSecurityGroupEgress", "ec2:RevokeSecurityGroupIngress", "ec2:RevokeSecurityGroupEgress",
        "ec2:ModifySecurityGroupRules", "ec2:UpdateSecurityGroupRuleDescriptionsEgress",
        "ec2:UpdateSecurityGroupRuleDescriptionsIngress", "ec2:CreateVpcEndpoint", "ec2:ModifyVpcEndpoint",
        "ec2:AllocateAddress", "ec2:CreateNatGateway",
      ]
      Resource  = "*"
      Condition = local.in_region
    },
    {
      # G2: EC2 tags only inside a creating call (ec2:CreateAction), never on an existing resource.
      Sid       = "TagOnCreate"
      Effect    = "Allow"
      Action    = ["ec2:CreateTags"]
      Resource  = "*"
      Condition = { StringEquals = { "ec2:CreateAction" = local.ec2_create_actions, "aws:RequestedRegion" = var.region } }
    },
    {
      # G1: removals only on resources tagged for this project with a deployment ID.
      Sid       = "NetworkRemove"
      Effect    = "Allow"
      Action    = local.ec2_remove_actions
      Resource  = "*"
      Condition = local.campaign_tagged
    },
    {
      # Campaign buckets only (pdr-<environment>-...): the state bucket is not matched.
      Sid      = "Buckets"
      Effect   = "Allow"
      Action   = ["s3:CreateBucket", "s3:DeleteBucket", "s3:PutBucket*", "s3:GetBucket*", "s3:DeleteBucketPolicy", "s3:PutLifecycleConfiguration", "s3:GetLifecycleConfiguration", "s3:PutEncryptionConfiguration", "s3:GetEncryptionConfiguration", "s3:GetAccelerateConfiguration", "s3:GetReplicationConfiguration", "s3:ListBucket", "s3:ListBucketVersions", "s3:DeleteObject", "s3:DeleteObjectVersion", "s3:GetObject", "s3:PutObject"]
      Resource = local.campaign_buckets
    },
    {
      # Terraform state of the campaign root (key campaigns/<deployment id>.tfstate) and its S3 lock file.
      Sid      = "CampaignState"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject"]
      Resource = [local.campaign_state]
    },
    { Sid = "CampaignStateLocks", Effect = "Allow", Action = ["s3:DeleteObject"], Resource = [local.state_locks] },
    { Sid = "StateBucketList", Effect = "Allow", Action = ["s3:ListBucket", "s3:GetBucketVersioning"], Resource = [local.state_bucket] },
    {
      # D-62: the deployment is registered before apply and deregistered after destroy (ADR 0008).
      Sid      = "Registry"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject"]
      Resource = [local.registry]
    },
    # A-71: the deployment's lease (conditional writes need s3:GetObject and s3:PutObject).
    { Sid = "Leases", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [local.leases] },
    {
      Sid      = "Registries"
      Effect   = "Allow"
      Action   = ["ecr:CreateRepository", "ecr:DeleteRepository", "ecr:PutLifecyclePolicy", "ecr:DeleteLifecyclePolicy", "ecr:PutImageScanningConfiguration", "ecr:PutImageTagMutability", "ecr:TagResource", "ecr:BatchDeleteImage"]
      Resource = ["arn:${local.p}:ecr:${local.reg}:${local.acct}:repository/pdr-*"]
    },
    {
      Sid    = "Databases"
      Effect = "Allow"
      Action = ["rds:CreateDBInstance", "rds:DeleteDBInstance", "rds:ModifyDBInstance", "rds:RebootDBInstance",
        "rds:CreateDBSubnetGroup", "rds:DeleteDBSubnetGroup", "rds:ModifyDBSubnetGroup", "rds:CreateDBParameterGroup",
      "rds:DeleteDBParameterGroup", "rds:ModifyDBParameterGroup", "rds:AddTagsToResource"]
      Resource = ["arn:${local.p}:rds:${local.reg}:${local.acct}:db:pdr-*", "arn:${local.p}:rds:${local.reg}:${local.acct}:subgrp:pdr-*", "arn:${local.p}:rds:${local.reg}:${local.acct}:pg:pdr-*"]
    },
    {
      Sid      = "DatabaseManagedSecret"
      Effect   = "Allow"
      Action   = ["secretsmanager:CreateSecret", "secretsmanager:DeleteSecret", "secretsmanager:TagResource", "secretsmanager:RotateSecret"]
      Resource = ["arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:rds!*"]
    },
    # ADR 0014: CreateDBInstance with a managed master password describes aws/secretsmanager as the
    # caller (RDS user guide, Secrets Manager integration). Read only, this account and region.
    { Sid = "DatabaseSecretKey", Effect = "Allow", Action = ["kms:DescribeKey"], Resource = [local.kms_keys] },
    # ADR 0014 D2c: the campaign alert topic. The provider creates it with its tags, then sets the
    # KMS attribute (AWS provider 6.75.0 resourceTopicCreate); tag changes go through TagResource.
    # Creation and tagging need the project tags in the request; changes and the delete need them
    # on the topic. Reads come from ReadOnly; the delete keeps every cleanup action a deploy action.
    {
      Sid       = "AlertTopicCreate"
      Effect    = "Allow"
      Action    = ["sns:CreateTopic", "sns:TagResource"]
      Resource  = local.campaign_topics
      Condition = { StringEquals = { "aws:RequestTag/pdr:project" = "payer-data-readiness" }, Null = { "aws:RequestTag/pdr:deployment-id" = "false" } }
    },
    # A later tag change (only the changed keys) needs the tags on the topic; the deploy role's
    # DenyControlTagRewrite* statements (ADR 0015) still refuse any change of a control tag's value.
    { Sid = "AlertTopicChange", Effect = "Allow", Action = ["sns:SetTopicAttributes", "sns:TagResource", "sns:DeleteTopic"], Resource = local.campaign_topics, Condition = local.campaign_tagged },
    {
      # A-58: the SMART client keys' secrets of each campaign (modules/smart-keys). Created
      # empty and deleted; never a value (no PutSecretValue or GetSecretValue for this role).
      Sid      = "SmartKeySecrets"
      Effect   = "Allow"
      Action   = ["secretsmanager:CreateSecret", "secretsmanager:DeleteSecret", "secretsmanager:TagResource", "secretsmanager:GetResourcePolicy"]
      Resource = ["arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:pdr-*/smart/*"]
    },
    {
      Sid    = "Containers"
      Effect = "Allow"
      Action = ["ecs:CreateCluster", "ecs:DeleteCluster", "ecs:UpdateCluster", "ecs:PutClusterCapacityProviders",
      "ecs:TagResource", "ecs:DeleteTaskDefinitions"]
      Resource = ["arn:${local.p}:ecs:${local.reg}:${local.acct}:cluster/pdr-*", "arn:${local.p}:ecs:${local.reg}:${local.acct}:task-definition/pdr-*"]
    },
    # The official reference lists no resource type for these two: they cannot be scoped below "*".
    { Sid = "TaskDefinitionRevisions", Effect = "Allow", Action = ["ecs:RegisterTaskDefinition", "ecs:DeregisterTaskDefinition"], Resource = "*", Condition = local.in_region },
    # 0.8-66 (C1 rc.3 cycle 1): the provider validates a state machine definition before creating it.
    # The reference lists no resource type and no condition key for it (read-only, no resource is
    # touched): "*" in this region is the narrowest scope AWS supports.
    { Sid = "ValidateStateMachines", Effect = "Allow", Action = ["states:ValidateStateMachineDefinition"], Resource = "*", Condition = local.in_region },
    {
      # The watchdog's function, schedule and log group match these patterns too; DenyWatchdogChanges excludes them.
      Sid    = "LogsStatesSchedulesFunctions"
      Effect = "Allow"
      Action = ["logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy", "logs:TagResource",
        "states:CreateStateMachine", "states:DeleteStateMachine", "states:UpdateStateMachine", "states:TagResource",
        "scheduler:CreateSchedule", "scheduler:DeleteSchedule", "scheduler:UpdateSchedule",
      "lambda:CreateFunction", "lambda:DeleteFunction", "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration", "lambda:TagResource"]
      Resource = [
        "arn:${local.p}:logs:${local.reg}:${local.acct}:log-group:/pdr/*", "arn:${local.p}:logs:${local.reg}:${local.acct}:log-group:/aws/lambda/pdr-*",
        "arn:${local.p}:states:${local.reg}:${local.acct}:stateMachine:pdr-*", "arn:${local.p}:scheduler:${local.reg}:${local.acct}:schedule/*/pdr-*",
        "arn:${local.p}:lambda:${local.reg}:${local.acct}:function:pdr-*",
      ]
    },
    {
      Sid       = "CreateBoundedRoles"
      Effect    = "Allow"
      Action    = ["iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy", "iam:PutRolePermissionsBoundary"]
      Resource  = local.campaign_role_arns
      Condition = { StringEquals = { "iam:PermissionsBoundary" = local.boundary } }
    },
    {
      Sid      = "ManageCampaignRoles"
      Effect   = "Allow"
      Action   = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole", "iam:DeleteRole", "iam:DeleteRolePolicy", "iam:DetachRolePolicy", "iam:TagRole", "iam:UpdateAssumeRolePolicy"]
      Resource = local.campaign_role_arns
    },
    {
      Sid       = "PassCampaignRoles"
      Effect    = "Allow"
      Action    = ["iam:PassRole"]
      Resource  = local.campaign_role_arns
      Condition = { StringEquals = { "iam:PassedToService" = ["ecs-tasks.amazonaws.com", "states.amazonaws.com", "lambda.amazonaws.com", "scheduler.amazonaws.com"] } }
    },
  ]

  # The shared Deny statements (guardrail_denies) are a managed policy attached to every GitHub
  # role (github.tf): inline policies are limited to 10,240 characters per role, and deploy's
  # Allow statements alone are close to it.
  deploy_policy = { Version = "2012-10-17", Statement = local.deploy_allow }

  # Cleanup (terraform destroy, the tag-scoped sweep, deregistration): reading and removing only,
  # plus stopping what Step Functions started. It can create, change, tag, pass or run nothing, so
  # its environment needs no reviewer (D-73). G1 (D-76): every removal on a resource type that
  # supports aws:ResourceTag (AWS Service Authorization Reference, docs/19 section 3) needs the
  # project tag and a deployment ID; the others keep the campaign name pattern, listed in docs/19.
  # Every action here is also one of the deploy role's (tested), so the two cannot drift apart.
  cleanup_allow = [
    { Sid = "ReadOnly", Effect = "Allow", Action = local.read_only_actions, Resource = "*" },
    # 0.8-66: terraform destroy plans first, and the plan validates a known state machine definition
    # (cleanup execute 49459007598 stopped there). Read-only; same narrowest scope as deploy's.
    { Sid = "ValidateStateMachines", Effect = "Allow", Action = ["states:ValidateStateMachineDefinition"], Resource = "*", Condition = local.in_region },
    { Sid = "NetworkRemove", Effect = "Allow", Action = local.ec2_remove_actions, Resource = "*", Condition = local.campaign_tagged },
    {
      Sid    = "RemoveTagged"
      Effect = "Allow"
      Action = [
        # ADR 0014: the destroy empties the cluster's capacity providers and deletes the alert topic
        "ecs:PutClusterCapacityProviders", "sns:DeleteTopic", "rds:DeleteDBInstance", "rds:DeleteDBSubnetGroup", "rds:DeleteDBParameterGroup", "ecs:DeleteCluster",
        "ecs:DeleteTaskDefinitions", "logs:DeleteLogGroup", "states:DeleteStateMachine", "lambda:DeleteFunction",
        "ecr:DeleteRepository", "ecr:DeleteLifecyclePolicy", "secretsmanager:DeleteSecret",
        "iam:DeleteRole", "iam:DeleteRolePolicy", "iam:DetachRolePolicy",
      ]
      Resource = concat([
        "arn:${local.p}:rds:${local.reg}:${local.acct}:db:pdr-*", "arn:${local.p}:rds:${local.reg}:${local.acct}:subgrp:pdr-*",
        "arn:${local.p}:rds:${local.reg}:${local.acct}:pg:pdr-*", "arn:${local.p}:ecs:${local.reg}:${local.acct}:cluster/pdr-*",
        "arn:${local.p}:ecs:${local.reg}:${local.acct}:task-definition/pdr-*", "arn:${local.p}:logs:${local.reg}:${local.acct}:log-group:/pdr/*",
        "arn:${local.p}:logs:${local.reg}:${local.acct}:log-group:/aws/lambda/pdr-*", "arn:${local.p}:states:${local.reg}:${local.acct}:stateMachine:pdr-*",
        "arn:${local.p}:lambda:${local.reg}:${local.acct}:function:pdr-*", "arn:${local.p}:ecr:${local.reg}:${local.acct}:repository/pdr-*",
        "arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:pdr-*/smart/*",
      ], local.campaign_role_arns, local.campaign_topics)
      Condition = local.campaign_tagged
    },
    {
      # The destroy refreshes aws_secretsmanager_secret, which reads the resource policy.
      Sid      = "SecretReads"
      Effect   = "Allow"
      Action   = ["secretsmanager:GetResourcePolicy"]
      Resource = ["arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:pdr-*/smart/*", "arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:rds!*"]
    },
    {
      Sid      = "CampaignRoleReads"
      Effect   = "Allow"
      Action   = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole"]
      Resource = local.campaign_role_arns
    },
    {
      # Not taggable (schedules), RDS-managed (master secret) or tag support not confirmed in the
      # reference (S3 buckets): the campaign name pattern is the IAM limit (docs/19 section 3).
      Sid      = "RemoveByName"
      Effect   = "Allow"
      Action   = ["scheduler:DeleteSchedule", "secretsmanager:DeleteSecret"]
      Resource = ["arn:${local.p}:scheduler:${local.reg}:${local.acct}:schedule/*/pdr-*", "arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:rds!*"]
    },
    {
      Sid    = "Buckets"
      Effect = "Allow"
      # Reads: what the AWS provider calls when the destroy refreshes aws_s3_bucket (found by the
      # guardrails plan review, 2026-12-11: accelerate and replication were missing).
      Action = ["s3:DeleteBucket", "s3:DeleteBucketPolicy", "s3:DeleteObject", "s3:DeleteObjectVersion", "s3:GetBucket*", "s3:GetObject",
      "s3:GetLifecycleConfiguration", "s3:GetEncryptionConfiguration", "s3:GetAccelerateConfiguration", "s3:GetReplicationConfiguration", "s3:ListBucket", "s3:ListBucketVersions"]
      Resource = local.campaign_buckets
    },
    {
      # ADR 0014: the destroy of the bucket configuration resources (AWS provider 6.75.0). S3
      # authorizes DeletePublicAccessBlock, DeleteBucketOwnershipControls, DeleteBucketEncryption
      # and DeleteBucketLifecycle with these Put actions; versioning is suspended, not deleted.
      Sid      = "BucketConfigurationRemoval"
      Effect   = "Allow"
      Action   = ["s3:PutBucketPublicAccessBlock", "s3:PutBucketOwnershipControls", "s3:PutEncryptionConfiguration", "s3:PutLifecycleConfiguration", "s3:PutBucketVersioning"]
      Resource = local.campaign_bucket_arns
    },
    {
      # 0.8-77 (C1 rc.4 cycle 1, run 49917263176): before removing an exported evidence bucket, the
      # destroy checks every object version against the exported sums (verify_evidence reads by
      # VersionId). Read only, evidence objects only.
      Sid      = "EvidenceVersionReads"
      Effect   = "Allow"
      Action   = ["s3:GetObjectVersion"]
      Resource = local.campaign_evidence_objects
    },
    { Sid = "TaskDefinitionRevisions", Effect = "Allow", Action = ["ecs:DeregisterTaskDefinition"], Resource = "*", Condition = local.in_region },
    { Sid = "StateBucketList", Effect = "Allow", Action = ["s3:ListBucket", "s3:GetBucketVersioning"], Resource = [local.state_bucket] },
    { Sid = "CampaignStateLocks", Effect = "Allow", Action = ["s3:DeleteObject"], Resource = [local.state_locks] },
    {
      # Terraform destroy writes the campaign state; deregistration rewrites the registry object.
      Sid      = "CampaignStateAndRegistry"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject"]
      Resource = [local.campaign_state, local.registry]
    },
    { Sid = "Leases", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [local.leases] },
    {
      Sid    = "StopRunningWork"
      Effect = "Allow"
      Action = ["ecs:StopTask", "states:StopExecution"]
      Resource = [
        "arn:${local.p}:ecs:${local.reg}:${local.acct}:task/pdr-*/*",
        "arn:${local.p}:states:${local.reg}:${local.acct}:execution:pdr-*:*",
      ]
    },
  ]
  cleanup_policy = { Version = "2012-10-17", Statement = concat(local.cleanup_allow, local.inventory_reads, [local.deny_tag_writes]) }

  # Workload run (smoke, benchmark, evidence export): starts and stops tasks and executions of an
  # existing campaign, stages inputs and reads evidence; creates, changes and deletes no infrastructure.
  run_policy = {
    Version = "2012-10-17"
    Statement = concat([
      {
        Sid      = "ReadOnly"
        Effect   = "Allow"
        Action   = ["ecs:Describe*", "ecs:List*", "states:Describe*", "states:List*", "logs:Describe*", "logs:GetLogEvents", "logs:FilterLogEvents", "sts:GetCallerIdentity", "tag:GetResources"]
        Resource = "*"
      },
      {
        Sid       = "RunTasks"
        Effect    = "Allow"
        Action    = ["ecs:RunTask"]
        Resource  = ["arn:${local.p}:ecs:${local.reg}:${local.acct}:task-definition/pdr-*"]
        Condition = { ArnLike = { "ecs:cluster" = "arn:${local.p}:ecs:${local.reg}:${local.acct}:cluster/pdr-*" } }
      },
      {
        Sid      = "ControlTasks"
        Effect   = "Allow"
        Action   = ["ecs:StopTask", "ecs:DescribeTasks"]
        Resource = ["arn:${local.p}:ecs:${local.reg}:${local.acct}:task/pdr-*/*"]
      },
      {
        Sid      = "StartExecutions"
        Effect   = "Allow"
        Action   = ["states:StartExecution"]
        Resource = ["arn:${local.p}:states:${local.reg}:${local.acct}:stateMachine:pdr-*"]
      },
      {
        Sid      = "ControlExecutions"
        Effect   = "Allow"
        Action   = ["states:StopExecution", "states:DescribeExecution", "states:GetExecutionHistory"]
        Resource = ["arn:${local.p}:states:${local.reg}:${local.acct}:execution:pdr-*:*"]
      },
      {
        # RunTask passes the task and execution roles of the definition.
        Sid       = "PassTaskRoles"
        Effect    = "Allow"
        Action    = ["iam:PassRole"]
        Resource  = local.campaign_role_arns
        Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
      },
      {
        # Input staging and evidence export: the input and evidence buckets of a campaign only.
        Sid      = "InputsAndEvidence"
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:GetObject", "s3:PutObject"]
        Resource = local.run_buckets
      },
      { Sid = "RegistryRead", Effect = "Allow", Action = ["s3:GetObject"], Resource = [local.registry] },
      {
        # A-58/D-69: the key-reading execution roles are passed only by the states role, by exact ARN.
        # Without this, RunTask with overrides could start a key family's task under a changed command
        # and read the keys from its logs.
        Sid      = "DenyPassingKeyRoles"
        Effect   = "Deny"
        Action   = ["iam:PassRole"]
        Resource = [for c in local.campaign_prefixes : "arn:${local.p}:iam::${local.acct}:role/pdr/${c}*-exec-*"]
      },
    ], [local.deny_state_writes, local.deny_tag_writes])
  }

  # Residual audit (ADR 0008) and cost reconciliation (02-cost-estimate.md section 6): read only.
  # ce:GetCostAndUsage is charged per request; tools/lifecycle/billing.py caps and caches it.
  audit_policy = {
    Version = "2012-10-17"
    Statement = concat([
      { Sid = "ReadOnly", Effect = "Allow", Action = concat(local.read_only_actions, ["iam:GetRole", "iam:ListRoles", "iam:ListRoleTags"]), Resource = "*" },
      { Sid = "CostAndUsage", Effect = "Allow", Action = ["ce:GetCostAndUsage"], Resource = "*" },
      { Sid = "RegistryRead", Effect = "Allow", Action = ["s3:GetObject"], Resource = [local.registry, local.leases] },
      # ADR 0014 D2b: the inventory reads a campaign bucket's tags and versions; a refusal is an error.
      { Sid = "CampaignBucketReads", Effect = "Allow", Action = ["s3:GetBucketTagging", "s3:ListBucketVersions"], Resource = local.campaign_bucket_arns },
    ], local.inventory_reads, [local.deny_state_writes, local.deny_tag_writes])
  }

  # Image publication: push by digest into the campaign's immutable repositories; never changes a
  # repository's settings, deletes images or repositories, or reads anything else.
  publish_policy = {
    Version = "2012-10-17"
    Statement = concat([
      { Sid = "RegistryLogin", Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      {
        # A-81: push to the persistent registry only (pdr-images/*), never to a campaign's
        # repositories; read its scan findings to gate the publication.
        Sid      = "PushImages"
        Effect   = "Allow"
        Action   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload", "ecr:DescribeImages", "ecr:DescribeImageScanFindings", "ecr:DescribeRepositories", "ecr:GetDownloadUrlForLayer", "ecr:InitiateLayerUpload", "ecr:ListImages", "ecr:PutImage", "ecr:UploadLayerPart"]
        Resource = [local.image_registry]
      },
      {
        Sid      = "DenyRegistrySettings"
        Effect   = "Deny"
        Action   = ["ecr:BatchDeleteImage", "ecr:Create*", "ecr:Delete*", "ecr:PutImageScanningConfiguration", "ecr:PutImageTagMutability", "ecr:PutLifecyclePolicy", "ecr:PutRegistry*", "ecr:PutReplicationConfiguration", "ecr:SetRepositoryPolicy"]
        Resource = "*"
      },
    ], [local.deny_state_writes, local.deny_tag_writes])
  }

  boundary_policy = {
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "WorkloadCeiling"
        Effect = "Allow"
        Action = [
          "s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket", "s3:AbortMultipartUpload",
          "ecr:GetAuthorizationToken", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability",
          "logs:CreateLogStream", "logs:PutLogEvents", "logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery",
          "logs:DeleteLogDelivery", "logs:ListLogDeliveries", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies", "logs:DescribeLogGroups",
          "secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret",
          # A-58: the writer task stores and stages the SMART client keys (modules/iam-campaign).
          "secretsmanager:PutSecretValue", "secretsmanager:UpdateSecretVersionStage",
          "ecs:RunTask", "ecs:StopTask", "ecs:DescribeTasks", "iam:PassRole",
          "events:PutTargets", "events:PutRule", "events:DescribeRule", "lambda:InvokeFunction", "states:StartExecution",
          "states:ListExecutions", # 0.8-95: a state machine first looks for another run of itself (OneRunAtATime)
          "ec2:CreateNetworkInterface", "ec2:DescribeNetworkInterfaces", "ec2:DeleteNetworkInterface",
          "ec2:AssignPrivateIpAddresses", "ec2:UnassignPrivateIpAddresses", "sns:Publish", "cloudwatch:PutMetricData",
        ]
        Resource = "*"
      },
      {
        Sid       = "DenyOtherRegions"
        Effect    = "Deny"
        NotAction = ["iam:PassRole"]
        Resource  = "*"
        Condition = { StringNotEquals = { "aws:RequestedRegion" = local.reg } }
      },
      {
        # A campaign role passes only campaign roles (never a GitHub role or the watchdog's).
        Sid         = "DenyPassingOtherRoles"
        Effect      = "Deny"
        Action      = ["iam:PassRole"]
        NotResource = local.campaign_role_arns
      },
      {
        # Data only in campaign buckets: never the state bucket (state, registry) or another bucket.
        Sid         = "DenyDataOutsideCampaign"
        Effect      = "Deny"
        Action      = ["s3:AbortMultipartUpload", "s3:DeleteObject", "s3:GetObject", "s3:ListBucket", "s3:PutObject"]
        NotResource = local.campaign_buckets
      },
      {
        # Secrets only of the campaign: RDS-managed master secrets and the SMART key secrets.
        Sid         = "DenySecretsOutsideCampaign"
        Effect      = "Deny"
        Action      = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue", "secretsmanager:PutSecretValue", "secretsmanager:UpdateSecretVersionStage"]
        NotResource = ["arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:rds!*", "arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:pdr-*"]
      },
      {
        Sid         = "DenyImagesOutsideCampaign"
        Effect      = "Deny"
        Action      = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
        NotResource = ["arn:${local.p}:ecr:${local.reg}:${local.acct}:repository/pdr-*"]
      },
      {
        # Work is started, and runs are listed, only on campaign definitions, functions and state machines
        # (never the watchdog).
        Sid    = "DenyWorkOutsideCampaign"
        Effect = "Deny"
        Action = ["ecs:RunTask", "lambda:InvokeFunction", "states:ListExecutions", "states:StartExecution"]
        NotResource = concat(
          [for c in local.campaign_prefixes : "arn:${local.p}:ecs:${local.reg}:${local.acct}:task-definition/${c}*"],
          [for c in local.campaign_prefixes : "arn:${local.p}:lambda:${local.reg}:${local.acct}:function:${c}*"],
          [for c in local.campaign_prefixes : "arn:${local.p}:states:${local.reg}:${local.acct}:stateMachine:${c}*"],
        )
      },
      {
        # Workloads never touch Terraform state, the registry or the watchdog.
        Sid      = "DenyGuardrails"
        Effect   = "Deny"
        Action   = ["s3:DeleteObject", "s3:PutObject", "lambda:InvokeFunction"]
        Resource = [local.state_objects, "arn:${local.p}:lambda:*:${local.acct}:function:pdr-watchdog*"]
      },
    ]
  }

  # W1 (D-79): the watchdog's destructive calls, the same list as watchdog.ACTIONS.
  watchdog_actions = ["ecs:StopTask", "rds:DeleteDBInstance", "ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints",
  "elasticloadbalancing:DeleteLoadBalancer", "ec2:ReleaseAddress"]
  watchdog_permanent      = { StringEquals = { "aws:ResourceTag/pdr:lifecycle" = "permanent" } }
  watchdog_in_default_vpc = { ArnEquals = { "ec2:Vpc" = local.default_vpc_arns } }

  watchdog_policy = {
    Version = "2012-10-17"
    Statement = concat([
      # D-62: the watchdog inventories only the services of its own actions (EC2, ELB, RDS, ECS:
      # lifecycle/pdr_lifecycle/watchdog.py INVENTORY); reads only.
      { Sid = "Inventory", Effect = "Allow", Action = ["tag:GetResources", "ec2:Describe*", "rds:Describe*", "rds:ListTagsForResource", "ecs:Describe*", "ecs:List*",
      "elasticloadbalancing:DescribeLoadBalancers", "elasticloadbalancing:DescribeTargetGroups", "elasticloadbalancing:DescribeTags"], Resource = "*" },
      {
        # D-62: the deployment registry (ADR 0008), one object in the guardrails state bucket; read only
        Sid      = "Registry"
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["arn:${local.p}:s3:::pdr-tfstate-*/registry/deployments.json"]
      },
      {
        # A-71: the watchdog takes a deployment's lease before acting (conditional writes only).
        Sid      = "Leases"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = [local.leases]
      },
      {
        # W4: the managed guardrails policy is not attached here, so its lease protections are
        # restated: no blind overwrite, no deletion and no version removal of a lease.
        Sid       = "DenyUnconditionalLeaseWrites"
        Effect    = "Deny"
        Action    = ["s3:PutObject"]
        Resource  = [local.leases]
        Condition = local.lease_unconditional_write
      },
      {
        Sid      = "DenyLeaseDeletion"
        Effect   = "Deny"
        Action   = ["s3:DeleteObject", "s3:DeleteObjectVersion"]
        Resource = [local.leases]
      },
      {
        # W1 (D-79): exactly the six calls of lifecycle/pdr_lifecycle/watchdog.py ACTIONS, on
        # resources tagged for the project with a deployment ID (G1, as the campaign roles), in
        # us-east-1. Every action supports aws:ResourceTag on its resource (Service Authorization
        # Reference, checked 2026-12-11; document 23). The managed guardrails policy is not
        # attached to this role, so its protections are restated here.
        Sid       = "DestroyTaggedOnly"
        Effect    = "Allow"
        Action    = local.watchdog_actions
        Resource  = "*"
        Condition = local.campaign_tagged
      },
      {
        # W1, D2: shared or permanent resources are never removed, whatever their other tags say.
        Sid       = "DenyPermanentRemoval"
        Effect    = "Deny"
        Action    = local.watchdog_actions
        Resource  = "*"
        Condition = local.watchdog_permanent
      },
      ], local.f12_denies, [
      {
        # W2 (D-79): the Step Functions activity signal, read only. ListStateMachines has no
        # resource type and no condition key in the reference, so it needs Resource "*"; the
        # tag and execution reads are limited to pdr-* state machines of the project.
        Sid       = "ActivityList"
        Effect    = "Allow"
        Action    = ["states:ListStateMachines"]
        Resource  = "*"
        Condition = local.in_region
      },
      {
        Sid       = "ActivityRead"
        Effect    = "Allow"
        Action    = ["states:ListTagsForResource", "states:ListExecutions"]
        Resource  = ["arn:${local.p}:states:${local.reg}:${local.acct}:stateMachine:pdr-*"]
        Condition = { StringEquals = merge(local.tagged.StringEquals, local.in_region.StringEquals) }
      },
      # D-62: no destruction by name. The watchdog stops or deletes only the hourly charges of ADR 0008,
      # under the tag and region conditions above; S3, ECR, Logs, Step Functions and Scheduler are
      # left to terraform destroy (the former statement also matched the state bucket, pdr-tfstate-*).
      {
        Sid      = "OwnLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = ["arn:${local.p}:logs:${local.reg}:${local.acct}:log-group:/aws/lambda/pdr-watchdog:log-stream:*"]
      },
      {
        Sid      = "Alerts"
        Effect   = "Allow"
        Action   = ["sns:Publish"]
        Resource = ["arn:${local.p}:sns:${local.reg}:${local.acct}:pdr-*"]
      },
      {
        Sid       = "Metrics"
        Effect    = "Allow"
        Action    = ["cloudwatch:PutMetricData"]
        Resource  = "*" # PutMetricData supports no resource; limited to the project namespace
        Condition = { StringEquals = { "cloudwatch:namespace" = "PDR/Watchdog" } }
      },
      # W1, D1: nothing inside a default VPC. None of the six actions has the ec2:Vpc key in the
      # Service Authorization Reference (F-12; DeleteNatGateway included, the simulator ignores the
      # key for it). This statement is kept as a static layer whose effect AWS has not shown; the
      # protection that holds is F-12's tag denies above and the code (protected_reason, select).
      ], slice([{
        Sid       = "DenyDefaultVpcContents"
        Effect    = "Deny"
        Action    = ["ec2:DeleteNatGateway"]
        Resource  = "*"
        Condition = local.watchdog_in_default_vpc
    }], 0, length(local.default_vpc_arns) == 0 ? 0 : 1))
  }
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://${local.oidc_host}"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_policy" "boundary" {
  # checkov:skip=CKV_AWS_288: permissions boundary, a ceiling that grants nothing; each role's own policy scopes the resources
  # checkov:skip=CKV_AWS_289: permissions boundary, a ceiling that grants nothing; iam:PassRole is scoped in the role policies
  # checkov:skip=CKV_AWS_290: permissions boundary, a ceiling that grants nothing; writes are scoped in the role policies
  # checkov:skip=CKV_AWS_355: permissions boundary, a ceiling that grants nothing; Resource "*" is the usual boundary form
  name   = "pdr-boundary"
  path   = "/pdr/"
  policy = jsonencode(local.boundary_policy)
}

resource "aws_iam_role" "watchdog" {
  name                 = "pdr-watchdog"
  path                 = "/pdr/"
  permissions_boundary = null # the watchdog deletes; its own policy is the narrower control
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = local.acct } }
    }]
  })
}

resource "aws_iam_role_policy" "watchdog" {
  # checkov:skip=CKV_AWS_355: destructive EC2/RDS/ECS actions on "*" are constrained by the pdr:project tag and region conditions (asserted in tests)
  # checkov:skip=CKV_AWS_290: same: writes constrained by the pdr:project tag and region conditions, which Checkov does not evaluate
  name   = "pdr-watchdog-policy"
  role   = aws_iam_role.watchdog.id
  policy = jsonencode(local.watchdog_policy)
}
