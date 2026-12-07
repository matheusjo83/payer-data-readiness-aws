variables {
  environment   = "smoke"
  experiment_id = "c1-smoke"
  deployment_id = "d-20270115-01"
  release       = "v0.2.0"
  upstream      = "v3.5.0"
  expires_at    = "2027-01-15T18:00:00Z"
  owner         = "platform-lab"
}

run "names_and_tags" {
  command = plan

  assert {
    condition     = output.name_prefix == "pdr-smoke-c1-smoke"
    error_message = "unexpected name prefix"
  }
  assert {
    condition = alltrue([for k in ["pdr:project", "pdr:experiment-id", "pdr:deployment-id", "pdr:release",
    "pdr:upstream", "pdr:expires-at", "pdr:owner", "pdr:managed-by", "pdr:cost-center"] : contains(keys(output.tags), k)])
    error_message = "a required tag is missing (ADR 0007)"
  }
  assert {
    condition     = output.tags["pdr:managed-by"] == "terraform"
    error_message = "managed-by tag must be terraform"
  }
}

run "rejects_unknown_environment" {
  command = plan
  variables { environment = "prod" }
  expect_failures = [var.environment]
}

run "rejects_bad_experiment_id" {
  command = plan
  variables { experiment_id = "C1_Smoke" }
  expect_failures = [var.experiment_id]
}

run "rejects_bad_expiry" {
  command = plan
  variables { expires_at = "tomorrow" }
  expect_failures = [var.expires_at]
}

run "rejects_email_as_owner" {
  command = plan
  variables { owner = "someone@example.org" }
  expect_failures = [var.owner]
}
