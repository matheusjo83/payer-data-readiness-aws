# Offline only (ADR 0009). The archive provider runs locally (it zips the stub).
mock_provider "aws" {}

variables {
  account_id        = "111111111111"
  watchdog_role_arn = "arn:aws:iam::111111111111:role/pdr/pdr-watchdog"
}

run "budget_matches_d05" {
  command = plan

  assert {
    condition     = aws_budgets_budget.monthly.limit_amount == "50" && aws_budgets_budget.monthly.limit_unit == "USD"
    error_message = "monthly budget must be USD 50"
  }
  assert {
    condition     = toset([for n in aws_budgets_budget.monthly.notification : n.threshold if n.notification_type == "ACTUAL"]) == toset([5, 10, 20, 35])
    error_message = "actual-spend alerts at 5/10/20/35 (D-05)"
  }
  assert {
    condition     = anytrue([for n in aws_budgets_budget.monthly.notification : n.notification_type == "FORECASTED" && n.threshold == 35])
    error_message = "forecast alert at the preventive-shutdown level"
  }
}

run "state_bucket_kept_and_protected" {
  command = plan

  assert {
    condition     = aws_s3_bucket.state.force_destroy == false
    error_message = "the state bucket must never be emptied by destroy"
  }
  assert {
    condition     = aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled"
    error_message = "state must be versioned"
  }
  assert {
    condition     = aws_s3_bucket_public_access_block.state.block_public_policy && aws_s3_bucket_public_access_block.state.restrict_public_buckets
    error_message = "state bucket must block public access"
  }
}

run "watchdog_inert_and_dry_run" {
  command = plan

  assert {
    condition     = aws_scheduler_schedule.watchdog.state == "DISABLED"
    error_message = "the watchdog schedule stays disabled until its registry and the role's access to it are decided"
  }
  assert {
    condition     = aws_lambda_function.watchdog.handler == "pdr_lifecycle.watchdog.handler"
    error_message = "the watchdog runs the lifecycle package's code (D-42)"
  }
  assert {
    condition     = length(aws_lambda_function.watchdog.environment) == 0
    error_message = "no environment: PDR_WATCHDOG_MODE is never set, so the watchdog is a dry run"
  }
  assert {
    condition     = aws_lambda_function.watchdog.reserved_concurrent_executions == 1
    error_message = "one watchdog at a time"
  }
}

run "rejects_budget_above_cap" {
  command = plan
  variables { monthly_limit_usd = 100 }
  expect_failures = [var.monthly_limit_usd]
}
