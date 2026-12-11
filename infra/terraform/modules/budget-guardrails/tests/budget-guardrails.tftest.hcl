# Offline only (ADR 0009). The archive provider packages the watchdog locally.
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

  override_resource {
    target          = aws_s3_bucket.state
    override_during = plan
    values          = { id = "pdr-tfstate-test" }
  }

  assert {
    condition     = aws_scheduler_schedule.watchdog.state == "DISABLED"
    error_message = "the watchdog schedule stays disabled by default"
  }
  assert {
    condition     = aws_lambda_function.watchdog.handler == "pdr_lifecycle.watchdog.handler"
    error_message = "the watchdog runs the lifecycle package's code (D-42)"
  }
  assert {
    condition     = aws_lambda_function.watchdog.environment[0].variables == tomap({ PDR_REGISTRY_URI = "s3://pdr-tfstate-test/registry/deployments.json" })
    error_message = "the watchdog reads the D-62 registry in the state bucket and defaults to dry-run"
  }
  assert {
    condition     = aws_lambda_function.watchdog.reserved_concurrent_executions == null || aws_lambda_function.watchdog.reserved_concurrent_executions == -1
    error_message = "no reservation by default: a quota of 10 cannot reserve any (D-75)"
  }
}

run "watchdog_reservation_when_quota_allows" {
  command = plan
  variables { watchdog_reserved_concurrency = 1 }
  assert {
    condition     = aws_lambda_function.watchdog.reserved_concurrent_executions == 1
    error_message = "one watchdog at a time once the account quota allows a reservation"
  }
}

run "watchdog_reservation_above_one_refused" {
  command = plan
  variables { watchdog_reserved_concurrency = 2 }
  expect_failures = [var.watchdog_reserved_concurrency]
}

run "rejects_budget_above_cap" {
  command = plan
  variables { monthly_limit_usd = 100 }
  expect_failures = [var.monthly_limit_usd]
}

run "w4_lease_protection_for_every_principal" {
  command = plan

  override_resource {
    target          = aws_s3_bucket.state
    override_during = plan
    values          = { id = "pdr-tfstate-test", arn = "arn:aws:s3:::pdr-tfstate-test" }
  }

  assert {
    condition = one([for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement : s if s.Sid == "DenyUnconditionalLeaseWrites"]) == {
      Sid      = "DenyUnconditionalLeaseWrites", Effect = "Deny", Principal = "*", Action = "s3:PutObject",
      Resource = "arn:aws:s3:::pdr-tfstate-test/leases/*", Condition = { Null = { "s3:if-match" = "true", "s3:if-none-match" = "true" } }
    }
    error_message = "W4: a lease write with neither conditional header is denied to every principal"
  }
  assert {
    condition     = one([for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement : s if s.Sid == "DenyWildcardLeaseOverwrite"]).Condition == { StringEquals = { "s3:if-match" = "*" } }
    error_message = "W4: If-Match: * (overwrite whatever is there) is denied on leases"
  }
  assert {
    condition = one([for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement : s if s.Sid == "DenyLeaseCreateExceptIfAbsent"]).Condition == {
      Null = { "s3:if-none-match" = "false" }, StringNotEquals = { "s3:if-none-match" = "*" }
    }
    error_message = "W4: If-None-Match is accepted only as *, create-if-absent"
  }
  assert {
    condition = one([for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement : s if s.Sid == "DenyLeaseDeletion"]).Action == ["s3:DeleteObject", "s3:DeleteObjectVersion"] && one(
    [for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement : s if s.Sid == "DenyLeaseDeletion"]).Principal == "*"
    error_message = "W4: no principal deletes a lease or removes one of its versions"
  }
  assert {
    condition     = alltrue([for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement : s.Effect == "Deny"])
    error_message = "the state bucket policy only denies; it grants nothing"
  }
  assert {
    condition     = length([for s in jsondecode(aws_s3_bucket_policy.state.policy).Statement : s if s.Sid == "DenyInsecureTransport"]) == 1
    error_message = "the TLS-only statement is kept"
  }
}
