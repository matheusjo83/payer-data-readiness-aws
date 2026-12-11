# Persistent guardrails (item 0.2-12, ADR 0007, ADR 0008): Terraform state bucket, monthly budget
# with the D-05 alerts, alert topic, and the independent watchdog (stub until v0.4.0; its
# schedule is disabled until then). Subscriptions to the topic (email addresses) are added
# outside the repository so no personal data is committed.

locals {
  name = "pdr-guardrails"
}

# --- Terraform state (ADR 0007: S3 native locking, versioned, encrypted, kept) ---------------

resource "aws_s3_bucket" "state" {
  bucket_prefix = "pdr-tfstate-"
  force_destroy = false

  # checkov:skip=CKV_AWS_18: access logging off; the bucket holds only Terraform state, CloudTrail is the audit source
  # checkov:skip=CKV_AWS_144: no cross-region replication for experiment state
  # checkov:skip=CKV_AWS_145: SSE-S3 by decision D-14
  # checkov:skip=CKV2_AWS_62: no event notifications needed
  # checkov:skip=CKV2_AWS_6: public access block is aws_s3_bucket_public_access_block.state (asserted in tests)
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    id     = "old-state-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
      }],
      # W4: the lease protocol's integrity for every principal, break-glass and administrators
      # included (role policies bind only the roles they are attached to). Lease writes must be
      # conditional, If-Match never "*", If-None-Match only "*"; no lease is deleted and no
      # version removed (a removed current version would bring an older lease back).
      # Shared with tests/test_lease_write_policy.py, which evaluates these statements.
      jsondecode(templatefile("${path.module}/lease-protection.json.tftpl", { leases = "${aws_s3_bucket.state.arn}/leases/*" }))
    )
  })
  depends_on = [aws_s3_bucket_public_access_block.state]
}

# --- Budget and alerts (D-05) ----------------------------------------------------------------

resource "aws_sns_topic" "alerts" {
  name              = "${local.name}-alerts"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "BudgetsPublish"
      Effect    = "Allow"
      Principal = { Service = "budgets.amazonaws.com" }
      Action    = "SNS:Publish"
      Resource  = aws_sns_topic.alerts.arn
      Condition = { StringEquals = { "aws:SourceAccount" = var.account_id } }
    }]
  })
}

resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = var.alert_thresholds_usd
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.value
      threshold_type            = "ABSOLUTE_VALUE"
      notification_type         = "ACTUAL"
      subscriber_sns_topic_arns = [aws_sns_topic.alerts.arn]
    }
  }

  # Forecast at the preventive-shutdown level (D-05).
  notification {
    comparison_operator       = "GREATER_THAN"
    threshold                 = 35
    threshold_type            = "ABSOLUTE_VALUE"
    notification_type         = "FORECASTED"
    subscriber_sns_topic_arns = [aws_sns_topic.alerts.arn]
  }
}

# --- Watchdog (ADR 0008, D-42) -------------------------------------------------------------------
# Code: lifecycle/pdr_lifecycle (v0.4.0). The registry object follows D-62.
# The schedule defaults to disabled while the live campaign controller is prepared.

data "archive_file" "watchdog" {
  type        = "zip"
  source_dir  = "${path.module}/../../../../lifecycle"
  excludes    = ["pdr_lifecycle/fake.py", "pdr_lifecycle/__pycache__", "pdr_lifecycle/__pycache__/*"]
  output_path = "${path.root}/.build/watchdog.zip"
}

resource "aws_cloudwatch_log_group" "watchdog" {
  name              = "/aws/lambda/pdr-watchdog"
  retention_in_days = 30

  # checkov:skip=CKV_AWS_158: AWS managed encryption by decision D-14
  # checkov:skip=CKV_AWS_338: 30-day retention; watchdog actions are also recorded as evidence
}

resource "aws_lambda_function" "watchdog" {
  function_name                  = "pdr-watchdog"
  role                           = var.watchdog_role_arn
  runtime                        = "python3.12"
  handler                        = "pdr_lifecycle.watchdog.handler"
  architectures                  = ["arm64"]
  memory_size                    = 256
  timeout                        = 120
  reserved_concurrent_executions = var.watchdog_reserved_concurrency
  filename                       = data.archive_file.watchdog.output_path
  source_code_hash               = data.archive_file.watchdog.output_base64sha256

  environment {
    variables = {
      PDR_REGISTRY_URI = "s3://${aws_s3_bucket.state.id}/registry/deployments.json"
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.watchdog.name
  }

  # checkov:skip=CKV_AWS_117: the watchdog calls AWS APIs only; no VPC needed
  # checkov:skip=CKV_AWS_116: hourly scheduled run; a failed run is retried by the next one, no DLQ needed
  # checkov:skip=CKV_AWS_173: registry URI is configuration; use AWS-managed encryption per D-14
  # checkov:skip=CKV_AWS_272: code signing not used for a single in-repository function
  # checkov:skip=CKV_AWS_50: X-Ray off (cost)
  # checkov:skip=CKV_AWS_115: reservation is optional (var.watchdog_reserved_concurrency); an account quota of 10 cannot reserve any (D-75)
}

resource "aws_iam_role" "watchdog_scheduler" {
  name = "pdr-watchdog-scheduler"
  path = "/pdr/"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = var.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "watchdog_scheduler" {
  name = "pdr-watchdog-scheduler-policy"
  role = aws_iam_role.watchdog_scheduler.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Sid = "InvokeWatchdog", Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = [aws_lambda_function.watchdog.arn] }]
  })
}

resource "aws_scheduler_schedule" "watchdog" {
  name                = "pdr-watchdog-hourly"
  schedule_expression = "rate(1 hour)"
  state               = var.watchdog_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.watchdog.arn
    role_arn = aws_iam_role.watchdog_scheduler.arn
  }

  # checkov:skip=CKV_AWS_297: AWS owned key by decision D-14
}
