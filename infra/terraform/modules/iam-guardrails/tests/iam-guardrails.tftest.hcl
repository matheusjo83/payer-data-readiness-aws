# Offline only (ADR 0009). Placeholder account; nothing here names a real resource.
mock_provider "aws" {}

variables {
  account_id = "111111111111"
}

# --- Trust boundaries (D-73 proposed) --------------------------------------------------------

run "oidc_trust_is_pinned" {
  command = plan

  assert {
    condition = jsondecode(aws_iam_role.github["deploy"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == [
      "repo:matheusjo83@139911423/payer-data-readiness-aws@1487703066:environment:aws-campaign",
    ]
    error_message = "the deploy role must trust the immutable subject of the reviewed environment only"
  }
  assert {
    condition     = jsondecode(aws_iam_role.github["deploy"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:job_workflow_ref"] == ["matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/heads/main"]
    error_message = "the deploy role must trust only the campaign workflow on main"
  }
  assert {
    condition = alltrue([for k, r in aws_iam_role.github :
      !can(jsondecode(r.assume_role_policy).Statement[0].Condition.StringLike) &&
      jsondecode(r.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com" &&
      length(jsondecode(r.assume_role_policy).Statement) == 1 &&
      jsondecode(r.assume_role_policy).Statement[0].Action == "sts:AssumeRoleWithWebIdentity" &&
      alltrue([for s in jsondecode(r.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] : !strcontains(s, "*") && !strcontains(s, ":ref:")])
    ])
    error_message = "every GitHub role: one statement, audience sts, exact environment subjects, no wildcard and no branch subject"
  }
}

run "roles_do_not_share_a_trust_boundary" {
  command = plan

  # No environment is trusted by two roles, so the sub claim alone (always evaluated by IAM)
  # separates the roles even if job_workflow_ref were not evaluated (V-1).
  assert {
    condition = length(distinct(flatten([for k, r in aws_iam_role.github :
      jsondecode(r.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"]]))) == length(flatten([for k, r in aws_iam_role.github :
    jsondecode(r.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"]]))
    error_message = "two roles trust the same environment"
  }
  assert {
    condition     = toset(keys(aws_iam_role.github)) == toset(["deploy", "cleanup", "run", "audit", "publish"])
    error_message = "one role per responsibility: deploy, cleanup, run, audit, publish"
  }
  assert {
    condition     = jsondecode(aws_iam_role.github["publish"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:job_workflow_ref"] == ["matheusjo83/payer-data-readiness-aws/.github/workflows/publish.yml@refs/heads/main"]
    error_message = "the publish role trusts its own workflow"
  }
  assert {
    condition = jsondecode(aws_iam_role.github["cleanup"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:job_workflow_ref"] == [
      "matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/heads/main",
      "matheusjo83/payer-data-readiness-aws/.github/workflows/cleanup.yml@refs/heads/main",
    ]
    error_message = "the cleanup role trusts the campaign workflow and the emergency cleanup workflow"
  }
  assert {
    condition = jsondecode(aws_iam_role.github["audit"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:job_workflow_ref"] == [
      "matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/heads/main",
      "matheusjo83/payer-data-readiness-aws/.github/workflows/reconcile.yml@refs/heads/main",
    ]
    error_message = "the audit role trusts the campaign workflow and the deferred reconciliation workflow"
  }
}

run "legacy_subject_format_is_still_exact" {
  command = plan
  variables { github_immutable_subject = false }

  assert {
    condition     = jsondecode(aws_iam_role.github["audit"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == ["repo:matheusjo83/payer-data-readiness-aws:environment:aws-audit"]
    error_message = "the name-based subject is exact too"
  }
}

run "environment_wildcard_refused" {
  command = plan
  variables {
    github_environments = { deploy = "*", cleanup = "c", run = "r", audit = "a", publish = "p" }
  }
  expect_failures = [var.github_environments]
}

run "shared_environment_refused" {
  command = plan
  variables {
    github_environments = { deploy = "aws-campaign", cleanup = "aws-campaign", run = "r", audit = "a", publish = "p" }
  }
  expect_failures = [var.github_environments]
}

run "branch_wildcard_refused" {
  command = plan
  variables { github_branch = "*" }
  expect_failures = [var.github_branch]
}

# --- Policies ------------------------------------------------------------------------------

run "no_admin_wildcards" {
  command = plan

  # Wildcards only as read prefixes (Describe*, List*, Get*) or in Deny statements.
  assert {
    condition = alltrue(flatten([for doc in concat([for k, p in aws_iam_role_policy.github : p.policy], [aws_iam_role_policy.watchdog.policy, aws_iam_policy.boundary.policy]) :
      [for s in jsondecode(doc).Statement : s.Effect == "Deny" || alltrue([for a in flatten([lookup(s, "Action", [])]) :
    a != "*" && !endswith(a, ":*") && (!strcontains(a, "*") || can(regex(":(Describe|List|Get)[A-Za-z]*\\*$", a)) || a == "s3:PutBucket*" || a == "s3:GetBucket*")])]]))
    error_message = "an Allow statement uses an administrative wildcard"
  }
  assert {
    condition     = alltrue([for k, p in aws_iam_role_policy.github : length(p.policy) < 10240])
    error_message = "inline role policies are limited to 10,240 characters"
  }
  assert {
    condition     = alltrue([for doc in [for k, p in aws_iam_role_policy.github : p.policy] : alltrue([for s in jsondecode(doc).Statement : s.Effect == "Deny" || !can(s.NotAction)])])
    error_message = "no Allow with NotAction"
  }
}

run "guardrail_denies_on_every_github_role" {
  command = plan

  # The shared denies are one managed policy attached to every GitHub role (inline size limit).
  assert {
    condition     = toset(keys(aws_iam_role_policy_attachment.github_guardrails)) == toset(keys(aws_iam_role.github))
    error_message = "every GitHub role has the shared guardrail policy attached"
  }
  assert {
    condition = length(setsubtract(
      ["DenyIdentityOutsideCampaignRoles", "DenyIdentityEscalation", "DenyWatchdogChanges", "DenyCostAndAuditControls", "DenyAlertTopicChanges",
      "DenyStateBucketChanges", "DenyRegistryDeletion", "DenyOtherRegions", "DenyTagRemoval", "DenyPermanentRemoval"],
    [for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s.Sid if s.Effect == "Deny"])) == 0
    error_message = "the shared policy carries every guardrail Deny"
  }
  assert {
    condition     = alltrue([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s.Effect == "Deny"]) && length(aws_iam_policy.github_guardrails.policy) < 6144
    error_message = "the shared policy only denies, within the 6,144-character managed policy limit"
  }
  assert {
    condition     = aws_iam_policy.github_guardrails.path == "/pdr/" && aws_iam_policy.github_guardrails.name == "pdr-github-guardrails"
    error_message = "the shared policy is pdr-github-guardrails under /pdr/ (not a campaign name)"
  }
  # Own trust policy, policies and other GitHub roles: IAM writes are denied outside campaign roles.
  assert {
    condition = alltrue([
      for a in ["iam:UpdateAssumeRolePolicy", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:AttachRolePolicy", "iam:DetachRolePolicy", "iam:PassRole", "iam:CreatePolicyVersion", "iam:Tag*"] :
      contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyIdentityOutsideCampaignRoles"]).Action, a) || anytrue([for x in one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyIdentityOutsideCampaignRoles"]).Action : endswith(x, "*") && startswith(a, trimsuffix(x, "*"))])
    ])
    error_message = "IAM writes outside campaign roles must be denied"
  }
  assert {
    condition = one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyIdentityOutsideCampaignRoles"]).NotResource == [
      "arn:aws:iam::111111111111:role/pdr/pdr-local-*", "arn:aws:iam::111111111111:role/pdr/pdr-smoke-*",
      "arn:aws:iam::111111111111:role/pdr/pdr-standard-*", "arn:aws:iam::111111111111:role/pdr/pdr-benchmark-*",
      "arn:aws:iam::111111111111:role/pdr/pdr-ha-*",
    ]
    error_message = "the only IAM entities a GitHub role may write are campaign roles (so not the shared policy either)"
  }
  # Campaign role patterns never match a guardrail role.
  assert {
    condition = alltrue([for n in concat([for k, r in aws_iam_role.github : r.name], [aws_iam_role.watchdog.name, "pdr-watchdog-scheduler"]) :
    !anytrue([for c in ["pdr-local-", "pdr-smoke-", "pdr-standard-", "pdr-benchmark-", "pdr-ha-"] : startswith(n, c)])])
    error_message = "a guardrail role name matches a campaign role pattern"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyWatchdogChanges"]).Resource, "arn:aws:lambda:*:111111111111:function:pdr-watchdog*") && contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyWatchdogChanges"]).Action, "lambda:*")
    error_message = "no GitHub role may change, invoke or delete the watchdog"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyStateBucketChanges"]).Action, "s3:DeleteBucket*") && contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyStateBucketChanges"]).Action, "s3:DeleteObjectVersion*")
    error_message = "the state bucket and its versions cannot be deleted"
  }
  assert {
    condition = alltrue([
      for a in ["budgets:Modify*", "budgets:Delete*", "ce:Update*", "cloudtrail:Stop*", "cloudtrail:Delete*"] :
    contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyCostAndAuditControls"]).Action, a)])
    error_message = "budget, Cost Explorer settings and CloudTrail cannot be changed"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyRegistryDeletion"]).Resource == ["arn:aws:s3:::pdr-tfstate-*/registry/deployments.json", "arn:aws:s3:::pdr-tfstate-*/leases/*"]
    error_message = "A-71: the registry and the leases are never deleted"
  }
  # Inline policies hold no Deny that belongs in the shared policy (one place to review).
  assert {
    condition = alltrue([for k, p in aws_iam_role_policy.github : alltrue([for s in jsondecode(p.policy).Statement :
    s.Effect == "Allow" || contains(["DenyStateAndRegistryWrites", "DenyTagWrites", "DenyPassingKeyRoles", "DenyRegistrySettings"], s.Sid)])])
    error_message = "an inline policy carries a Deny that is not role-specific"
  }
}

run "default_vpc_denied_when_present" {
  command = plan
  variables { protected_vpc_ids = ["vpc-0123456789abcdef0"] }

  assert {
    condition     = one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyDefaultVpc"]).Resource == ["arn:aws:ec2:us-east-1:111111111111:vpc/vpc-0123456789abcdef0"]
    error_message = "D1: the default VPC is denied by ARN"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyDefaultVpcContents"]).Condition.ArnEquals["ec2:Vpc"] == ["arn:aws:ec2:us-east-1:111111111111:vpc/vpc-0123456789abcdef0"] && one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyDefaultVpcContents"]).Action == ["ec2:*"]
    error_message = "D1: every EC2 action on resources inside the default VPC is denied"
  }
}

run "no_default_vpc_no_empty_statement" {
  command = plan

  assert {
    condition     = length([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if startswith(s.Sid, "DenyDefaultVpc")]) == 0
    error_message = "without a default VPC there is no statement (an empty Resource is invalid IAM)"
  }
}

run "protected_vpc_ids_must_be_vpc_ids" {
  command = plan
  variables { protected_vpc_ids = ["*"] }
  expect_failures = [var.protected_vpc_ids]
}

run "g1_cleanup_removals_need_project_tags" {
  command = plan

  assert {
    condition = alltrue([for sid in ["NetworkRemove", "RemoveTagged"] :
      one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == sid]).Condition == {
        StringEquals = { "aws:ResourceTag/pdr:project" = "payer-data-readiness", "aws:RequestedRegion" = "us-east-1" }
        Null         = { "aws:ResourceTag/pdr:deployment-id" = "false" }
    }])
    error_message = "G1: cleanup removals need the project tag, a deployment ID and the region"
  }
  assert {
    condition = toset(flatten([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : [for a in flatten([s.Action]) : a if startswith(a, "ec2:") && !startswith(a, "ec2:Describe")] if s.Effect == "Allow"])) == toset([
      "ec2:DeleteVpc", "ec2:DeleteSubnet", "ec2:DeleteInternetGateway", "ec2:DetachInternetGateway", "ec2:DeleteRouteTable", "ec2:DeleteRoute",
      "ec2:DisassociateRouteTable", "ec2:DeleteSecurityGroup", "ec2:RevokeSecurityGroupIngress", "ec2:RevokeSecurityGroupEgress",
    "ec2:DeleteVpcEndpoints", "ec2:ReleaseAddress", "ec2:DeleteNatGateway"])
    error_message = "G1: the cleanup role's EC2 writes are exactly the 13 reviewed removals"
  }
  assert {
    condition     = alltrue([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s.Sid == "NetworkRemove" || !anytrue([for a in flatten([s.Action]) : startswith(a, "ec2:") && !startswith(a, "ec2:Describe")]) if s.Effect == "Allow"])
    error_message = "G1: no EC2 removal outside the tag-conditioned statement"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "NetworkRemove"]).Condition == one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == "NetworkRemove"]).Condition
    error_message = "G1: the deploy role's EC2 removals carry the same tag conditions"
  }
  assert {
    condition     = !anytrue([for a in one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "Network"]).Action : can(regex(":(Delete|Detach|Disassociate|Release)", a))])
    error_message = "G1: the unconditioned network statement removes nothing (revokes only lock the VPC's own default group)"
  }
  # Every cleanup action is also a deploy action (literally or through a deploy wildcard), stops
  # work, is an inventory read (ADR 0014: the deploy role does not run the inventory) or verifies
  # evidence before its removal (0.8-77: the deploy role never removes evidence).
  assert {
    condition = length([for a in toset(flatten([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : flatten([s.Action]) if s.Effect == "Allow"])) : a
      if !contains(["ecs:StopTask", "states:StopExecution", "kms:ListKeys", "kms:ListResourceTags", "sqs:ListQueues", "sqs:ListQueueTags", "s3:GetObjectVersion"], a) && !anytrue([
        for d in flatten([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : flatten([s.Action]) if s.Effect == "Allow"]) :
        d == a || (endswith(d, "*") && startswith(a, trimsuffix(d, "*")))
    ])]) == 0
    error_message = "a cleanup action is not a deploy action"
  }
  # The cleanup destroys what deploy created, and a destroy first refreshes every resource: every
  # read the deploy role holds, the cleanup role holds too (the guardrails plan review found three missing).
  assert {
    condition = length(setsubtract(
      toset([for a in flatten([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : flatten([s.Action]) if s.Effect == "Allow"]) : a if can(regex(":(Get|List|Describe|BatchGet|View)", a))]),
      toset(flatten([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : flatten([s.Action]) if s.Effect == "Allow"]))
    )) == 0
    error_message = "a deploy read is missing from the cleanup role (a destroy refresh would be refused)"
  }
}

run "g2_control_tags_cannot_be_removed_forged_or_rewritten" {
  command = plan

  assert {
    condition = !anytrue(flatten([for k in ["cleanup", "run", "audit", "publish"] : [for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement :
    [for a in flatten([s.Action]) : can(regex(":(Tag|Untag|AddTags|RemoveTags|CreateTags|DeleteTags|PutBucketTagging|PutObjectTagging)", a))] if s.Effect == "Allow"]]))
    error_message = "G2: only the deploy role may write tags"
  }
  assert {
    condition     = alltrue([for k in ["cleanup", "run", "audit", "publish"] : contains([for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement : s.Sid if s.Effect == "Deny"], "DenyTagWrites")])
    error_message = "G2: roles other than deploy deny every tag write explicitly"
  }
  assert {
    condition = !anytrue(flatten([for k, p in aws_iam_role_policy.github : [for s in jsondecode(p.policy).Statement :
    [for a in flatten([s.Action]) : can(regex(":(Untag|RemoveTags|DeleteTags|DeleteBucketTagging|DeleteObjectTagging)", a))] if s.Effect == "Allow"]]))
    error_message = "G2: no GitHub role is allowed to remove a tag"
  }
  assert {
    condition = length(setsubtract(
      ["ec2:DeleteTags", "rds:RemoveTagsFromResource", "ecs:UntagResource", "logs:UntagResource", "states:UntagResource", "lambda:UntagResource", "ecr:UntagResource", "secretsmanager:UntagResource", "iam:UntagRole"],
      one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyTagRemoval"]).Action
    )) == 0
    error_message = "G2: tag removal is denied for every service the roles reach"
  }
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement :
    s.Sid == "TagOnCreate" || !contains(flatten([s.Action]), "ec2:CreateTags") if s.Effect == "Allow"])
    error_message = "G2: the deploy role tags EC2 resources only through TagOnCreate"
  }
  assert {
    condition = toset(one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "TagOnCreate"]).Condition.StringEquals["ec2:CreateAction"]) == toset([
      "CreateVpc", "CreateSubnet", "CreateInternetGateway", "CreateRouteTable", "CreateSecurityGroup", "AuthorizeSecurityGroupIngress",
    "AuthorizeSecurityGroupEgress", "CreateVpcEndpoint", "AllocateAddress", "CreateNatGateway"])
    error_message = "G2: EC2 tags only inside the campaign's creating calls"
  }
  assert {
    condition     = length([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if startswith(try(s.Sid, ""), "DenyControlTagRewrite")]) == 0
    error_message = "ADR 0015: the control-tag denies are not in the shared policy (they denied tagging at creation)"
  }
  assert {
    condition = [for s in jsondecode(aws_iam_policy.deploy_tag_control.policy).Statement : s.Sid] == [
    "DenyControlTagRewriteProject", "DenyControlTagRewriteDeploymentId", "DenyControlTagRewriteExpiresAt", "DenyControlTagRewriteLifecycle"]
    error_message = "ADR 0015: one control-tag deny per control key"
  }
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_policy.deploy_tag_control.policy).Statement :
      s.Effect == "Deny" && s.Resource == "*" && contains(s.Action, "ec2:CreateTags") && contains(s.Action, "iam:TagRole") &&
      length(s.Condition) == 3 && length(s.Condition["ForAnyValue:StringEquals"]["aws:TagKeys"]) == 1 &&
      s.Condition.Null["aws:ResourceTag/${s.Condition["ForAnyValue:StringEquals"]["aws:TagKeys"][0]}"] == "false" &&
      s.Condition.StringNotEquals["aws:ResourceTag/${s.Condition["ForAnyValue:StringEquals"]["aws:TagKeys"][0]}"] ==
    "$${aws:RequestTag/${s.Condition["ForAnyValue:StringEquals"]["aws:TagKeys"][0]}, 'absent'}"])
    error_message = "ADR 0015: a control tag is never rewritten with another value; at creation the resource tag equals the request tag"
  }
  assert {
    condition     = aws_iam_role_policy_attachment.deploy_tag_control.role == aws_iam_role.github["deploy"].name && length(aws_iam_policy.deploy_tag_control.policy) < 6144
    error_message = "ADR 0015: the control-tag policy is attached to the deploy role, within the managed-policy limit"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyPermanentRemoval"]).Condition.StringEquals["aws:ResourceTag/pdr:lifecycle"] == "permanent"
    error_message = "D2: permanent resources are never removed"
  }
}

run "a71_leases" {
  command = plan

  assert {
    condition = alltrue([for k in ["deploy", "cleanup"] :
    one([for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement : s if s.Sid == "Leases"]).Resource == ["arn:aws:s3:::pdr-tfstate-*/leases/*"]])
    error_message = "A-71: deploy and cleanup read and write leases only under leases/"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "Leases"]).Action == ["s3:GetObject", "s3:PutObject"]
    error_message = "A-71: the watchdog takes leases with conditional writes"
  }
  assert {
    condition = !anytrue(flatten([for doc in concat([for k, p in aws_iam_role_policy.github : p.policy], [aws_iam_role_policy.watchdog.policy]) : [for s in jsondecode(doc).Statement :
    contains(flatten([s.Action]), "s3:DeleteObject") && anytrue([for r in flatten([lookup(s, "Resource", [])]) : strcontains(r, "leases")]) if s.Effect == "Allow"]]))
    error_message = "A-71: no role may delete a lease"
  }
}

run "state_and_registry_writes" {
  command = plan

  assert {
    condition = alltrue([for k in ["run", "audit", "publish"] :
      one([for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement : s if s.Sid == "DenyStateAndRegistryWrites"]).Resource == ["arn:aws:s3:::pdr-tfstate-*/*"]
    ])
    error_message = "only the deploy role writes state or the registry"
  }
  assert {
    condition     = alltrue([for k in ["deploy", "cleanup"] : length([for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement : s if s.Sid == "DenyStateAndRegistryWrites"]) == 0])
    error_message = "the deploy and cleanup roles write the campaign state and the registry"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == "CampaignStateAndRegistry"]).Resource == ["arn:aws:s3:::pdr-tfstate-*/campaigns/*", "arn:aws:s3:::pdr-tfstate-*/registry/deployments.json"]
    error_message = "the cleanup role writes only the campaign state and the registry object"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "CampaignState"]).Resource == ["arn:aws:s3:::pdr-tfstate-*/campaigns/*"] && one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "CampaignStateLocks"]).Resource == ["arn:aws:s3:::pdr-tfstate-*/campaigns/*.tflock"]
    error_message = "the deploy role writes only campaign state keys and deletes only their lock files"
  }
  assert {
    condition = alltrue([for r in one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "Buckets"]).Resource :
    can(regex("^arn:aws:s3:::pdr-(local|smoke|standard|benchmark|ha)-\\*(/\\*)?$", r))])
    error_message = "the deploy role's bucket statement must not match the state bucket"
  }
}

run "least_privilege_per_role" {
  command = plan

  # Cleanup removes only: nothing created, changed, tagged, passed, registered or run.
  assert {
    condition = alltrue(flatten([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : [for a in flatten([s.Action]) :
      can(regex(":(Delete|Detach|Disassociate|Revoke|Release|Deregister|Describe|List|Get|View|Stop)", a)) || (a == "s3:PutObject" && contains(["CampaignStateAndRegistry", "Leases"], s.Sid)) ||
      # ADR 0014: removals that AWS authorizes with a Put action (bucket configuration, capacity providers)
      (s.Sid == "BucketConfigurationRemoval" && startswith(a, "s3:Put")) || (s.Sid == "RemoveTagged" && a == "ecs:PutClusterCapacityProviders") ||
      # 0.8-66: a read-level check the destroy's plan makes; it touches no resource
    (s.Sid == "ValidateStateMachines" && a == "states:ValidateStateMachineDefinition")] if s.Effect == "Allow"]))
    error_message = "the cleanup role may only read, stop and remove (and write state and the registry)"
  }
  assert {
    condition     = !anytrue(flatten([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : [for a in flatten([s.Action]) : contains(["iam:PassRole", "iam:CreateRole", "ecs:RunTask", "lambda:CreateFunction", "ec2:CreateVpc"], a)] if s.Effect == "Allow"]))
    error_message = "the cleanup role cannot build or run anything"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_role_policy.github["run"].policy).Statement : s if s.Sid == "DenyPassingKeyRoles"]).Resource, "arn:aws:iam::111111111111:role/pdr/pdr-smoke-*-exec-*")
    error_message = "the run role never passes a key-reading execution role (A-58)"
  }

  assert {
    condition     = !anytrue([for k in ["run", "audit", "publish"] : anytrue(flatten([for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement : [for a in flatten([s.Action]) : can(regex(":(Create|Delete|Modify|Update|Register|Deregister)", a))] if s.Effect == "Allow"]))])
    error_message = "run, audit and publish create, change or delete no infrastructure"
  }
  assert {
    condition     = alltrue(flatten([for s in jsondecode(aws_iam_role_policy.github["audit"].policy).Statement : [for a in flatten([s.Action]) : can(regex(":(Describe|List|Get|View)", a))] if s.Effect == "Allow"]))
    error_message = "the audit role only reads"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_role_policy.github["audit"].policy).Statement : s if s.Sid == "CostAndUsage"]).Action, "ce:GetCostAndUsage")
    error_message = "cost reconciliation reads Cost Explorer from the audit role only"
  }
  assert {
    condition     = !anytrue([for k in ["deploy", "cleanup", "run", "publish"] : anytrue(flatten([for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement : [for a in flatten([s.Action]) : startswith(a, "ce:Get")] if s.Effect == "Allow"]))])
    error_message = "Cost Explorer queries (charged per request) only from the audit role"
  }
  assert {
    condition     = alltrue(flatten([for s in jsondecode(aws_iam_role_policy.github["publish"].policy).Statement : [for a in flatten([s.Action]) : startswith(a, "ecr:")] if s.Effect == "Allow"]))
    error_message = "the publish role touches ECR only"
  }
  assert {
    condition     = !anytrue(flatten([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : [for a in flatten([s.Action]) : contains(["ecr:PutImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload"], a)] if s.Effect == "Allow"]))
    error_message = "the deploy role does not publish images"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["run"].policy).Statement : s if s.Sid == "PassTaskRoles"]).Condition.StringEquals["iam:PassedToService"] == "ecs-tasks.amazonaws.com"
    error_message = "the run role passes campaign roles to ECS tasks only"
  }
  assert {
    condition     = alltrue([for r in one([for s in jsondecode(aws_iam_role_policy.github["run"].policy).Statement : s if s.Sid == "InputsAndEvidence"]).Resource : strcontains(r, "-in-") || strcontains(r, "-ev-")])
    error_message = "the run role reaches the input and evidence buckets only"
  }
}

run "roles_created_only_with_boundary" {
  command = plan

  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "CreateBoundedRoles"]).Condition.StringEquals["iam:PermissionsBoundary"] == "arn:aws:iam::111111111111:policy/pdr/pdr-boundary"
    error_message = "the deploy role may create roles only with the boundary"
  }
  assert {
    condition = alltrue([for a in ["iam:CreateUser", "iam:CreateAccessKey", "iam:DeleteRolePermissionsBoundary", "iam:DeleteOpenIDConnectProvider", "sts:AssumeRole"] :
    contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyIdentityEscalation"]).Action, a)])
    error_message = "identity escalation must be denied explicitly"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyOtherRegions"]).Condition.StringNotEquals["aws:RequestedRegion"] == "us-east-1"
    error_message = "the deploy role must be confined to us-east-1"
  }
  assert {
    condition = alltrue([for sid in ["CreateBoundedRoles", "ManageCampaignRoles", "PassCampaignRoles"] :
    alltrue([for r in one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == sid]).Resource : can(regex("^arn:aws:iam::111111111111:role/pdr/pdr-(local|smoke|standard|benchmark|ha)-\\*$", r))])])
    error_message = "role administration and PassRole only on campaign role patterns"
  }
  assert {
    # 0.8-66: the provider validates a state machine definition before creating it; the action has no
    # resource type, so "*" in the region, and nothing else in the statement.
    condition = alltrue([for k in ["deploy", "cleanup"] : one([for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement : s if s.Sid == "ValidateStateMachines"]) == {
      Sid       = "ValidateStateMachines", Effect = "Allow", Action = ["states:ValidateStateMachineDefinition"], Resource = "*"
      Condition = { StringEquals = { "aws:RequestedRegion" = "us-east-1" } }
    }])
    error_message = "0.8-66: ValidateStateMachineDefinition alone, on \"*\" in the region, for deploy and cleanup"
  }
  assert {
    condition     = length([for k, p in aws_iam_role_policy.github : k if !contains(["deploy", "cleanup"], k) && strcontains(p.policy, "states:ValidateStateMachineDefinition")]) == 0
    error_message = "0.8-66: only the roles that run terraform plans validate state machine definitions"
  }
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s.Effect == "Deny" ||
    alltrue([for a in s.Action : !startswith(a, "iam:Create") && !startswith(a, "iam:Put") && !startswith(a, "iam:Attach")])])
    error_message = "the boundary must never allow identity administration"
  }
  assert {
    condition     = length(one([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s if s.Sid == "DenyPassingOtherRoles"]).NotResource) == 5
    error_message = "a bounded campaign role passes only campaign roles"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s if s.Sid == "DenyGuardrails"]).Resource, "arn:aws:s3:::pdr-tfstate-*/*")
    error_message = "workloads never write Terraform state or the registry"
  }
  # R3: whatever identity policy the deploy role writes, a bounded role reaches only campaign data,
  # secrets, images and work.
  assert {
    condition = alltrue([for r in one([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s if s.Sid == "DenyDataOutsideCampaign"]).NotResource :
    can(regex("^arn:aws:s3:::pdr-(local|smoke|standard|benchmark|ha)-\\*(/\\*)?$", r))])
    error_message = "bounded roles read and write campaign buckets only (never state, registry or other buckets)"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s if s.Sid == "DenyDataOutsideCampaign"]).Action, "s3:GetObject")
    error_message = "reading Terraform state is denied to bounded roles too"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s if s.Sid == "DenySecretsOutsideCampaign"]).NotResource == ["arn:aws:secretsmanager:us-east-1:111111111111:secret:rds!*", "arn:aws:secretsmanager:us-east-1:111111111111:secret:pdr-*"]
    error_message = "bounded roles read campaign secrets only"
  }
  assert {
    condition = alltrue([for r in one([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s if s.Sid == "DenyWorkOutsideCampaign"]).NotResource :
    can(regex(":(task-definition|function|stateMachine):pdr-(local|smoke|standard|benchmark|ha)-\\*$", replace(r, "task-definition/", "task-definition:")))])
    error_message = "bounded roles start work on campaign definitions only, never the watchdog"
  }
  assert {
    condition = alltrue([for sid in ["WorkloadCeiling", "DenyWorkOutsideCampaign"] :
    contains(one([for s in jsondecode(aws_iam_policy.boundary.policy).Statement : s if s.Sid == sid]).Action, "states:ListExecutions")])
    error_message = "0.8-95: a state machine lists its own runs (OneRunAtATime), on campaign state machines only"
  }
  assert {
    condition     = length(aws_iam_policy.boundary.policy) < 6144
    error_message = "managed policies are limited to 6,144 characters"
  }
}

run "watchdog_destroys_only_project_resources" {
  command = plan

  assert {
    condition = alltrue([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s.Effect == "Deny" ||
      !anytrue([for a in flatten([s.Action]) : can(regex(":(Delete|Release|Stop|Detach|Disassociate|Revoke)", a))]) ||
      try(s.Condition.StringEquals["aws:ResourceTag/pdr:project"] == "payer-data-readiness", false) ||
    alltrue([for r in flatten([s.Resource]) : strcontains(r, "pdr")])])
    error_message = "every destructive watchdog action needs the project tag condition or a pdr name pattern"
  }
  assert {
    condition = one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DestroyTaggedOnly"]).Condition == {
      StringEquals = {
        "aws:ResourceTag/pdr:project" = "payer-data-readiness"
        "aws:RequestedRegion"         = "us-east-1"
      }
      Null = { "aws:ResourceTag/pdr:deployment-id" = "false" }
    }
    error_message = "W1: tag-based destruction needs the project tag, a deployment ID and the region"
  }
  assert {
    condition = toset(one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DestroyTaggedOnly"]).Action) == toset([
      "ecs:StopTask", "rds:DeleteDBInstance", "ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints",
      "elasticloadbalancing:DeleteLoadBalancer", "ec2:ReleaseAddress",
    ])
    error_message = "W1: exactly the six calls of watchdog.ACTIONS"
  }
  assert {
    condition = toset([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s.Sid if s.Effect == "Allow" &&
      anytrue([for a in flatten([s.Action]) : can(regex(":(Delete|Release|Stop|Detach|Disassociate|Revoke|Terminate|Put|Start|Update|Create|Modify|Tag|Untag|Publish)", a))])
    ]) == toset(["DestroyTaggedOnly", "Leases", "OwnLogs", "Alerts", "Metrics"])
    error_message = "W1: the only write statements are the six calls, the lease, its own logs, alerts and metrics"
  }
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s.Sid != "DenyPermanentRemoval" || (
      s.Effect == "Deny" && toset(s.Action) == toset(one([for t in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : t if t.Sid == "DestroyTaggedOnly"]).Action) &&
    s.Condition.StringEquals["aws:ResourceTag/pdr:lifecycle"] == "permanent")]) && length([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DenyPermanentRemoval"]) == 1
    error_message = "W1, D2: permanent resources are denied for every watchdog action"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "ActivityList"]).Action == ["states:ListStateMachines"] && one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "ActivityRead"]).Resource == ["arn:aws:states:us-east-1:111111111111:stateMachine:pdr-*"] && toset(one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "ActivityRead"]).Action) == toset(["states:ListTagsForResource", "states:ListExecutions"])
    error_message = "W2: Step Functions reads only; tags and executions of pdr-* state machines; the list needs Resource *"
  }
  assert {
    condition     = !anytrue(flatten([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : [for a in flatten([s.Action]) : startswith(a, "states:") && !startswith(a, "states:List")]]))
    error_message = "W3 is deferred: the watchdog never stops or starts executions"
  }
  assert {
    condition     = length([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DenyDefaultVpcContents"]) == 0
    error_message = "without default VPCs the deny is absent (an empty ARN list is invalid IAM)"
  }
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement :
      s.Effect == "Deny" || !anytrue([for a in s.Action : startswith(a, "s3:") && a != "s3:GetObject"]) ||
    (s.Sid == "Leases" && s.Action == ["s3:GetObject", "s3:PutObject"] && s.Resource == ["arn:aws:s3:::pdr-tfstate-*/leases/*"])])
    error_message = "the watchdog never deletes or lists S3 (D-62): it reads the registry and writes only leases (A-71)"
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
  assert {
    condition     = aws_iam_role.watchdog.permissions_boundary == null && !anytrue([for k, r in aws_iam_role.github : strcontains(r.assume_role_policy, "lambda.amazonaws.com")])
    error_message = "the watchdog role is outside the campaign boundary and no GitHub role shares its trust"
  }
  assert {
    condition     = jsondecode(aws_iam_role.watchdog.assume_role_policy).Statement[0].Principal == { Service = "lambda.amazonaws.com" }
    error_message = "the watchdog is independent of GitHub: only Lambda assumes its role"
  }
}

# A-58 (D-68): no GitHub role handles a SMART key value.
run "github_roles_never_handle_key_values" {
  command = plan

  assert {
    condition = alltrue(flatten([for k, p in aws_iam_role_policy.github : [for s in jsondecode(p.policy).Statement : [for a in flatten([s.Action]) :
    !contains(["secretsmanager:GetSecretValue", "secretsmanager:PutSecretValue", "secretsmanager:UpdateSecretVersionStage"], a)] if s.Effect == "Allow"]]))
    error_message = "no GitHub role may read or write a secret's value"
  }
}

run "workflow_binding_can_be_disabled_explicitly" {
  command = plan
  variables { bind_workflow = false }

  assert {
    condition     = !can(jsondecode(aws_iam_role.github["run"].assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:job_workflow_ref"])
    error_message = "without the binding the trust is environment-only"
  }
}

run "watchdog_never_deletes_in_a_default_vpc" {
  command = plan

  variables {
    protected_vpc_ids = ["vpc-0a1b2c3d4e5f60718"]
  }

  assert {
    condition = one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DenyDefaultVpcContents"]) == {
      Sid       = "DenyDefaultVpcContents"
      Effect    = "Deny"
      Action    = ["ec2:DeleteNatGateway"]
      Resource  = "*"
      Condition = { ArnEquals = { "ec2:Vpc" = ["arn:aws:ec2:us-east-1:111111111111:vpc/vpc-0a1b2c3d4e5f60718"] } }
    }
    error_message = "W1, D1: the watchdog deletes no NAT gateway in a default VPC"
  }
}

# --- A-81: the persistent image registry ---------------------------------------------------------

run "a81_image_registry" {
  command = plan

  assert {
    condition = alltrue([for a in ["ecr:DeleteRepository", "ecr:BatchDeleteImage", "ecr:PutLifecyclePolicy", "ecr:SetRepositoryPolicy", "ecr:PutImageTagMutability", "ecr:PutImageScanningConfiguration", "ecr:UntagResource", "ecr:TagResource", "ecr:CreateRepository"] :
    contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyImageRegistryChanges"]).Action, a)]) && one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyImageRegistryChanges"]).Resource == ["arn:aws:ecr:us-east-1:111111111111:repository/pdr-images/*"]
    error_message = "A-81: no GitHub role creates, deletes, empties or reconfigures pdr-images"
  }
  assert {
    condition = one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyImagePushExceptPublish"]).Condition == {
      ArnNotEquals = { "aws:PrincipalArn" = "arn:aws:iam::111111111111:role/pdr/pdr-github-publish" }
    } && toset(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyImagePushExceptPublish"]).Action) == toset(["ecr:PutImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload"])
    error_message = "A-81: only the publish role pushes images (publication and consumption separated)"
  }
  assert {
    condition     = alltrue([for k in keys(aws_iam_role.github) : contains([for a in aws_iam_role_policy_attachment.github_guardrails : a.role if a.role == aws_iam_role.github[k].name], aws_iam_role.github[k].name)])
    error_message = "the shared denies (with the registry protection) are attached to every GitHub role"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["publish"].policy).Statement : s if s.Sid == "PushImages"]).Resource == ["arn:aws:ecr:us-east-1:111111111111:repository/pdr-images/*"]
    error_message = "A-81: the publish role pushes to the persistent registry only"
  }
  assert {
    condition = !anytrue(flatten([for k, p in aws_iam_role_policy.github : [for s in jsondecode(p.policy).Statement :
    s.Effect == "Allow" && anytrue([for a in flatten([s.Action]) : contains(["ecr:PutImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload"], a)]) if k != "publish"]]))
    error_message = "A-81: no role other than publish is granted a push action"
  }
  assert {
    condition     = length(aws_iam_policy.github_guardrails.policy) <= 6144
    error_message = "the shared managed policy must stay within the 6,144-character IAM limit"
  }
  assert {
    condition     = !anytrue([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : anytrue([for a in flatten([s.Action]) : startswith(a, "ecr:")])])
    error_message = "the watchdog has no ECR permission at all"
  }
}


run "w4_lease_writes" {
  command = plan

  assert {
    condition = one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyUnconditionalLeaseWrites"]) == {
      Sid       = "DenyUnconditionalLeaseWrites", Effect = "Deny", Action = ["s3:PutObject"], Resource = ["arn:aws:s3:::pdr-tfstate-*/leases/*"]
      Condition = { Null = { "s3:if-match" = "true", "s3:if-none-match" = "true" } }
    }
    error_message = "W4: every GitHub role is denied a lease write with neither conditional header"
  }
  assert {
    condition = contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyRegistryDeletion"]).Resource, "arn:aws:s3:::pdr-tfstate-*/leases/*") && contains(
    one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyStateBucketChanges"]).Action, "s3:DeleteObjectVersion*")
    error_message = "W4: no GitHub role deletes a lease or removes one of its versions"
  }
  assert {
    condition = one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DenyUnconditionalLeaseWrites"]).Condition == {
      Null = { "s3:if-match" = "true", "s3:if-none-match" = "true" }
    } && toset(one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DenyLeaseDeletion"]).Action) == toset(["s3:DeleteObject", "s3:DeleteObjectVersion"])
    error_message = "W4: the watchdog (no managed guardrails policy) carries the lease protections itself"
  }
  assert {
    condition     = length(aws_iam_policy.github_guardrails.policy) <= 6144
    error_message = "the shared managed policy must stay within the 6,144-character IAM limit"
  }
  assert {
    condition = !anytrue(flatten([for k, p in aws_iam_role_policy.github : [for s in jsondecode(p.policy).Statement :
      s.Effect == "Allow" && contains(flatten([s.Resource]), "arn:aws:s3:::pdr-tfstate-*/leases/*") &&
    anytrue([for a in flatten([s.Action]) : contains(["s3:DeleteObject", "s3:DeleteObjectVersion"], a)]) if k == "run" || k == "audit" || k == "publish"]]))
    error_message = "W4 and A-80 deferred: run, audit and publish are granted no lease write or deletion"
  }
  assert {
    condition = !anytrue([for s in jsondecode(aws_iam_role_policy.github["run"].policy).Statement :
    s.Effect == "Allow" && anytrue([for r in flatten([s.Resource]) : strcontains(r, "leases")])])
    error_message = "A-80 is deferred to before C2: the run role has no access to leases/*"
  }
}

# --- F-12: NAT gateways and VPC endpoints (no ec2:Vpc key) -------------------------------------

run "f12_nat_endpoint_identification" {
  command = plan

  variables {
    protected_vpc_ids = ["vpc-0a1b2c3d4e5f60718"]
  }

  # One Deny per mandatory identification, each with exactly one operator and one key: a statement
  # holding several conditions would deny only when all of them hold.
  assert {
    condition = jsondecode(aws_iam_policy.github_network_guardrails.policy).Statement == [
      { Sid = "DenyNatEndpointWithoutProjectTag", Effect = "Deny", Action = ["ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"], Resource = "*",
      Condition = { Null = { "aws:ResourceTag/pdr:project" = "true" } } },
      { Sid = "DenyNatEndpointOtherProject", Effect = "Deny", Action = ["ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"], Resource = "*",
      Condition = { StringNotEquals = { "aws:ResourceTag/pdr:project" = "payer-data-readiness" } } },
      { Sid = "DenyNatEndpointWithoutDeploymentTag", Effect = "Deny", Action = ["ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"], Resource = "*",
      Condition = { Null = { "aws:ResourceTag/pdr:deployment-id" = "true" } } },
      { Sid = "DenyNatEndpointMalformedDeployment", Effect = "Deny", Action = ["ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"], Resource = "*",
        Condition = { StringNotLike = { "aws:ResourceTag/pdr:deployment-id" = [
          "local-????????-*", "smoke-????????-*", "standard-????????-*", "benchmark-????????-*", "ha-????????-*",
      ] } } },
      { Sid = "DenyNatEndpointWithoutName", Effect = "Deny", Action = ["ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"], Resource = "*",
      Condition = { Null = { "aws:ResourceTag/Name" = "true" } } },
      { Sid = "DenyNatEndpointForeignName", Effect = "Deny", Action = ["ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"], Resource = "*",
        Condition = { StringNotLike = { "aws:ResourceTag/Name" = [
          "pdr-local-????????-*", "pdr-smoke-????????-*", "pdr-standard-????????-*", "pdr-benchmark-????????-*", "pdr-ha-????????-*",
      ] } } },
    ]
    error_message = "F-12: six separate denies for NAT gateways and VPC endpoints, one condition each"
  }
  assert {
    condition     = alltrue([for s in jsondecode(aws_iam_policy.github_network_guardrails.policy).Statement : length(keys(s.Condition)) == 1 && length(keys(values(s.Condition)[0])) == 1])
    error_message = "F-12: a statement with several conditions would need all of them to deny (AND)"
  }
  assert {
    condition     = toset(keys(aws_iam_role_policy_attachment.github_network_guardrails)) == toset(keys(aws_iam_role.github)) && alltrue([for k, a in aws_iam_role_policy_attachment.github_network_guardrails : a.role == aws_iam_role.github[k].name])
    error_message = "F-12: every GitHub role carries the network guardrails"
  }
  assert {
    condition     = aws_iam_policy.github_network_guardrails.name == "pdr-github-network-guardrails" && aws_iam_policy.github_network_guardrails.path == "/pdr/" && length(aws_iam_policy.github_network_guardrails.policy) < 6144
    error_message = "F-12: pdr-github-network-guardrails under /pdr/, within the managed policy limit"
  }
  # The watchdog has no managed policy: the same six statements are in its own policy.
  assert {
    condition = alltrue([for s in jsondecode(aws_iam_policy.github_network_guardrails.policy).Statement :
    contains([for t in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : jsonencode(t)], jsonencode(s))])
    error_message = "F-12: the watchdog carries every network guardrail deny"
  }
  # The default-VPC denies stay where the key exists (security groups, subnets): F-12 adds, never replaces.
  assert {
    condition     = length([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyDefaultVpcContents" && s.Action == ["ec2:*"]]) == 1 && length([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DenyDefaultVpcContents"]) == 1
    error_message = "F-12: the default-VPC denies are kept"
  }
  # The allow statements are not widened: NAT and endpoint removals still need the G1 tags.
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.watchdog.policy).Statement : s if s.Sid == "DestroyTaggedOnly"]).Condition.Null["aws:ResourceTag/pdr:deployment-id"] == "false"
    error_message = "F-12 does not replace the G1 allow condition"
  }
}

# --- ADR 0014: inventory, SNS and destroy permissions (C1 attempt 1, 2026-12-13) ---------------

run "adr0014_inventory_reads_only_where_the_inventory_runs" {
  command = plan

  assert {
    condition = alltrue([for k, p in aws_iam_role_policy.github : join(",", sort(distinct(flatten([for s in jsondecode(p.policy).Statement : [for a in flatten([s.Action]) : a if startswith(a, "kms:") || startswith(a, "sqs:")] if s.Effect == "Allow"])))) == (
    contains(["cleanup", "audit"], k) ? "kms:DescribeKey,kms:ListKeys,kms:ListResourceTags,sqs:ListQueueTags,sqs:ListQueues" : k == "deploy" ? "kms:DescribeKey" : "")])
    error_message = "KMS and SQS listings only for the roles that run the inventory (cleanup, audit); deploy only describes the RDS secret key"
  }
  assert {
    condition = alltrue(flatten([for k, p in aws_iam_role_policy.github : [for s in jsondecode(p.policy).Statement : [for a in flatten([s.Action]) :
    contains(["kms:ListKeys", "kms:DescribeKey", "kms:ListResourceTags", "sqs:ListQueues", "sqs:ListQueueTags"], a) if startswith(a, "kms:") || startswith(a, "sqs:")] if s.Effect == "Allow"]]))
    error_message = "no KMS or SQS write, wildcard or decrypt for any GitHub role"
  }
  assert {
    condition = alltrue(flatten([for k in ["cleanup", "audit"] : [for s in jsondecode(aws_iam_role_policy.github[k].policy).Statement :
    s.Resource == "*" ? toset(flatten([s.Action])) == toset(["kms:ListKeys", "sqs:ListQueues"]) && s.Condition == { StringEquals = { "aws:RequestedRegion" = "us-east-1" } } : true if s.Sid == "InventoryListings"]]))
    error_message = "Resource \"*\" only for ListKeys and ListQueues (no resource-level form), in the region"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["audit"].policy).Statement : s if s.Sid == "InventoryTagReads"]).Resource == ["arn:aws:kms:us-east-1:111111111111:key/*", "arn:aws:sqs:us-east-1:111111111111:*"]
    error_message = "per-resource KMS and SQS reads are scoped to the account and region"
  }
  assert {
    condition = alltrue([for r in one([for s in jsondecode(aws_iam_role_policy.github["audit"].policy).Statement : s if s.Sid == "CampaignBucketReads"]).Resource :
    can(regex("^arn:aws:s3:::pdr-(local|smoke|standard|benchmark|ha)-\\*$", r))])
    error_message = "the audit role reads tags of campaign buckets only (not the state bucket, not objects)"
  }
}

run "adr0014_alert_topic" {
  command = plan

  assert {
    condition = alltrue(flatten([for sid in ["AlertTopicCreate", "AlertTopicChange"] : [for r in one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == sid]).Resource :
    can(regex("^arn:aws:sns:us-east-1:111111111111:pdr-(local|smoke|standard|benchmark|ha)-\\*-alerts$", r))]]))
    error_message = "the deploy role creates and changes only campaign alert topics (never pdr-guardrails-*)"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "AlertTopicCreate"]).Condition.StringEquals["aws:RequestTag/pdr:project"] == "payer-data-readiness" && one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "AlertTopicCreate"]).Condition.Null["aws:RequestTag/pdr:deployment-id"] == "false"
    error_message = "a topic is created and tagged only with the project tags in the request"
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_role_policy.github["deploy"].policy).Statement : s if s.Sid == "AlertTopicChange"]).Condition.Null["aws:ResourceTag/pdr:deployment-id"] == "false"
    error_message = "a topic is changed or deleted only when it carries a deployment ID"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyAlertTopicChanges"]).Resource, "arn:aws:sns:*:111111111111:pdr-guardrails-*")
    error_message = "the guardrails topic keeps its explicit Deny"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == "RemoveTagged"]).Action, "sns:DeleteTopic") && one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == "RemoveTagged"]).Condition.Null["aws:ResourceTag/pdr:deployment-id"] == "false"
    error_message = "the cleanup role deletes a topic only with the project tags and a deployment ID (G1)"
  }
  assert {
    condition     = contains(one([for s in jsondecode(aws_iam_policy.github_guardrails.policy).Statement : s if s.Sid == "DenyPermanentRemoval"]).Action, "sns:DeleteTopic")
    error_message = "a permanent topic is never removed (D2)"
  }
}

run "adr0014_destroy_of_bucket_configuration" {
  command = plan

  assert {
    condition = alltrue([for r in one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == "BucketConfigurationRemoval"]).Resource :
    can(regex("^arn:aws:s3:::pdr-(local|smoke|standard|benchmark|ha)-\\*$", r))])
    error_message = "bucket configuration removal only on campaign buckets"
  }
  assert {
    condition     = !contains(one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == "BucketConfigurationRemoval"]).Action, "s3:PutBucketPolicy") && !contains(one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == "BucketConfigurationRemoval"]).Action, "s3:PutBucketAcl")
    error_message = "the cleanup role never writes a bucket policy or ACL"
  }
}

run "rc5_evidence_version_reads" {
  command = plan

  assert {
    condition = one([for s in jsondecode(aws_iam_role_policy.github["cleanup"].policy).Statement : s if s.Sid == "EvidenceVersionReads"]) == {
      Sid      = "EvidenceVersionReads", Effect = "Allow", Action = ["s3:GetObjectVersion"]
      Resource = [for e in ["local", "smoke", "standard", "benchmark", "ha"] : "arn:aws:s3:::pdr-${e}-*-ev-*/evidence/*"]
    }
    error_message = "0.8-77: the cleanup role reads object versions of campaign evidence packages only"
  }
  assert {
    condition = !anytrue(flatten([for k, p in aws_iam_role_policy.github : [for s in jsondecode(p.policy).Statement :
    contains(flatten([s.Action]), "s3:GetObjectVersion") || contains(flatten([s.Action]), "s3:GetObject*") || contains(flatten([s.Action]), "s3:*") if s.Effect == "Allow" && s.Sid != "EvidenceVersionReads"]]))
    error_message = "0.8-77: no other statement of any role reads object versions"
  }
  assert {
    condition     = length([for k, p in aws_iam_role_policy.github : k if anytrue([for s in jsondecode(p.policy).Statement : s.Sid == "EvidenceVersionReads"])]) == 1
    error_message = "0.8-77: only the cleanup role verifies evidence before its removal"
  }
}
