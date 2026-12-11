output "secret_arns" {
  description = "Secret ARNs by key name (infra/smart-keys.json secrets)."
  value       = { for k, s in aws_secretsmanager_secret.this : k => s.arn }
}

output "spec" {
  description = "infra/smart-keys.json, decoded."
  value       = local.spec
}
