# ADR 0014 (2026-12-13): the ECS and RDS service-linked roles. The first CreateDBInstance and the
# first Fargate task of a campaign need them, and AWS creates them on first use only when the
# caller may (iam:CreateServiceLinkedRole). No GitHub role may: DenyIdentityOutsideCampaignRoles
# denies iam:Create* outside the campaign roles, and that Deny stays. So the guardrails root,
# applied by the owner, creates them once. Neither existed in the account on 2026-12-13 (read-only
# check before rc.2). No charge. A role that already exists is imported instead of created
# (import block with the role's ARN as the ID).
resource "aws_iam_service_linked_role" "this" {
  for_each         = toset(var.service_linked_roles)
  aws_service_name = each.value
  description      = "Service-linked role for campaign ${each.value} resources (ADR 0014)"
}
