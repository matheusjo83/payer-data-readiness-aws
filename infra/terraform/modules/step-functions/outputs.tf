output "state_machine_arns" {
  description = "State machine ARNs by name."
  value       = { for k, m in aws_sfn_state_machine.this : k => m.arn }
}

output "definitions" {
  description = "Deployed definitions by name (asserted by the campaign root tests)."
  value       = { for k, m in aws_sfn_state_machine.this : k => m.definition }
}
