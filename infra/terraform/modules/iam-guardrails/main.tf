# Persistent IAM of the guardrails root (item 0.2-04, ADR 0007, ADR 0008):
# - GitHub OIDC provider and the deploy role, trusted only from one repository and one protected
#   environment (no branch or wildcard subjects, no access keys);
# - the permissions boundary every campaign role must carry;
# - the watchdog role, whose destructive actions are limited to resources tagged for this project
#   or named with its prefix.
# The deploy policy is a first version: IAM evaluation cannot be tested offline, so it is verified
# in the smoke test (v0.8.0) and then narrowed from CloudTrail with IAM Access Analyzer.

locals {
  p          = "aws"
  acct       = var.account_id
  reg        = var.region
  oidc_host  = "token.actions.githubusercontent.com"
  oidc_arn   = "arn:${local.p}:iam::${local.acct}:oidc-provider/${local.oidc_host}"
  boundary   = "arn:${local.p}:iam::${local.acct}:policy/pdr/pdr-boundary"
  pdr_roles  = "arn:${local.p}:iam::${local.acct}:role/pdr/*"
  in_region  = { StringEquals = { "aws:RequestedRegion" = local.reg } }
  tagged     = { StringEquals = { "aws:ResourceTag/pdr:project" = "payer-data-readiness" } }
  github_sub = "repo:${var.github_repository}:environment:${var.github_environment}"

  read_only_actions = [
    "ec2:Describe*", "rds:Describe*", "rds:ListTagsForResource", "ecs:Describe*", "ecs:List*",
    "logs:Describe*", "logs:ListTagsForResource", "states:Describe*", "states:List*", "scheduler:Get*", "scheduler:List*",
    "lambda:Get*", "lambda:List*", "ecr:Describe*", "ecr:List*", "ecr:GetLifecyclePolicy", "ecr:GetRepositoryPolicy",
    "secretsmanager:DescribeSecret", "secretsmanager:ListSecrets", "elasticloadbalancing:Describe*",
    "cloudwatch:Describe*", "cloudwatch:List*", "sns:Get*", "sns:List*", "tag:GetResources", "sts:GetCallerIdentity",
    "s3:ListAllMyBuckets", "budgets:ViewBudget",
  ]

  deploy_policy = {
    Version = "2012-10-17"
    Statement = [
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
        Sid      = "Buckets"
        Effect   = "Allow"
        Action   = ["s3:CreateBucket", "s3:DeleteBucket", "s3:PutBucket*", "s3:GetBucket*", "s3:DeleteBucketPolicy", "s3:PutLifecycleConfiguration", "s3:GetLifecycleConfiguration", "s3:PutEncryptionConfiguration", "s3:GetEncryptionConfiguration", "s3:GetAccelerateConfiguration", "s3:GetReplicationConfiguration", "s3:ListBucket", "s3:ListBucketVersions", "s3:DeleteObject", "s3:DeleteObjectVersion", "s3:GetObject", "s3:PutObject"]
        Resource = ["arn:${local.p}:s3:::pdr-*", "arn:${local.p}:s3:::pdr-*/*"]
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
        Resource  = [local.pdr_roles]
        Condition = { StringEquals = { "iam:PermissionsBoundary" = local.boundary } }
      },
      {
        Sid      = "ManagePdrRoles"
        Effect   = "Allow"
        Action   = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole", "iam:DeleteRole", "iam:DeleteRolePolicy", "iam:DetachRolePolicy", "iam:TagRole", "iam:UntagRole", "iam:UpdateAssumeRolePolicy"]
        Resource = [local.pdr_roles]
      },
      {
        Sid       = "PassPdrRoles"
        Effect    = "Allow"
        Action    = ["iam:PassRole"]
        Resource  = [local.pdr_roles]
        Condition = { StringEquals = { "iam:PassedToService" = ["ecs-tasks.amazonaws.com", "states.amazonaws.com", "lambda.amazonaws.com", "scheduler.amazonaws.com"] } }
      },
      {
        Sid       = "DenyOtherRegions"
        Effect    = "Deny"
        NotAction = ["iam:*", "sts:*", "budgets:*", "s3:ListAllMyBuckets", "tag:GetResources"]
        Resource  = "*"
        Condition = { StringNotEquals = { "aws:RequestedRegion" = local.reg } }
      },
      {
        Sid      = "DenyIdentityEscalation"
        Effect   = "Deny"
        Action   = ["iam:CreateUser", "iam:CreateAccessKey", "iam:CreateLoginProfile", "iam:AttachUserPolicy", "iam:PutUserPolicy", "iam:DeleteRolePermissionsBoundary", "iam:CreatePolicyVersion", "iam:SetDefaultPolicyVersion", "iam:UpdateRole", "organizations:*", "account:*"]
        Resource = "*"
      },
    ]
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

resource "aws_iam_role" "deploy" {
  name                 = "pdr-github-deploy"
  path                 = "/pdr/"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = local.oidc_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${local.oidc_host}:aud" = "sts.amazonaws.com"
          "${local.oidc_host}:sub" = local.github_sub
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "deploy" {
  # checkov:skip=CKV_AWS_355: EC2 network actions (IDs unknown before creation, confined to us-east-1), read-only actions and ecs:RegisterTaskDefinition; to be narrowed from CloudTrail after the smoke test (v0.8.0)
  name   = "pdr-github-deploy-policy"
  role   = aws_iam_role.deploy.id
  policy = jsonencode(local.deploy_policy)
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
