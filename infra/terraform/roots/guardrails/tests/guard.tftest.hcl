# Offline only (ADR 0009): the AWS provider is mocked; no credentials, no network calls.

mock_provider "aws" {
  override_data {
    target = data.aws_caller_identity.current
    values = { account_id = "111111111111" }
  }
  override_data {
    target = data.aws_region.current
    values = { region = "us-east-1" }
  }
}

variables {
  account_id = "111111111111"
  release    = "v0.2.0"
  upstream   = "v3.5.0"
  owner      = "platform-lab"
}

run "valid_plan" {
  command = plan
}

run "wrong_account_fails" {
  command = plan
  variables { account_id = "222222222222" }
  expect_failures = [terraform_data.account_guard]
}
