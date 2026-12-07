output "repository_urls" {
  description = "Repository URLs by image family."
  value       = { for k, r in aws_ecr_repository.this : k => r.repository_url }
}

output "repository_arns" {
  description = "Repository ARNs by image family, for IAM policies."
  value       = { for k, r in aws_ecr_repository.this : k => r.arn }
}
