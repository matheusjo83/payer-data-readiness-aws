output "name_prefix" {
  description = "Prefix of every guardrail resource name."
  value       = module.context.name_prefix
}

output "deploy_role_arn" {
  description = "Role for the protected GitHub environment (kept out of the repository and evidence, D-18)."
  value       = module.iam.deploy_role_arn
  sensitive   = true
}
