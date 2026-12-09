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
  db_secret_arns = ["arn:aws:secretsmanager:us-east-1:111111111111:secret:rds-x"]
  smart_secret_arns = {
    for k in keys(jsondecode(file("../../../smart-keys.json")).secrets) :
    k => "arn:aws:secretsmanager:us-east-1:111111111111:secret:pdr-smoke-c1/smart/${k}-AbCdEf"
  }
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
  variables {
    db_secret_arns    = []
    smart_secret_arns = {}
  }

  assert {
    condition = alltrue(flatten([for p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement :
    !contains(flatten([s.Action]), "secretsmanager:GetSecretValue")]]))
    error_message = "no secret access when there is no secret"
  }
}

# A-58 (D-68): the SMART client keys. Matrix task -> role -> secret in docs/15, section 10.
run "smart_keys_exact_and_isolated" {
  command = plan

  # Each key family's execution role may read exactly its family's secrets, and only GetSecretValue.
  assert {
    condition = alltrue([for f, d in jsondecode(file("../../../smart-keys.json")).families : d.access != "read" || (
      toset(one([for s in jsondecode(aws_iam_role_policy.this["exec-${f}"].policy).Statement : s if s.Sid == "InjectSmartKeys"]).Resource)
      == toset([for k in d.secrets : var.smart_secret_arns[k]])
      && one([for s in jsondecode(aws_iam_role_policy.this["exec-${f}"].policy).Statement : s if s.Sid == "InjectSmartKeys"]).Action == ["secretsmanager:GetSecretValue"]
    )])
    error_message = "a key family's execution role must read exactly its family's secrets"
  }
  # No other role names a key, except the writer's task role, which may store but never read.
  assert {
    condition = alltrue(flatten([for k, p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement :
      length(setintersection(toset(flatten([s.Resource])), toset(values(var.smart_secret_arns)))) == 0
    if !startswith(k, "exec-smart-") && k != "exec-api" && k != "task-smart-clients"]]))
    error_message = "a role other than a key family's execution role or the writer's task role names a key"
  }
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_role_policy.this["task-smart-clients"].policy).Statement :
    length(setintersection(toset(flatten([s.Resource])), toset(values(var.smart_secret_arns)))) == 0 || !contains(flatten([s.Action]), "secretsmanager:GetSecretValue")])
    error_message = "the writer's task role must never read a key"
  }
  # The general pipeline role reads no key (and no task role does).
  assert {
    condition = alltrue(flatten([for k, p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement :
      !contains(flatten([s.Action]), "secretsmanager:GetSecretValue") || length(setintersection(toset(flatten([s.Resource])), toset(values(var.smart_secret_arns)))) == 0
    if startswith(k, "task-")]]))
    error_message = "a task role may read a key"
  }
  # Families do not share an execution role that reads keys: one per key family.
  assert {
    condition     = length(distinct([for f, d in jsondecode(file("../../../smart-keys.json")).families : output.execution_role_arns[f] if d.access == "read"])) == length([for f, d in jsondecode(file("../../../smart-keys.json")).families : f if d.access == "read"])
    error_message = "two key families share an execution role"
  }
  assert {
    condition     = output.execution_role_arns["pipeline"] == output.role_arns["execution"] && output.execution_role_arns["smart-security"] != output.role_arns["execution"]
    error_message = "the general families keep the shared execution role; the key families have their own"
  }
}

run "no_role_can_define_tasks_or_pass_roles_freely" {
  command = plan

  # No campaign role may register or change a task definition, a service or a state machine, or
  # change IAM: none can attach a key-reading execution role to a definition of its own.
  assert {
    condition = alltrue(flatten([for p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement : [for a in flatten([s.Action]) :
      !contains(["ecs:RegisterTaskDefinition", "ecs:DeregisterTaskDefinition", "ecs:CreateService", "ecs:UpdateService",
        "ecs:DeleteService", "states:CreateStateMachine", "states:UpdateStateMachine", "secretsmanager:PutResourcePolicy",
    "secretsmanager:CreateSecret", "secretsmanager:DeleteSecret"], a) && (!startswith(a, "iam:") || a == "iam:PassRole")]]]))
    error_message = "a campaign role may define tasks, services, state machines, secrets or IAM"
  }
  # Only the states role passes roles, by exact ARN.
  assert {
    condition = alltrue(flatten([for k, p in aws_iam_role_policy.this : [for s in jsondecode(p.policy).Statement :
    !contains(flatten([s.Action]), "iam:PassRole") || (k == "states" && alltrue([for r in flatten([s.Resource]) : !strcontains(r, "*")]))]]))
    error_message = "only the states role may pass roles, and only by exact ARN"
  }
  assert {
    condition = alltrue([for r in one([for s in jsondecode(aws_iam_role_policy.this["states"].policy).Statement : s if s.Sid == "RunCampaignTasks"]).Resource :
    endswith(r, ":*") && !strcontains(trimsuffix(r, ":*"), "*")])
    error_message = "the states role runs named task definition families only"
  }
}

run "orchestrated_families_bound_run_and_pass" {
  command = plan
  variables { orchestrated_families = ["pipeline", "smart-publish"] }

  assert {
    condition = toset(one([for s in jsondecode(aws_iam_role_policy.this["states"].policy).Statement : s if s.Sid == "RunCampaignTasks"]).Resource) == toset([
      "arn:aws:ecs:us-east-1:111111111111:task-definition/pdr-smoke-c1-pipeline:*",
    "arn:aws:ecs:us-east-1:111111111111:task-definition/pdr-smoke-c1-smart-publish:*"])
    error_message = "the states role may run only the listed families"
  }
  assert {
    condition = toset(one([for s in jsondecode(aws_iam_role_policy.this["states"].policy).Statement : s if s.Sid == "PassTaskRoles"]).Resource) == toset([
    output.role_arns["execution"], output.role_arns["task-pipeline"], output.role_arns["task-smart-publish"], output.role_arns["exec-smart-publish"]])
    error_message = "the states role may pass only the listed families' roles"
  }
}

run "no_key_access_without_secrets" {
  command = plan
  variables { smart_secret_arns = {} }

  assert {
    condition     = alltrue([for k, p in aws_iam_role_policy.this : !strcontains(p.policy, "/smart/")])
    error_message = "no key access when there is no key secret"
  }
}
