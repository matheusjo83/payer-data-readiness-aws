# Offline only (ADR 0009).
mock_provider "aws" {}

variables {
  name_prefix   = "pdr-smoke-c1"
  role_arn      = "arn:aws:iam::111111111111:role/pdr/states"
  log_group_arn = "arn:aws:logs:us-east-1:111111111111:log-group:/pdr/pdr-smoke-c1/states"
  definitions   = { "legacy-cdc-refresh" = file("tests/fixtures/example.asl.json") }
}

run "standard_with_logging" {
  command = plan

  assert {
    condition     = aws_sfn_state_machine.this["legacy-cdc-refresh"].type == "STANDARD"
    error_message = "Standard workflows (exactly-once, history) as in ADR 0003"
  }
  assert {
    condition     = one(aws_sfn_state_machine.this["legacy-cdc-refresh"].logging_configuration).include_execution_data == false
    error_message = "execution data must stay out of the logs"
  }
}

run "rejects_definition_without_global_timeout" {
  command = plan
  variables {
    definitions = { x-machine = jsonencode({ StartAt = "A", States = { A = { Type = "Succeed" } } }) }
  }
  expect_failures = [var.definitions]
}

run "rejects_task_without_timeout" {
  command = plan
  variables {
    definitions = { x-machine = jsonencode({ StartAt = "A", TimeoutSeconds = 60, States = { A = { Type = "Task", Resource = "arn:aws:states:::ecs:runTask.sync", End = true } } }) }
  }
  expect_failures = [var.definitions]
}
