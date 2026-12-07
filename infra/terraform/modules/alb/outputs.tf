output "target_group_arn" {
  description = "Target group of the API tasks (null when disabled)."
  value       = one(aws_lb_target_group.api[*].arn)
}
