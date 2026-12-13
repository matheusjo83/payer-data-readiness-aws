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

# ADR 0014 D1: the context module accepts what tools/release/versions.json accepts (the C1 attempt
# of 2026-12-13 stopped here on v0.8.0-rc.1).
run "accepts_candidate_release" {
  command = plan
  variables { release = "v0.8.0-rc.1" }
  assert {
    condition     = output.tags["pdr:release"] == "v0.8.0-rc.1"
    error_message = "a candidate release is tagged as given"
  }
}

run "accepts_multi_digit_candidate" {
  command = plan
  variables { release = "v10.20.30-rc.12" }
  assert {
    condition     = output.tags["pdr:release"] == "v10.20.30-rc.12"
    error_message = "multi-digit parts are accepted"
  }
}

run "rejects_rc_zero" {
  command = plan
  variables { release = "v0.8.0-rc.0" }
  expect_failures = [var.release]
}

run "rejects_other_prerelease" {
  command = plan
  variables { release = "v0.8.0-beta.1" }
  expect_failures = [var.release]
}

run "rejects_missing_v" {
  command = plan
  variables { release = "0.8.0" }
  expect_failures = [var.release]
}

run "rejects_trailing_newline" {
  command = plan
  variables { release = "v0.8.0\n" }
  expect_failures = [var.release]
}

run "rejects_leading_zero_rc" {
  command = plan
  variables { release = "v0.8.0-rc.01" }
  expect_failures = [var.release]
}
