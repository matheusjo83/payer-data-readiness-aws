output "name_prefix" {
  description = "Prefix of every resource name in this campaign."
  value       = module.context.name_prefix
}

output "bucket_names" {
  description = "Campaign bucket names by purpose."
  value       = module.s3.bucket_names
}

output "repository_urls" {
  description = "Per-campaign container repositories by image family; empty with the persistent registry (A-81)."
  value       = length(module.ecr) > 0 ? module.ecr[0].repository_urls : {}
}
