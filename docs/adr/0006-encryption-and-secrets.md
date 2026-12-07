# ADR 0006 — SSE-S3, AWS managed keys and RDS-managed secrets for experiments

Status: **accepted** (approved 2026-12-07, D-09 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.1.0

## Context

Encryption at rest and in transit is required; the data is synthetic. Customer managed KMS keys
cost USD 1 per month each and cannot be deleted immediately (a 7 to 30 day waiting period), which
conflicts with a teardown that leaves nothing behind. SSE-KMS on S3 adds a KMS request per object
operation unless bucket keys are used.

## Decision (experiment profiles)

- S3: SSE-S3 (AES-256), Block Public Access on every bucket, bucket policy
  denying non-TLS requests, versioning on the input and evidence buckets only.
- RDS: storage encrypted with the AWS managed key; `rds.force_ssl=1`; master credentials managed
  by RDS in Secrets Manager (`manage_master_user_password`), read by tasks through the task
  execution role.
- Application secrets (upstream uses fixed local passwords and an in-memory signing key) come
  from Secrets Manager; the SMART server's key handling is **not** redesigned (upstream item 10.1).
- Logs: CloudWatch Logs default encryption; sanitized before export.
- M2–M4 projections use customer managed keys.

## Consequences

No KMS key is left in pending deletion after teardown. Secrets Manager secrets are deleted with
`force_delete_without_recovery` (no recovery window), recorded in the cleanup audit.
