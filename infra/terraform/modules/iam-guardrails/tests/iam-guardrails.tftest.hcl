# Offline only (ADR 0009). Placeholder account; nothing here names a real resource.
mock_provider "aws" {}

variables {
  account_id = "111111111111"
}

run "oidc_trust_is_pinned" {
  command = plan

  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:matheusjo83/payer-data-readiness-aws:environment:aws-campaign"
    error_message = "the deploy role must trust one repository and one environment exactly"
  }
  assert {
    condition     = !can(jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringLike)
    error_message = "no wildcard (StringLike) subjects"
  }
  assert {
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com"
    error_message = "audience must be sts.amazonaws.com"
  }
}

run "no_admin_wildcards" {
  command = plan

  # Wildcards only as read prefixes (Describe*, List*, Get*) or in Deny statements.
  assert {
    condition = alltrue(flatten([for doc in [aws_iam_role_policy.deploy.policy, aws_iam_role_policy.watchdog.policy, aws_iam_policy.boundary.policy] :
      [for s in jsondecode(doc).Statement : s.Effect == "Deny" || alltrue([for a in flatten([lookup(s, "Action", [])]) :
    a != "*" && !endswith(a, ":*") && (!strcontains(a, "*") || can(regex(":(Describe|List|Get)[A-Za-z]*\\*$", a)) || a == "s3:PutBucket*" || a == "s3:GetBucket*")])]]))
    error_message = "an Allow statement uses an administrative wildcard"
  }
  assert {
    condition     = length(aws_iam_role_policy.deploy.policy) < 10240
    error_message = "inline role policies are limited to 10,240 characters"
  }
}

run "roles_created_only_with_boundary" {
  command = plan

  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : s if s.Sid == "CreateBoundedRoles"]).Condition.StringEquals["iam:PermissionsBoundary"] == "arn:aws:iam::111111111111:policy/pdr/pdr-boundary"
    error_message = "the deploy role may create roles only with the boundary"
  }
  assert {
    condition = alltrue([for a in ["iam:CreateUser", "iam:CreateAccessKey", "iam:DeleteRolePermissionsBoundary"] :
    contains(one([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : s if s.Sid == "DenyIdentityEscalation"]).Action, a)])
    error_message = "identity escalation must be denied explicitly"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : s if s.Sid == "DenyOtherRegions"]).Condition.StringNotEquals["aws:RequestedRegion"] == "us-east-1"
    error_message = "the deploy role must be confined to us-east-1"
  }
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s.Effect == "Deny" ||
    alltrue([for a in s.Action : !startswith(a, "iam:Create") && !startswith(a, "iam:Put") && !startswith(a, "iam:Attach")])])
    error_message = "the boundary must never allow identity administration"
  }
}

run "watchdog_destroys_only_project_resources" {
  command = plan

  assert {
    condition = alltrue([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement :
      !anytrue([for a in s.Action : can(regex(":(Delete|Release|Stop|Detach|Disassociate|Revoke)", a))]) ||
      try(s.Condition.StringEquals["aws:ResourceTag/pdr:project"] == "payer-data-readiness", false) ||
    alltrue([for r in flatten([s.Resource]) : strcontains(r, "pdr")])])
    error_message = "every destructive watchdog action needs the project tag condition or a pdr name pattern"
  }
  assert {
    condition = one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DestroyTaggedOnly"]).Condition.StringEquals == {
      "aws:ResourceTag/pdr:project" = "payer-data-readiness"
      "aws:RequestedRegion"         = "us-east-1"
    }
    error_message = "tag-based destruction needs both the project tag and the region condition"
  }
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement :
    !anytrue([for a in s.Action : startswith(a, "s3:") && a != "s3:GetObject"])])
    error_message = "the watchdog never deletes or lists S3 (D-62): only the registry is read"
  }
  assert {
    condition = one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "Registry"]).Resource == [
      "arn:aws:s3:::pdr-tfstate-*/registry/deployments.json"
    ]
    error_message = "the watchdog reads the registry object only"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DestroyTaggedOnly"]).Action, "elasticloadbalancing:DeleteLoadBalancer")
    error_message = "load balancers (an hourly charge, ADR 0008) are deleted under the tag and region conditions"
  }
  assert {
    condition     = length([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DestroyByName"]) == 0
    error_message = "no destruction by name pattern (D-62)"
  }
}

run "environment_wildcard_refused" {
  command = plan
  variables { github_environment = "*" }
  expect_failures = [var.github_environment]
}

# A-58 (D-68): the deploy role creates and deletes the SMART key secrets but never handles a value.
run "deploy_role_never_handles_key_values" {
  command = plan

  assert {
    condition = alltrue(flatten([for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : [for a in flatten([s.Action]) :
    !contains(["secretsmanager:GetSecretValue", "secretsmanager:PutSecretValue", "secretsmanager:UpdateSecretVersionStage"], a)] if s.Effect == "Allow"]))
    error_message = "the deploy role must not read or write a secret's value"
  }
}
