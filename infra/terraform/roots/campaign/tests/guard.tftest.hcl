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

# --- A-81: the persistent registry ---------------------------------------------------------------
# Placeholder account and digest; not real identifiers.

run "a81_persistent_registry_replaces_campaign_repositories" {
  command = plan
  variables {
    expires_at                = timeadd(timestamp(), "6h")
    require_persistent_images = true
    image_repository_arns     = { pipeline = "arn:aws:ecr:us-east-1:111111111111:repository/pdr-images/pipeline" }
    task_images               = { pipeline = "111111111111.dkr.ecr.us-east-1.amazonaws.com/pdr-images/pipeline@sha256:1111111111111111111111111111111111111111111111111111111111111111" }
  }

  assert {
    condition     = length(module.ecr) == 0
    error_message = "with the persistent registry the campaign creates no repository"
  }
  assert {
    condition     = length(terraform_data.image_guard) == 1
    error_message = "the digest guard runs when the persistent registry is required"
  }
}

run "a81_rejects_a_tag_reference" {
  command = plan
  variables {
    expires_at                = timeadd(timestamp(), "6h")
    require_persistent_images = true
    image_repository_arns     = { pipeline = "arn:aws:ecr:us-east-1:111111111111:repository/pdr-images/pipeline" }
    task_images               = { pipeline = "111111111111.dkr.ecr.us-east-1.amazonaws.com/pdr-images/pipeline:latest" }
  }
  expect_failures = [terraform_data.image_guard]
}

run "a81_rejects_an_image_outside_the_registry" {
  command = plan
  variables {
    expires_at                = timeadd(timestamp(), "6h")
    require_persistent_images = true
    image_repository_arns     = { pipeline = "arn:aws:ecr:us-east-1:111111111111:repository/pdr-images/pipeline" }
    task_images               = { pipeline = "111111111111.dkr.ecr.us-east-1.amazonaws.com/pdr-smoke-c1-smoke/pipeline@sha256:1111111111111111111111111111111111111111111111111111111111111111" }
  }
  expect_failures = [terraform_data.image_guard]
}

run "a81_requires_the_registry_arns" {
  command = plan
  variables {
    expires_at                = timeadd(timestamp(), "6h")
    require_persistent_images = true
    task_images               = { pipeline = "111111111111.dkr.ecr.us-east-1.amazonaws.com/pdr-images/pipeline@sha256:1111111111111111111111111111111111111111111111111111111111111111" }
  }
  expect_failures = [terraform_data.image_guard]
}

run "a81_rejects_a_repository_outside_pdr_images" {
  command = plan
  variables {
    expires_at            = timeadd(timestamp(), "6h")
    image_repository_arns = { pipeline = "arn:aws:ecr:us-east-1:111111111111:repository/pdr-smoke-c1-smoke/pipeline" }
  }
  expect_failures = [var.image_repository_arns]
}

# ADR 0014 D1: the campaign root plans with a candidate release, as the C1 deploy passes it.
run "candidate_release_plans" {
  command = plan
  variables {
    release    = "v0.8.0-rc.2"
    expires_at = timeadd(timestamp(), "6h")
  }
  assert {
    condition     = module.context.tags["pdr:release"] == "v0.8.0-rc.2"
    error_message = "the candidate release reaches the pdr:release tag"
  }
}
