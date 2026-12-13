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
  # Placeholder default VPC (D1): not a real identifier.
  override_data {
    target = data.aws_vpcs.default
    values = { ids = ["vpc-0123456789abcdef0"] }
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

  assert {
    condition     = contains(one([for st in jsondecode(module.iam.guardrail_policy_json).Statement : st if st.Sid == "DenyDefaultVpc"]).Resource, "arn:aws:ec2:us-east-1:111111111111:vpc/vpc-0123456789abcdef0")
    error_message = "D1: the default VPC read at plan time is denied to every GitHub role"
  }
}

run "wrong_account_fails" {
  command = plan
  variables { account_id = "222222222222" }
  expect_failures = [terraform_data.account_guard]
}

# D-73 proposed: the hand-made OIDC provider is adopted by import, never recreated. The import
# block is inert by default and resolves to the module's provider address when enabled (mocked).
run "oidc_provider_import_is_off_by_default" {
  command = plan

  assert {
    condition     = var.import_existing_oidc_provider == false
    error_message = "importing the existing OIDC provider must be an explicit, reviewed choice"
  }
}

run "oidc_provider_import_plans_offline" {
  command = plan
  variables { import_existing_oidc_provider = true }

  override_resource {
    target = module.iam.aws_iam_openid_connect_provider.github
    values = { arn = "arn:aws:iam::111111111111:oidc-provider/token.actions.githubusercontent.com" }
  }

  assert {
    condition     = module.iam.oidc_provider_arn == "arn:aws:iam::111111111111:oidc-provider/token.actions.githubusercontent.com"
    error_message = "the imported provider keeps the module's address and the account's provider ARN"
  }
}

run "a81_registry_in_the_guardrails_stack" {
  command = plan

  assert {
    condition     = keys(module.image_registry.repository_arns) == ["pipeline"]
    error_message = "A-81: the persistent registry holds the pipeline image for C1 and C2"
  }
  assert {
    condition     = length(module.iam.guardrail_policy_json) <= 6144
    error_message = "the shared denies, with the default-VPC statements and the A-81 registry denies, fit the managed policy limit"
  }
}

# ADR 0014: the service-linked roles a campaign needs are created by this root (the owner's apply),
# never by a GitHub role.
run "adr0014_service_linked_roles" {
  command = plan

  assert {
    condition     = toset([for r in aws_iam_service_linked_role.this : r.aws_service_name]) == toset(["ecs.amazonaws.com", "rds.amazonaws.com"])
    error_message = "the ECS and RDS service-linked roles are managed by the guardrails root"
  }
}

run "adr0014_service_linked_roles_limited_to_used_services" {
  command = plan
  variables { service_linked_roles = ["lambda.amazonaws.com"] }
  expect_failures = [var.service_linked_roles]
}
