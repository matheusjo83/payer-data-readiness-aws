output "endpoints" {
  description = "Database endpoints by name (legacy, catalog); never published (D-18)."
  value       = { for k, d in aws_db_instance.this : k => d.address }
  sensitive   = true
}

output "secret_arns" {
  description = "ARNs of the RDS-managed master secrets, for the task roles."
  value       = [for d in aws_db_instance.this : d.master_user_secret[0].secret_arn]
}

output "secret_arns_by_name" {
  description = "RDS-managed master secret ARNs by database name (legacy, catalog), for task definition secrets."
  value       = { for k, d in aws_db_instance.this : k => d.master_user_secret[0].secret_arn }
}

output "database_names" {
  description = "Database names by instance name (legacy, catalog)."
  value       = { for k, d in aws_db_instance.this : k => d.db_name }
}
