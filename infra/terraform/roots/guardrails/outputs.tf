output "name_prefix" {
  description = "Prefix of every guardrail resource name."
  value       = module.context.name_prefix
}

output "deploy_role_arn" {
  description = "Role for the protected GitHub environment (kept out of the repository and evidence, D-18)."
  value       = module.iam.deploy_role_arn
  sensitive   = true
}

output "state_bucket" {
  description = "Terraform state bucket for the campaign backend (never published, D-18)."
  value       = module.budget_guardrails.state_bucket
  sensitive   = true
}
