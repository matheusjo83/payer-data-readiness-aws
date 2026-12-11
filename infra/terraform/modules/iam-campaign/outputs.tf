output "role_arns" {
  description = "Role ARNs by purpose: execution, states, lambda, scheduler, task-<family>, exec-<key family>."
  value       = local.role_arns
}

output "star_only_actions" {
  description = "Actions allowed on Resource \"*\" because AWS supports nothing narrower (asserted by the tests)."
  value       = local.star_only_actions
}

output "execution_role_arns" {
  description = "Execution role by task family: the family's own for the key families (A-58), the shared one otherwise."
  value       = { for f in local.families : f => contains(local.key_exec_families, f) ? local.role_arns["exec-${f}"] : local.role_arns.execution }
}

output "families" {
  description = "Task families with a task role (the general four and the key families of infra/smart-keys.json)."
  value       = sort(tolist(local.families))
}
