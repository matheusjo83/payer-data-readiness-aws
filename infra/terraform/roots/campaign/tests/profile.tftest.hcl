# Plans the campaign root for a deployment profile with mocked providers (ADR 0009). Run once per
# profile by tools/terraform/check.sh with -var-file; deploy-time inputs are placeholders here.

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
  account_id          = "111111111111"
  experiment_id       = "profile-test"
  deployment_id       = "d-profile-test"
  release             = "v0.2.0"
  upstream            = "v3.5.0"
  owner               = "platform-lab"
  expires_at          = timeadd(timestamp(), "6h")
  alb_certificate_arn = "arn:aws:acm:us-east-1:111111111111:certificate/placeholder"
  alb_allowed_cidrs   = ["10.100.0.0/16"]
  task_images = {
    pipeline = "registry.example/pipeline@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    api      = "registry.example/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    utility  = "registry.example/utility@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    load     = "registry.example/load@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  }
}

run "profile_plans" {
  command = plan

  assert {
    condition     = length(module.ecs.task_definition_arns) == length(var.task_sizes)
    error_message = "every sized family gets a task definition when its image is supplied"
  }
  assert {
    condition     = var.environment == "ha" || (!var.enable_nat && !var.enable_alb && !var.db_multi_az && var.db_ephemeral)
    error_message = "experiment profiles run without NAT, ALB or Multi-AZ, with ephemeral databases (D-13)"
  }
}
