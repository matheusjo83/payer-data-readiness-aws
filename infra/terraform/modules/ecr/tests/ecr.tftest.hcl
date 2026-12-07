# Offline only (ADR 0009).
mock_provider "aws" {}

variables {
  name_prefix = "pdr-smoke-c1"
}

run "repository_controls" {
  command = plan

  assert {
    condition     = length(aws_ecr_repository.this) == 4
    error_message = "one repository per image family"
  }
  assert {
    condition = alltrue([for r in aws_ecr_repository.this :
    r.image_tag_mutability == "IMMUTABLE" && r.image_scanning_configuration[0].scan_on_push && r.force_delete])
    error_message = "repositories must be immutable, scanned on push and destroyable"
  }
  assert {
    condition     = alltrue([for p in aws_ecr_lifecycle_policy.this : length(jsondecode(p.policy).rules) == 2])
    error_message = "every repository needs the two expiry rules"
  }
}

run "rejects_bad_image_name" {
  command = plan
  variables { images = ["Pipeline_Image"] }
  expect_failures = [var.images]
}
