output "deploy_role_arn" {
  description = "Deploy and destroy role, assumed from the deploy and cleanup environments through OIDC."
  value       = aws_iam_role.github["deploy"].arn
}

output "github_role_arns" {
  description = "Every GitHub OIDC role by responsibility (deploy, run, audit, publish)."
  value       = { for k, r in aws_iam_role.github : k => r.arn }
}

output "oidc_provider_arn" {
  description = "GitHub OIDC provider (imported, not recreated, when it already exists: docs/17-oidc-iam-roles.md)."
  value       = aws_iam_openid_connect_provider.github.arn
}

output "watchdog_role_arn" {
  description = "Execution role of the watchdog Lambda."
  value       = aws_iam_role.watchdog.arn
}

output "permissions_boundary_arn" {
  description = "Boundary every campaign role must carry."
  value       = local.boundary
}

output "guardrail_policy_json" {
  description = "The managed Deny policy shared by every GitHub role (D-73, D-76), for tests and review."
  value       = aws_iam_policy.github_guardrails.policy
}
