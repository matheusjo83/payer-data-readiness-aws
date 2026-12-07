# Offline only (ADR 0009).
mock_provider "aws" {
  override_during = plan
}

variables {
  name_prefix = "pdr-benchmark-c2-benchmark"
}

run "bucket_controls" {
  command = plan

  assert {
    condition     = toset(keys(aws_s3_bucket.this)) == toset(["input", "lakehouse", "evidence"])
    error_message = "expected exactly the input, lakehouse and evidence buckets"
  }
  assert {
    condition     = alltrue([for b in aws_s3_bucket.this : length(b.bucket_prefix) <= 37])
    error_message = "bucket_prefix longer than the 37 characters S3 allows"
  }
  assert {
    condition = alltrue([for p in aws_s3_bucket_public_access_block.this :
    p.block_public_acls && p.block_public_policy && p.ignore_public_acls && p.restrict_public_buckets])
    error_message = "every bucket must block all public access"
  }
  assert {
    condition = alltrue([for e in aws_s3_bucket_server_side_encryption_configuration.this :
    one(e.rule).apply_server_side_encryption_by_default[0].sse_algorithm == "AES256"])
    error_message = "every bucket must use SSE-S3 (D-14)"
  }
  assert {
    condition     = toset(keys(aws_s3_bucket_versioning.this)) == toset(["input", "evidence"])
    error_message = "input and evidence must be versioned"
  }
  assert {
    condition     = alltrue([for o in aws_s3_bucket_ownership_controls.this : o.rule[0].object_ownership == "BucketOwnerEnforced"])
    error_message = "ACLs must be disabled"
  }
  assert {
    condition     = length(aws_s3_bucket_lifecycle_configuration.this) == 3
    error_message = "every bucket needs a lifecycle rule"
  }
  assert {
    condition     = alltrue([for b in aws_s3_bucket.this : b.force_destroy])
    error_message = "experiment buckets must be destroyable"
  }
}

run "tls_only_policy" {
  command = plan

  assert {
    condition = alltrue([for k, d in data.aws_iam_policy_document.tls_only :
    one(d.statement).effect == "Deny" && one(one(d.statement).condition).values == tolist(["false"])])
    error_message = "every bucket policy must deny non-TLS requests"
  }
}

run "rejects_long_prefix" {
  command = plan
  variables { name_prefix = "pdr-benchmark-a-very-long-experiment" }
  expect_failures = [var.name_prefix]
}
