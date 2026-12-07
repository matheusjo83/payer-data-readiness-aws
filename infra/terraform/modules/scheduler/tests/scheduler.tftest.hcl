# Offline only (ADR 0009).
mock_provider "aws" {}

variables {
  name_prefix = "pdr-smoke-c1"
  role_arn    = "arn:aws:iam::111111111111:role/pdr/scheduler"
  expires_at  = "2027-01-15T18:00:00Z"
  schedules = {
    "legacy-cdc-refresh" = { state_machine_arn = "arn:aws:states:us-east-1:111111111111:stateMachine:pdr-smoke-c1-legacy-cdc-refresh", expression = "rate(30 minutes)" }
    "cdc-slot-monitor"   = { state_machine_arn = "arn:aws:states:us-east-1:111111111111:stateMachine:pdr-smoke-c1-cdc-slot-monitor", expression = "rate(5 minutes)" }
  }
}

run "disabled_by_default_and_bounded" {
  command = plan

  assert {
    condition     = alltrue([for s in aws_scheduler_schedule.this : s.state == "DISABLED"])
    error_message = "schedules must be disabled unless the campaign enables them"
  }
  assert {
    condition     = alltrue([for s in aws_scheduler_schedule.this : s.end_date == "2027-01-15T18:00:00Z"])
    error_message = "every schedule must end at the deployment expiry"
  }
}

run "enabled_inside_a_campaign" {
  command = plan
  variables { enabled = true }

  assert {
    condition     = alltrue([for s in aws_scheduler_schedule.this : s.state == "ENABLED"])
    error_message = "enabled flag must enable the schedules"
  }
}

run "rejects_cron" {
  command = plan
  variables {
    schedules = { x = { state_machine_arn = "arn:aws:states:us-east-1:111111111111:stateMachine:x", expression = "cron(0 * * * ? *)" } }
  }
  expect_failures = [var.schedules]
}
