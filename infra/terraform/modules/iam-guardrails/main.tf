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

  # Campaign resources are named pdr-<environment>-<experiment>-... (modules/context); the
  # environments are the validated set of modules/context. Guardrail resources never use these
  # prefixes (pdr-github-*, pdr-watchdog*, pdr-guardrails-*, pdr-tfstate-*, pdr-boundary).
  campaign_prefixes  = [for e in ["local", "smoke", "standard", "benchmark", "ha"] : "pdr-${e}-"]
  campaign_role_arns = [for c in local.campaign_prefixes : "arn:${local.p}:iam::${local.acct}:role/pdr/${c}*"]
  campaign_buckets   = flatten([for c in local.campaign_prefixes : ["arn:${local.p}:s3:::${c}*", "arn:${local.p}:s3:::${c}*/*"]])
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
  guardrail_denies = [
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
      # The deployment registry is never deleted; only the deploy role writes it (statement below).
      Sid      = "DenyRegistryDeletion"
      Effect   = "Deny"
      Action   = ["s3:DeleteObject"]
      Resource = [local.registry]
    },
    {
      Sid       = "DenyOtherRegions"
      Effect    = "Deny"
      NotAction = ["iam:*", "sts:*", "budgets:*", "ce:*", "s3:ListAllMyBuckets", "tag:GetResources"]
      Resource  = "*"
      Condition = { StringNotEquals = { "aws:RequestedRegion" = local.reg } }
    },
  ]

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
      Sid    = "Network"
      Effect = "Allow"
      Action = [
        "ec2:CreateVpc", "ec2:DeleteVpc", "ec2:ModifyVpcAttribute", "ec2:CreateSubnet", "ec2:DeleteSubnet",
        "ec2:ModifySubnetAttribute", "ec2:CreateInternetGateway", "ec2:DeleteInternetGateway",
        "ec2:AttachInternetGateway", "ec2:DetachInternetGateway", "ec2:CreateRouteTable", "ec2:DeleteRouteTable",
        "ec2:CreateRoute", "ec2:DeleteRoute", "ec2:AssociateRouteTable", "ec2:DisassociateRouteTable",
        "ec2:CreateSecurityGroup", "ec2:DeleteSecurityGroup", "ec2:AuthorizeSecurityGroupIngress",
        "ec2:AuthorizeSecurityGroupEgress", "ec2:RevokeSecurityGroupIngress", "ec2:RevokeSecurityGroupEgress",
        "ec2:ModifySecurityGroupRules", "ec2:UpdateSecurityGroupRuleDescriptionsEgress",
        "ec2:UpdateSecurityGroupRuleDescriptionsIngress", "ec2:CreateVpcEndpoint", "ec2:DeleteVpcEndpoints",
        "ec2:ModifyVpcEndpoint", "ec2:AllocateAddress", "ec2:ReleaseAddress", "ec2:CreateNatGateway",
        "ec2:DeleteNatGateway", "ec2:CreateTags", "ec2:DeleteTags",
      ]
      Resource  = "*"
      Condition = local.in_region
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
    {
      Sid      = "Registries"
      Effect   = "Allow"
      Action   = ["ecr:CreateRepository", "ecr:DeleteRepository", "ecr:PutLifecyclePolicy", "ecr:DeleteLifecyclePolicy", "ecr:PutImageScanningConfiguration", "ecr:PutImageTagMutability", "ecr:TagResource", "ecr:UntagResource", "ecr:BatchDeleteImage"]
      Resource = ["arn:${local.p}:ecr:${local.reg}:${local.acct}:repository/pdr-*"]
    },
    {
      Sid    = "Databases"
      Effect = "Allow"
      Action = ["rds:CreateDBInstance", "rds:DeleteDBInstance", "rds:ModifyDBInstance", "rds:RebootDBInstance",
        "rds:CreateDBSubnetGroup", "rds:DeleteDBSubnetGroup", "rds:ModifyDBSubnetGroup", "rds:CreateDBParameterGroup",
      "rds:DeleteDBParameterGroup", "rds:ModifyDBParameterGroup", "rds:AddTagsToResource", "rds:RemoveTagsFromResource"]
      Resource = ["arn:${local.p}:rds:${local.reg}:${local.acct}:db:pdr-*", "arn:${local.p}:rds:${local.reg}:${local.acct}:subgrp:pdr-*", "arn:${local.p}:rds:${local.reg}:${local.acct}:pg:pdr-*"]
    },
    {
      Sid      = "DatabaseManagedSecret"
      Effect   = "Allow"
      Action   = ["secretsmanager:CreateSecret", "secretsmanager:DeleteSecret", "secretsmanager:TagResource", "secretsmanager:RotateSecret"]
      Resource = ["arn:${local.p}:secretsmanager:${local.reg}:${local.acct}:secret:rds!*"]
    },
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
      "ecs:TagResource", "ecs:UntagResource", "ecs:DeregisterTaskDefinition", "ecs:DeleteTaskDefinitions"]
      Resource = ["arn:${local.p}:ecs:${local.reg}:${local.acct}:cluster/pdr-*", "arn:${local.p}:ecs:${local.reg}:${local.acct}:task-definition/pdr-*"]
    },
    { Sid = "RegisterTaskDefinitions", Effect = "Allow", Action = ["ecs:RegisterTaskDefinition"], Resource = "*", Condition = local.in_region },
    {
      # The watchdog's function, schedule and log group match these patterns too; DenyWatchdogChanges excludes them.
      Sid    = "LogsStatesSchedulesFunctions"
      Effect = "Allow"
      Action = ["logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy", "logs:TagResource", "logs:UntagResource",
        "states:CreateStateMachine", "states:DeleteStateMachine", "states:UpdateStateMachine", "states:TagResource", "states:UntagResource",
        "scheduler:CreateSchedule", "scheduler:DeleteSchedule", "scheduler:UpdateSchedule",
      "lambda:CreateFunction", "lambda:DeleteFunction", "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration", "lambda:TagResource", "lambda:UntagResource"]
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
      Action   = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole", "iam:DeleteRole", "iam:DeleteRolePolicy", "iam:DetachRolePolicy", "iam:TagRole", "iam:UntagRole", "iam:UpdateAssumeRolePolicy"]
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

  deploy_policy = { Version = "2012-10-17", Statement = concat(local.deploy_allow, local.guardrail_denies) }

  # Cleanup (terraform destroy, the tag-scoped sweep, deregistration): the deploy role's statements
  # reduced to reading and removing, plus stopping what Step Functions started. It can create,
  # change, tag, pass or run nothing, so its environment needs no reviewer: an emergency cleanup is
  # never blocked by an approval, and these credentials cannot build or run anything (D-73).
  cleanup_verbs = ":(Delete|Detach|Disassociate|Revoke|Release|Deregister|Remove|Describe|List|Get|View)"
  cleanup_allow = concat(
    [for s in local.deploy_allow : merge(s, { Action = [for a in s.Action : a if can(regex(local.cleanup_verbs, a))] })
      if length([for a in s.Action : a if can(regex(local.cleanup_verbs, a))]) > 0 && !contains(["CampaignState", "Registry"], s.Sid)
    ],
    [
      {
        # Terraform destroy writes the campaign state; deregistration rewrites the registry object.
        Sid      = "CampaignStateAndRegistry"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = [local.campaign_state, local.registry]
      },
      {
        Sid    = "StopRunningWork"
        Effect = "Allow"
        Action = ["ecs:StopTask", "states:StopExecution"]
        Resource = [
          "arn:${local.p}:ecs:${local.reg}:${local.acct}:task/pdr-*/*",
          "arn:${local.p}:states:${local.reg}:${local.acct}:execution:pdr-*:*",
        ]
      },
    ],
  )
  cleanup_policy = { Version = "2012-10-17", Statement = concat(local.cleanup_allow, local.guardrail_denies) }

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
    ], local.guardrail_denies, [local.deny_state_writes])
  }

  # Residual audit (ADR 0008) and cost reconciliation (02-cost-estimate.md section 6): read only.
  # ce:GetCostAndUsage is charged per request; tools/lifecycle/billing.py caps and caches it.
  audit_policy = {
    Version = "2012-10-17"
    Statement = concat([
      { Sid = "ReadOnly", Effect = "Allow", Action = concat(local.read_only_actions, ["iam:GetRole", "iam:ListRoles", "iam:ListRoleTags"]), Resource = "*" },
      { Sid = "CostAndUsage", Effect = "Allow", Action = ["ce:GetCostAndUsage"], Resource = "*" },
      { Sid = "RegistryRead", Effect = "Allow", Action = ["s3:GetObject"], Resource = [local.registry] },
    ], local.guardrail_denies, [local.deny_state_writes])
  }

  # Image publication: push by digest into the campaign's immutable repositories; never changes a
  # repository's settings, deletes images or repositories, or reads anything else.
  publish_policy = {
    Version = "2012-10-17"
    Statement = concat([
      { Sid = "RegistryLogin", Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      {
        Sid      = "PushImages"
        Effect   = "Allow"
        Action   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload", "ecr:DescribeImages", "ecr:DescribeRepositories", "ecr:GetDownloadUrlForLayer", "ecr:InitiateLayerUpload", "ecr:PutImage", "ecr:UploadLayerPart"]
        Resource = ["arn:${local.p}:ecr:${local.reg}:${local.acct}:repository/pdr-*"]
      },
      {
        Sid      = "DenyRegistrySettings"
        Effect   = "Deny"
        Action   = ["ecr:BatchDeleteImage", "ecr:Create*", "ecr:Delete*", "ecr:PutImageScanningConfiguration", "ecr:PutImageTagMutability", "ecr:PutLifecyclePolicy", "ecr:PutRegistry*", "ecr:PutReplicationConfiguration", "ecr:SetRepositoryPolicy"]
        Resource = "*"
      },
    ], local.guardrail_denies, [local.deny_state_writes])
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
        # Work is started only on campaign definitions, functions and state machines (never the watchdog).
        Sid    = "DenyWorkOutsideCampaign"
        Effect = "Deny"
        Action = ["ecs:RunTask", "lambda:InvokeFunction", "states:StartExecution"]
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

  watchdog_policy = {
    Version = "2012-10-17"
    Statement = [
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
        Sid    = "DestroyTaggedOnly"
        Effect = "Allow"
        Action = ["ec2:DeleteNatGateway", "ec2:ReleaseAddress", "ec2:DeleteVpcEndpoints", "ec2:DeleteSubnet", "ec2:DeleteRouteTable",
          "ec2:DisassociateRouteTable", "ec2:DetachInternetGateway", "ec2:DeleteInternetGateway", "ec2:DeleteSecurityGroup",
          "ec2:RevokeSecurityGroupIngress", "ec2:RevokeSecurityGroupEgress", "ec2:DeleteVpc",
          "rds:DeleteDBInstance", "rds:DeleteDBSubnetGroup", "rds:DeleteDBParameterGroup", "ecs:StopTask", "ecs:DeleteCluster",
        "elasticloadbalancing:DeleteLoadBalancer"]
        Resource = "*"
        # Merge the inner maps: a shallow merge of the two conditions would let the region
        # condition replace the tag condition (both use the StringEquals key).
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
    ]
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
