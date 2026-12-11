# GitHub OIDC roles, one per responsibility (D-73 proposed, ADR 0010 proposed).
#
# Trust boundary. A role is assumable only by a job of this repository that (1) references one of
# the role's own protected environments (sub claim, evaluated by IAM) and, with bind_workflow,
# (2) runs one of the role's workflow files from the default branch (job_workflow_ref claim).
# No two roles share an environment, so the environment alone separates them; check_repo.py
# also confines each environment to its workflow files. Whether IAM evaluates job_workflow_ref
# for a workflow that is not reusable is not settled by the documentation (V-1 in
# docs/17-oidc-iam-roles.md); the binding fails closed, and aws-oidc-check verifies it.
# The temporary authentication role used by .github/workflows/aws-oidc-check.yml was created by
# hand and is not managed here (docs/17-oidc-iam-roles.md, section 7); it has no permissions.

locals {
  github_subject_prefix = var.github_immutable_subject ? format(
    "repo:%s@%s/%s@%s",
    split("/", var.github_repository)[0], var.github_owner_id,
    split("/", var.github_repository)[1], var.github_repository_id,
  ) : "repo:${var.github_repository}"

  github_roles = {
    deploy = {
      name         = "pdr-github-deploy"
      environments = [var.github_environments.deploy]
      workflows    = [var.github_workflows.campaign]
      policy       = local.deploy_policy
      description  = "Campaign deploy (Terraform campaign root), registry writes"
    }
    cleanup = {
      name         = "pdr-github-cleanup"
      environments = [var.github_environments.cleanup]
      workflows    = [var.github_workflows.campaign, var.github_workflows.cleanup]
      policy       = local.cleanup_policy
      description  = "Campaign destroy, tag-scoped sweep and deregistration (removes only)"
    }
    run = {
      name         = "pdr-github-run"
      environments = [var.github_environments.run]
      workflows    = [var.github_workflows.campaign]
      policy       = local.run_policy
      description  = "Campaign workload runs, input staging and evidence export"
    }
    audit = {
      name         = "pdr-github-audit"
      environments = [var.github_environments.audit]
      workflows    = [var.github_workflows.campaign, var.github_workflows.reconcile]
      policy       = local.audit_policy
      description  = "Residual audit and cost reconciliation (read only)"
    }
    publish = {
      name         = "pdr-github-publish"
      environments = [var.github_environments.publish]
      workflows    = [var.github_workflows.publish]
      policy       = local.publish_policy
      description  = "Image publication by digest into campaign repositories"
    }
  }

  github_trust = {
    for k, r in local.github_roles : k => {
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Principal = { Federated = local.oidc_arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = merge(
            {
              "${local.oidc_host}:aud" = "sts.amazonaws.com"
              "${local.oidc_host}:sub" = [for e in r.environments : "${local.github_subject_prefix}:environment:${e}"]
            },
            var.bind_workflow ? {
              "${local.oidc_host}:job_workflow_ref" = [for w in r.workflows : "${var.github_repository}/.github/workflows/${w}@refs/heads/${var.github_branch}"]
            } : {},
          )
        }
      }]
    }
  }
}

resource "aws_iam_role" "github" {
  for_each             = local.github_roles
  name                 = each.value.name
  path                 = "/pdr/"
  description          = each.value.description
  max_session_duration = 3600
  assume_role_policy   = jsonencode(local.github_trust[each.key])
}

resource "aws_iam_role_policy" "github" {
  # checkov:skip=CKV_AWS_355: read-only actions, EC2 network actions (IDs unknown before creation, confined to us-east-1), ecs:RegisterTaskDefinition, ecr:GetAuthorizationToken and ce:GetCostAndUsage need "*"; to be narrowed from CloudTrail after the smoke test (v0.8.0)
  # checkov:skip=CKV_AWS_290: writes on "*" are EC2 network actions under the region condition, and Deny statements
  # checkov:skip=CKV_AWS_289: iam:PassRole is limited to campaign roles by resource pattern and service condition
  # checkov:skip=CKV_AWS_288: data access is limited to campaign buckets and the registry object by resource pattern
  for_each = local.github_roles
  name     = "${each.value.name}-policy"
  role     = aws_iam_role.github[each.key].id
  policy   = jsonencode(each.value.policy)
}

