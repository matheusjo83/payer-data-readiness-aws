output "name_prefix" {
  description = "Prefix of every guardrail resource name."
  value       = module.context.name_prefix
}

output "deploy_role_arn" {
  description = "Role for the protected GitHub environment (kept out of the repository and evidence, D-18)."
  value       = module.iam.deploy_role_arn
  sensitive   = true
}

output "github_role_arns" {
  description = "GitHub OIDC roles by responsibility, stored as environment secrets (kept out of the repository and evidence, D-18)."
  value       = module.iam.github_role_arns
  sensitive   = true
}

output "state_bucket" {
  description = "Terraform state bucket for the campaign backend (never published, D-18)."
  value       = module.budget_guardrails.state_bucket
  sensitive   = true
}

output "image_repository_arns" {
  description = "Persistent image repositories (A-81), for the campaign root's pull permission."
  value       = module.image_registry.repository_arns
}

output "image_repository_urls" {
  description = "Persistent image repository URLs (A-81); they name the account, so the value stays in the state."
  value       = module.image_registry.repository_urls
  sensitive   = true
}
