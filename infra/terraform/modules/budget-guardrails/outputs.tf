output "state_bucket" {
  description = "Terraform state bucket (backend input at deploy time; never published, D-18)."
  value       = aws_s3_bucket.state.bucket
  sensitive   = true
}

output "alerts_topic_arn" {
  description = "Budget alert topic; subscriptions are added outside the repository."
  value       = aws_sns_topic.alerts.arn
}
