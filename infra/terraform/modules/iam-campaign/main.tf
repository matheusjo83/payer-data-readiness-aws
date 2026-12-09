# Campaign IAM roles (item 0.2-04). Least privilege: every statement names its resources by ARN
# pattern; Resource "*" appears only for actions AWS authorizes on "*" alone (the allowlist
# below, asserted by the tests). Trust policies carry confused-deputy conditions. Policies are
# built with jsonencode so their content is known at plan time and testable with mocks.
#
# What the S3 access of each task family is, and why:
#   pipeline  reads input and lakehouse, writes lakehouse (DuckLake data files) and evidence
#   api       reads the lakehouse (gold tables)
#   utility   reads input and evidence, writes evidence (drills, exports)
#   load      writes evidence (load-test reports)
#   smart-*   (A-58) the steps that act as SMART clients (infra/smart-keys.json): read input and
#             lakehouse, write evidence
#
# The SMART client keys (A-58, D-68; matrix in docs/15, section 10): no task role reads a key.
# Each family that needs keys has its own execution role, which may read exactly its family's
# secrets: ECS injects them into the family's init container (modules/ecs). The writer's task role
# (smart-clients, fhir-clients) may store and stage the keys and never read them. The shared
# execution role and the general roles (pipeline, utility, load, states, lambda, scheduler) name no
# key. No campaign role may register or change a task definition, a service or a state machine, so
# no campaign role can attach a key-reading execution role to a definition of its own; only the
# states role may pass roles, by exact ARN, for the families it runs.

locals {
  partition   = "aws"
  role_path   = "/pdr/"
  role_arn    = "arn:${local.partition}:iam::${var.account_id}:role/pdr"
  cluster_arn = "arn:${local.partition}:ecs:${var.region}:${var.account_id}:cluster/${var.name_prefix}"
  log_groups  = "arn:${local.partition}:logs:${var.region}:${var.account_id}:log-group:/pdr/${var.name_prefix}/*"
  lambda_logs = "arn:${local.partition}:logs:${var.region}:${var.account_id}:log-group:/aws/lambda/${var.name_prefix}-*"
  functions   = "arn:${local.partition}:lambda:${var.region}:${var.account_id}:function:${var.name_prefix}-*"

  # Actions AWS authorizes only on Resource "*".
  star_only_actions = [
    "ecr:GetAuthorizationToken",
    "ec2:CreateNetworkInterface", "ec2:DescribeNetworkInterfaces", "ec2:DeleteNetworkInterface",
    "ec2:AssignPrivateIpAddresses", "ec2:UnassignPrivateIpAddresses",
    "logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery", "logs:DeleteLogDelivery",
    "logs:ListLogDeliveries", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies", "logs:DescribeLogGroups",
  ]

  smart               = jsondecode(file("${path.module}/../../../smart-keys.json"))
  smart_step_families = sort([for f, d in local.smart.families : f if f != "api"])
  key_exec_families   = sort([for f, d in local.smart.families : f if d.access == "read"])
  smart_writer        = one([for f, d in local.smart.families : f if d.access == "write"])
  smart_enabled       = length(var.smart_secret_arns) > 0

  families     = toset(concat(["pipeline", "api", "utility", "load"], local.smart_step_families))
  orchestrated = var.orchestrated_families == null ? sort(tolist(local.families)) : var.orchestrated_families
  s3_access = merge({
    pipeline = { read = ["input", "lakehouse"], write = ["lakehouse", "evidence"], delete = ["lakehouse"] }
    api      = { read = ["lakehouse"], write = [], delete = [] }
    utility  = { read = ["input", "evidence"], write = ["evidence"], delete = [] }
    load     = { read = [], write = ["evidence"], delete = [] }
  }, { for f in local.smart_step_families : f => { read = ["input", "lakehouse"], write = ["evidence"], delete = [] } })
  secret_families = toset(concat(["pipeline", "api", "utility"], local.smart_step_families))

  role_names = merge(
    { execution = "${var.name_prefix}-task-exec", states = "${var.name_prefix}-states", lambda = "${var.name_prefix}-lambda", scheduler = "${var.name_prefix}-scheduler" },
    { for f in local.families : "task-${f}" => "${var.name_prefix}-task-${f}" },
    { for f in local.key_exec_families : "exec-${f}" => "${var.name_prefix}-exec-${f}" },
  )
  role_arns = { for k, n in local.role_names : k => "${local.role_arn}/${n}" }

  source_account = { StringEquals = { "aws:SourceAccount" = var.account_id } }

  trust = {
    ecs = jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Principal = { Service = "ecs-tasks.amazonaws.com" }
        Action    = "sts:AssumeRole"
        Condition = merge(local.source_account, {
          ArnLike = { "aws:SourceArn" = "arn:${local.partition}:ecs:${var.region}:${var.account_id}:*" }
        })
      }]
    })
    states = jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Principal = { Service = "states.amazonaws.com" }
        Action    = "sts:AssumeRole"
        Condition = local.source_account
      }]
    })
    scheduler = jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Principal = { Service = "scheduler.amazonaws.com" }
        Action    = "sts:AssumeRole"
        Condition = local.source_account
      }]
    })
    lambda = jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Action    = "sts:AssumeRole"
        Condition = local.source_account
      }]
    })
  }

  secrets_statement = length(var.db_secret_arns) == 0 ? [] : [{
    Sid      = "ReadDatabaseSecret"
    Effect   = "Allow"
    Action   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
    Resource = var.db_secret_arns
  }]

  execution_statements = concat([
    { Sid = "RegistryAuth", Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
    {
      Sid      = "PullImages"
      Effect   = "Allow"
      Action   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
      Resource = values(var.repository_arns)
    },
    {
      Sid      = "WriteTaskLogs"
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = ["${local.log_groups}:log-stream:*"]
    },
  ], local.secrets_statement)

  # The exact secrets each key family's init container receives (infra/smart-keys.json).
  smart_family_arns = { for f in local.key_exec_families : f => [for s in local.smart.families[f].secrets : var.smart_secret_arns[s]] if local.smart_enabled }

  policies = merge(
    {
      execution = {
        Version   = "2012-10-17"
        Statement = local.execution_statements
      }

      states = {
        Version = "2012-10-17"
        Statement = [
          {
            Sid       = "RunCampaignTasks"
            Effect    = "Allow"
            Action    = ["ecs:RunTask"]
            Resource  = [for f in local.orchestrated : "arn:${local.partition}:ecs:${var.region}:${var.account_id}:task-definition/${var.name_prefix}-${f}:*"]
            Condition = { ArnEquals = { "ecs:cluster" = local.cluster_arn } }
          },
          {
            Sid      = "ManageCampaignTasks"
            Effect   = "Allow"
            Action   = ["ecs:StopTask", "ecs:DescribeTasks"]
            Resource = ["arn:${local.partition}:ecs:${var.region}:${var.account_id}:task/${var.name_prefix}/*"]
          },
          {
            Sid    = "PassTaskRoles"
            Effect = "Allow"
            Action = ["iam:PassRole"]
            Resource = concat([local.role_arns.execution], [for f in local.orchestrated : local.role_arns["task-${f}"]],
            [for f in local.orchestrated : local.role_arns["exec-${f}"] if contains(local.key_exec_families, f)])
            Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
          },
          {
            Sid      = "SyncIntegrationRule"
            Effect   = "Allow"
            Action   = ["events:PutTargets", "events:PutRule", "events:DescribeRule"]
            Resource = ["arn:${local.partition}:events:${var.region}:${var.account_id}:rule/StepFunctionsGetEventsForECSTaskRule"]
          },
          {
            Sid      = "OneRunAtATime"
            Effect   = "Allow"
            Action   = ["states:ListExecutions"]
            Resource = ["arn:${local.partition}:states:${var.region}:${var.account_id}:stateMachine:${var.name_prefix}-*"]
          },
          {
            Sid      = "InvokeCampaignFunctions"
            Effect   = "Allow"
            Action   = ["lambda:InvokeFunction"]
            Resource = [local.functions]
          },
          {
            Sid    = "ExecutionLogDelivery"
            Effect = "Allow"
            Action = ["logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery", "logs:DeleteLogDelivery",
            "logs:ListLogDeliveries", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies", "logs:DescribeLogGroups"]
            Resource = "*"
          },
        ]
      }

      scheduler = {
        Version = "2012-10-17"
        Statement = [{
          Sid      = "StartCampaignStateMachines"
          Effect   = "Allow"
          Action   = ["states:StartExecution"]
          Resource = ["arn:${local.partition}:states:${var.region}:${var.account_id}:stateMachine:${var.name_prefix}-*"]
        }]
      }

      lambda = {
        Version = "2012-10-17"
        Statement = concat([
          {
            Sid      = "WriteFunctionLogs"
            Effect   = "Allow"
            Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
            Resource = ["${local.lambda_logs}:log-stream:*"]
          },
          {
            Sid    = "VpcNetworkInterfaces"
            Effect = "Allow"
            Action = ["ec2:CreateNetworkInterface", "ec2:DescribeNetworkInterfaces", "ec2:DeleteNetworkInterface",
            "ec2:AssignPrivateIpAddresses", "ec2:UnassignPrivateIpAddresses"]
            Resource = "*"
          },
          {
            Sid      = "WriteEvidence"
            Effect   = "Allow"
            Action   = ["s3:PutObject", "s3:AbortMultipartUpload"]
            Resource = ["${var.bucket_arns.evidence}/*"]
          },
        ], local.secrets_statement)
      }
    },
    {
      for f in local.families : "task-${f}" => {
        Version = "2012-10-17"
        Statement = concat(
          length(local.s3_access[f].read) == 0 ? [] : [
            { Sid = "ListBuckets", Effect = "Allow", Action = ["s3:ListBucket"], Resource = [for b in distinct(concat(local.s3_access[f].read, local.s3_access[f].write)) : var.bucket_arns[b]] },
            { Sid = "ReadObjects", Effect = "Allow", Action = ["s3:GetObject"], Resource = [for b in local.s3_access[f].read : "${var.bucket_arns[b]}/*"] },
          ],
          length(local.s3_access[f].write) == 0 ? [] : [
            { Sid = "WriteObjects", Effect = "Allow", Action = ["s3:PutObject", "s3:AbortMultipartUpload"], Resource = [for b in local.s3_access[f].write : "${var.bucket_arns[b]}/*"] },
          ],
          length(local.s3_access[f].delete) == 0 ? [] : [
            { Sid = "DeleteObjects", Effect = "Allow", Action = ["s3:DeleteObject"], Resource = [for b in local.s3_access[f].delete : "${var.bucket_arns[b]}/*"] },
          ],
          contains(local.secret_families, f) ? local.secrets_statement : [],
          f == local.smart_writer && local.smart_enabled ? [{
            Sid      = "StoreSmartKeys"
            Effect   = "Allow"
            Action   = ["secretsmanager:PutSecretValue", "secretsmanager:UpdateSecretVersionStage", "secretsmanager:DescribeSecret"]
            Resource = sort(values(var.smart_secret_arns))
          }] : [],
        )
      }
    },
    {
      for f in local.key_exec_families : "exec-${f}" => {
        Version = "2012-10-17"
        Statement = concat(local.execution_statements, local.smart_enabled ? [{
          Sid      = "InjectSmartKeys"
          Effect   = "Allow"
          Action   = ["secretsmanager:GetSecretValue"]
          Resource = lookup(local.smart_family_arns, f, [])
        }] : [])
      }
    },
  )

  role_trust = merge(
    { execution = "ecs", states = "states", lambda = "lambda", scheduler = "scheduler" },
    { for f in local.families : "task-${f}" => "ecs" },
    { for f in local.key_exec_families : "exec-${f}" => "ecs" },
  )
}

resource "aws_iam_role" "this" {
  for_each             = local.role_names
  name                 = each.value
  path                 = local.role_path
  assume_role_policy   = local.trust[local.role_trust[each.key]]
  permissions_boundary = var.permissions_boundary_arn
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "this" {
  for_each = { for k, p in local.policies : k => p if length(p.Statement) > 0 }
  name     = "${local.role_names[each.key]}-policy"
  role     = aws_iam_role.this[each.key].id
  policy   = jsonencode(each.value)
}
