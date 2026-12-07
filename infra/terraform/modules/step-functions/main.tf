# Step Functions (item 0.2-10, ADR 0003): one Standard state machine per upstream DAG, with
# execution logging to the campaign's states log group. Definitions are inputs; their timeouts
# are validated here (top level) and in tools/checks/check_repo.py (every nested state).

resource "aws_sfn_state_machine" "this" {
  for_each   = var.definitions
  name       = "${var.name_prefix}-${each.key}"
  type       = "STANDARD"
  role_arn   = var.role_arn
  definition = each.value

  logging_configuration {
    log_destination        = "${var.log_group_arn}:*"
    include_execution_data = false # inputs and outputs may carry identifiers of synthetic members; keep them out of logs
    level                  = "ERROR"
  }

  tracing_configuration {
    enabled = false
  }

  # checkov:skip=CKV_AWS_284: X-Ray tracing off in experiments (cost); execution history is exported as evidence
  # checkov:skip=CKV_AWS_285: execution data excluded from logs on purpose (include_execution_data = false); errors are logged
}
