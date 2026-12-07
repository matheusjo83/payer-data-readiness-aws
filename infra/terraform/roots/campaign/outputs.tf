output "name_prefix" {
  description = "Prefix of every resource name in this campaign."
  value       = module.context.name_prefix
}

output "bucket_names" {
  description = "Campaign bucket names by purpose."
  value       = module.s3.bucket_names
}

output "repository_urls" {
  description = "Container repositories by image family."
  value       = module.ecr.repository_urls
}
