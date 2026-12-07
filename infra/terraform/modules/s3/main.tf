# Campaign buckets (item 0.2-05, ADR 0005, ADR 0006): input (versioned), lakehouse and evidence
# (versioned). Every bucket: public access blocked, bucket-owner-enforced ownership, SSE-S3
# (D-14), TLS-only policy, lifecycle expiry and multipart cleanup. Names come from bucket_prefix,
# so AWS appends a unique suffix and no account identifier appears in the name.

locals {
  buckets = {
    input     = { short = "in", versioned = true }
    lakehouse = { short = "lake", versioned = false }
    evidence  = { short = "ev", versioned = true }
  }
}

resource "aws_s3_bucket" "this" {
  for_each      = local.buckets
  bucket_prefix = "${var.name_prefix}-${each.value.short}-"
  force_destroy = var.force_destroy
  tags          = { Name = "${var.name_prefix}-${each.key}", "pdr:bucket" = each.key }

  # checkov:skip=CKV_AWS_18: access logging off in experiments; CloudTrail data events are the audit source when needed
  # checkov:skip=CKV_AWS_144: no cross-region replication for ephemeral experiment data
  # checkov:skip=CKV_AWS_145: SSE-S3 by decision D-14 (customer managed keys only in production-like projections)
  # checkov:skip=CKV2_AWS_62: no event notifications needed; Step Functions drives the pipeline
  # checkov:skip=CKV2_AWS_6: false positive, Checkov links only one for_each instance; public access block asserted for every bucket in tests/s3.tftest.hcl
  # checkov:skip=CKV2_AWS_61: false positive, Checkov links only one for_each instance; lifecycle rule asserted for every bucket in tests/s3.tftest.hcl
  # checkov:skip=CKV_AWS_21: the lakehouse bucket is rebuilt by every run; input and evidence are versioned (aws_s3_bucket_versioning)
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each                = aws_s3_bucket.this
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "this" {
  for_each = { for k, v in local.buckets : k => v if v.versioned }
  bucket   = aws_s3_bucket.this[each.key].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id

  rule {
    id     = "expire"
    status = "Enabled"
    filter {}
    expiration {
      days = var.expiration_days
    }
    noncurrent_version_expiration {
      noncurrent_days = 1
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

data "aws_iam_policy_document" "tls_only" {
  for_each = aws_s3_bucket.this

  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      each.value.arn,
      "${each.value.arn}/*",
    ]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "tls_only" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  policy   = data.aws_iam_policy_document.tls_only[each.key].json

  depends_on = [aws_s3_bucket_public_access_block.this]
}
