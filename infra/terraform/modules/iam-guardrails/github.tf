# GitHub OIDC roles, one per responsibility (D-73 proposed, ADR 0010 proposed).
#
# Trust boundary. A role is assumable only by a job of this repository that (1) references one of
# the role's own protected environments (sub claim, evaluated by IAM) and, with bind_workflow,
# (2) runs one of the role's workflow files from the default branch (job_workflow_ref claim).
# No two roles share an environment, so the environment alone separates them; check_repo.py
# also confines each environment to its workflow files. IAM evaluates job_workflow_ref for a
# workflow that is not reusable: V-1 passed in the authentication check (run 48700735970,
# docs/evidence/v0.8.0/v1-oidc-check.md); the binding fails closed. That check and its hand-made,
# permission-less role were never managed here and are retired (backlog 0.8-03,
# docs/17-oidc-iam-roles.md, section 11.6).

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

  # The shared Deny statements are attached before an inline policy changes, so a role never runs
  # with its new Allow statements and without the denies.
  depends_on = [aws_iam_role_policy_attachment.github_guardrails, aws_iam_role_policy_attachment.github_network_guardrails, aws_iam_role_policy_attachment.deploy_tag_control]
}

# The Deny statements every GitHub role carries (guardrail_denies), as one managed policy: the
# inline policy of a role is limited to 10,240 characters, a managed policy to 6,144. Every GitHub
# role is denied writing it (DenyIdentityOutsideCampaignRoles, DenyIdentityEscalation).
resource "aws_iam_policy" "github_guardrails" {
  name        = "pdr-github-guardrails"
  path        = "/pdr/"
  description = "Explicit denies shared by every GitHub OIDC role (D-73, D-76)"
  policy      = jsonencode({ Version = "2012-10-17", Statement = local.guardrail_denies })

  # ADR 0015: the deploy role's control-tag denies are attached before the old shared statement
  # leaves this policy, so no apply order leaves the deploy role without them.
  depends_on = [aws_iam_role_policy_attachment.deploy_tag_control]
}

# ADR 0015 (D-97): the control-tag rewrite denies of the deploy role (the only role that writes
# tags), one statement per control key. Every GitHub role is denied writing it, as for the other
# pdr-github-* policies.
resource "aws_iam_policy" "deploy_tag_control" {
  name        = "pdr-github-deploy-tag-control"
  path        = "/pdr/"
  description = "Control tags are never rewritten with another value; tagging at creation is allowed (ADR 0015)"
  policy      = jsonencode({ Version = "2012-10-17", Statement = local.deploy_tag_control })
}

resource "aws_iam_role_policy_attachment" "deploy_tag_control" {
  role       = aws_iam_role.github["deploy"].name
  policy_arn = aws_iam_policy.deploy_tag_control.arn
}

resource "aws_iam_role_policy_attachment" "github_guardrails" {
  for_each   = local.github_roles
  role       = aws_iam_role.github[each.key].name
  policy_arn = aws_iam_policy.github_guardrails.arn
}

# F-12: a second managed policy, because pdr-github-guardrails is close to the 6144-character
# limit of a managed policy. The same denies are restated in the watchdog's own policy.
resource "aws_iam_policy" "github_network_guardrails" {
  name        = "pdr-github-network-guardrails"
  path        = "/pdr/"
  description = "NAT gateway and VPC endpoint removal only with every project identification (F-12)"
  policy      = jsonencode({ Version = "2012-10-17", Statement = local.f12_denies })
}

resource "aws_iam_role_policy_attachment" "github_network_guardrails" {
  for_each   = local.github_roles
  role       = aws_iam_role.github[each.key].name
  policy_arn = aws_iam_policy.github_network_guardrails.arn
}

