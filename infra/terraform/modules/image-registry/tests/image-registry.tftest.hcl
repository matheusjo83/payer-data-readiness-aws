# Offline only (ADR 0009). A-81 conditions as assertions.
mock_provider "aws" {}

run "registry_controls" {
  command = plan

  assert {
    condition     = keys(aws_ecr_repository.this) == ["pipeline"]
    error_message = "C1 and C2 publish only the pipeline image (A-81, A-79)"
  }
  assert {
    condition     = alltrue([for r in aws_ecr_repository.this : r.name == "pdr-images/pipeline"])
    error_message = "the persistent registry is named pdr-images"
  }
  assert {
    condition = alltrue([for r in aws_ecr_repository.this :
    r.image_tag_mutability == "IMMUTABLE" && r.image_scanning_configuration[0].scan_on_push && !r.force_delete])
    error_message = "immutable tags, mandatory scan on push, never deleted with images inside"
  }
  assert {
    condition     = alltrue([for r in aws_ecr_repository.this : r.tags["pdr:lifecycle"] == "permanent"])
    error_message = "pdr:lifecycle = permanent: the cleanup and every campaign role are denied its removal (D2)"
  }
  assert {
    condition     = alltrue([for r in aws_ecr_repository.this : r.encryption_configuration[0].encryption_type == "AES256"])
    error_message = "encryption at rest (D-14)"
  }
  assert {
    condition = alltrue([for p in aws_ecr_lifecycle_policy.this :
      length(jsondecode(p.policy).rules) == 3 &&
      jsondecode(p.policy).rules[1].selection.countNumber == 2 &&
    jsondecode(p.policy).rules[1].selection.tagPrefixList == ["v"]])
    error_message = "controlled retention: untagged 1 day, the 2 newest releases, candidates 14 days"
  }
}

run "k6_is_never_in_the_registry" {
  command = plan
  variables { images = ["pipeline", "k6"] }
  expect_failures = [var.images]
}

run "retention_bounded" {
  command = plan
  variables { keep_releases = 50 }
  expect_failures = [var.keep_releases]
}
