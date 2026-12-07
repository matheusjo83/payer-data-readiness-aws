output "endpoints" {
  description = "Database endpoints by name (legacy, catalog); never published (D-18)."
  value       = { for k, d in aws_db_instance.this : k => d.address }
  sensitive   = true
}

output "secret_arns" {
  description = "ARNs of the RDS-managed master secrets, for the task roles."
  value       = [for d in aws_db_instance.this : d.master_user_secret[0].secret_arn]
}
