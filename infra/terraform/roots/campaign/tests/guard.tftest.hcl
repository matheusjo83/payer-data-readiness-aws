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

# A-70: the provider alias without default_tags (the default security group only).
mock_provider "aws" {
  alias = "untagged"
}

variables {
  account_id    = "111111111111"
  environment   = "smoke"
  experiment_id = "c1-smoke"
  deployment_id = "d-test-0001"
  release       = "v0.2.0"
  upstream      = "v3.5.0"
  owner         = "platform-lab"
  expires_at    = "2099-01-01T00:00:00Z" # replaced per run below
}

run "valid_plan" {
  command = plan
  variables { expires_at = timeadd(timestamp(), "6h") }

  assert {
    condition     = module.context.name_prefix == "pdr-smoke-c1-smoke"
    error_message = "unexpected name prefix"
  }
  assert {
    condition     = module.network.nat_enabled == false
    error_message = "campaigns run without NAT by default (D-13)"
  }
  assert {
    condition     = length(aws_default_security_group.locked.ingress) == 0 && length(aws_default_security_group.locked.egress) == 0
    error_message = "the VPC's default security group must have no rules"
  }
  assert {
    condition     = aws_default_security_group.locked.tags == null || length(aws_default_security_group.locked.tags) == 0
    error_message = "A-70: the default security group carries no tags (a post-creation CreateTags is not allowed)"
  }
  assert {
    condition     = length(module.alb.target_group_arn[*]) == 0
    error_message = "no load balancer in experiment campaigns"
  }
}

run "wrong_account_fails" {
  command = plan
  variables {
    account_id = "222222222222"
    expires_at = timeadd(timestamp(), "6h")
  }
  expect_failures = [terraform_data.account_guard]
}

run "other_region_refused" {
  command = plan
  variables {
    region     = "eu-west-1"
    expires_at = timeadd(timestamp(), "6h")
  }
  expect_failures = [var.region]
}

run "expiry_beyond_24_hours_fails" {
  command = plan
  variables { expires_at = timeadd(timestamp(), "25h") }
  expect_failures = [terraform_data.lifetime_guard]
}

run "expiry_in_the_past_fails" {
  command = plan
  variables { expires_at = "2026-01-02T00:00:00Z" }
  expect_failures = [terraform_data.lifetime_guard]
}

run "lifetime_above_24_refused" {
  command = plan
  variables {
    max_lifetime_hours = 48
    expires_at         = timeadd(timestamp(), "6h")
  }
  expect_failures = [var.max_lifetime_hours]
}
