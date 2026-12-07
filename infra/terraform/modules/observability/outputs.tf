output "log_group_names" {
  description = "Log group names by stream."
  value       = { for k, g in aws_cloudwatch_log_group.this : k => g.name }
}

output "alerts_topic_arn" {
  description = "Campaign alert topic."
  value       = aws_sns_topic.alerts.arn
}

output "log_group_arns" {
  description = "Log group ARNs by stream (without the :* suffix)."
  value       = { for k, g in aws_cloudwatch_log_group.this : k => g.arn }
}
