output "name_prefix" {
  description = "Prefix of every resource name."
  value       = local.name_prefix
}

output "tags" {
  description = "Tags applied to every resource through the provider's default_tags."
  value       = local.tags
}
