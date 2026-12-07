output "role_arns" {
  description = "Role ARNs by purpose: execution, states, lambda, scheduler, task-<family>."
  value       = local.role_arns
}

output "star_only_actions" {
  description = "Actions allowed on Resource \"*\" because AWS supports nothing narrower (asserted by the tests)."
  value       = local.star_only_actions
}
