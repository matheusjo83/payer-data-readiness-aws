output "repository_arns" {
  description = "Repository ARNs by image, for the pull permissions of the campaign task execution role."
  value       = { for k, r in aws_ecr_repository.this : k => r.arn }
}

output "repository_urls" {
  description = "Repository URLs by image (they name the account: never committed or published)."
  value       = { for k, r in aws_ecr_repository.this : k => r.repository_url }
  sensitive   = true
}
