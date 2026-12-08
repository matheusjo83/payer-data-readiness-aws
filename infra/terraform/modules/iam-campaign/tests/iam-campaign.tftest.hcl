# Offline only (ADR 0009). Placeholder account and ARNs; nothing here names a real resource.
mock_provider "aws" {}

variables {
  name_prefix = "pdr-smoke-c1"
  account_id  = "111111111111"
  bucket_arns = {
    input     = "arn:aws:s3:::pdr-smoke-c1-in-x"
    lakehouse = "arn:aws:s3:::pdr-smoke-c1-lake-x"
    evidence  = "arn:aws:s3:::pdr-smoke-c1-ev-x"
  }
  repository_arns = {
    pipeline = "arn:aws:ecr:us-east-1:111111111111:repository/pdr-smoke-c1/pipeline"
  }
  db_secret_arns           = ["arn:aws:secretsmanager:us-east-1:111111111111:secret:rds-x"]
  permissions_boundary_arn = "arn:aws:iam::111111111111:policy/pdr/pdr-boundary"
}

run "least_privilege" {
  command = plan

  # No wildcard actions at all: neither "*" nor "<service>:*".
  assert {
    condition = alltrue(flatten([for p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement :
    [for a in flatten([s.Action]) : a != "*" && !endswith(a, ":*")]]]))
    error_message = "a policy uses a wildcard action"
  }
  # Resource "*" only for actions AWS authorizes on "*" alone.
  assert {
    condition = alltrue(flatten([for p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement :
    s.Resource != "*" || length(setsubtract(toset(flatten([s.Action])), toset(output.star_only_actions))) == 0]]))
    error_message = "Resource \"*\" used with an action that supports narrower resources"
  }
  # Only Allow statements; no NotAction or NotResource.
  assert {
    condition = alltrue(flatten([for p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement :
    s.Effect == "Allow" && !can(s.NotAction) && !can(s.NotResource)]]))
    error_message = "unexpected statement form"
  }
}

run "trust_and_boundary" {
  command = plan

  assert {
    condition = alltrue([for r in aws_iam_role.this :
    jsondecode(r.assume_role_policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "111111111111"])
    error_message = "every trust policy needs an aws:SourceAccount condition"
  }
  assert {
    condition     = alltrue([for r in aws_iam_role.this : r.permissions_boundary == "arn:aws:iam::111111111111:policy/pdr/pdr-boundary"])
    error_message = "every role must carry the permissions boundary"
  }
  assert {
    condition     = alltrue([for r in aws_iam_role.this : r.path == "/pdr/"])
    error_message = "every role must live under the /pdr/ path"
  }
}

run "scoped_access" {
  command = plan

  assert {
    condition = alltrue([for r in flatten([one([for s in jsondecode(aws_iam_role_policy.this["states"].policy).Statement : s if s.Sid == "OneRunAtATime"]).Resource]) :
    endswith(r, ":stateMachine:${var.name_prefix}-*")])
    error_message = "the single-run guard may list executions of the campaign's own state machines only"
  }

  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.this["states"].policy).Statement : s if s.Sid == "PassTaskRoles"]).Condition.StringEquals["iam:PassedToService"] == "ecs-tasks.amazonaws.com"
    error_message = "PassRole must be limited to ECS tasks"
  }
  assert {
    condition     = !can(aws_iam_role_policy.this["task-load"]) || alltrue([for s in jsondecode(aws_iam_role_policy.this["task-load"].policy).Statement : !contains(flatten([s.Action]), "s3:GetObject")])
    error_message = "the load task must not read data"
  }
  assert {
    condition = alltrue([for f in ["api", "load", "utility"] : alltrue([for s in jsondecode(aws_iam_role_policy.this["task-${f}"].policy).Statement :
    !contains(flatten([s.Action]), "s3:DeleteObject")])])
    error_message = "only the pipeline may delete objects"
  }
  assert {
    condition     = alltrue([for s in jsondecode(aws_iam_role_policy.this["task-api"].policy).Statement : !contains(flatten([s.Action]), "s3:PutObject")])
    error_message = "the API is read-only on S3"
  }
}

run "no_secret_statement_without_secrets" {
  command = plan
  variables { db_secret_arns = [] }

  assert {
    condition = alltrue(flatten([for p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement :
    !contains(flatten([s.Action]), "secretsmanager:GetSecretValue")]]))
    error_message = "no secret access when there is no secret"
  }
}
