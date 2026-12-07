output "tasks_security_group_id" {
  description = "Security group of the ECS tasks."
  value       = aws_security_group.tasks.id
}

output "lambda_security_group_id" {
  description = "Security group of Lambda functions that reach the database."
  value       = aws_security_group.lambda.id
}

output "db_security_group_id" {
  description = "Security group of the RDS instances."
  value       = aws_security_group.db.id
}
