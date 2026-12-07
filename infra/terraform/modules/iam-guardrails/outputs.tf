output "deploy_role_arn" {
  description = "Role assumed by the protected GitHub environment through OIDC."
  value       = aws_iam_role.deploy.arn
}

output "watchdog_role_arn" {
  description = "Execution role of the watchdog Lambda."
  value       = aws_iam_role.watchdog.arn
}

output "permissions_boundary_arn" {
  description = "Boundary every campaign role must carry."
  value       = local.boundary
}
