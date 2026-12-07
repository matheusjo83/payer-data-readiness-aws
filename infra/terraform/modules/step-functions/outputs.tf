output "state_machine_arns" {
  description = "State machine ARNs by name."
  value       = { for k, m in aws_sfn_state_machine.this : k => m.arn }
}
