# Offline only (ADR 0009).
mock_provider "aws" {}

variables {
  name_prefix = "pdr-smoke-c1"
}

run "log_groups" {
  command = plan

  assert {
    condition     = alltrue([for g in aws_cloudwatch_log_group.this : g.retention_in_days == 1 && startswith(g.name, "/pdr/pdr-smoke-c1/")])
    error_message = "every log group needs the short retention and the /pdr/<prefix>/ path (IAM policies rely on it)"
  }
  assert {
    condition     = aws_sns_topic.alerts.kms_master_key_id == "alias/aws/sns"
    error_message = "the alert topic must be encrypted"
  }
}

run "rejects_unbounded_retention" {
  command = plan
  variables { retention_days = 0 }
  expect_failures = [var.retention_days]
}
