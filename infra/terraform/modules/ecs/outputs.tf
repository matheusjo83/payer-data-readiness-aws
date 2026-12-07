output "cluster_arn" {
  description = "Campaign cluster."
  value       = aws_ecs_cluster.this.arn
}

output "task_definition_arns" {
  description = "Task definition ARNs by family."
  value       = { for k, t in aws_ecs_task_definition.this : k => t.arn }
}
