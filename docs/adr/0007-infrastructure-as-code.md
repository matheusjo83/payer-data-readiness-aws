# ADR 0007 — Terraform modules, S3 state with native locking, GitHub OIDC, tagging and naming

Status: **accepted** (approved 2026-12-07, D-09 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.1.0 (designed), v0.2.0 (implemented)

## Decision

- Terraform (version pinned in `.terraform-version`, AWS provider pinned in the lock file), one
  module per concern: network, security groups, IAM, S3, ECR, ECS, RDS, observability, Step
  Functions, EventBridge, optional ALB, budget and guardrails.
- Two roots: `guardrails` (persistent between campaigns: state bucket, OIDC role, budget, SNS
  topic, watchdog) and `campaign` (everything ephemeral), with separate state files.
- State in S3 with native lock files (`use_lockfile`), no DynamoDB table; the state bucket is
  versioned and encrypted.
- Account and region validated: `allowed_account_ids` in the provider and a precondition on
  `data.aws_region`; the account ID is an input, never committed.
- Naming: `pdr-<env>-<experiment id>-<component>`. Tags on every resource (provider
  `default_tags`): `pdr:project`, `pdr:experiment-id`, `pdr:deployment-id`, `pdr:release`,
  `pdr:upstream`, `pdr:expires-at`, `pdr:owner`, `pdr:managed-by=terraform`, `pdr:cost-center`.
- Deployment profiles as variable files: `local` (no AWS provider resources: plan-only mocks),
  `smoke`, `standard`, `benchmark`, `ha` (optional).
- GitHub Actions assumes a role through OIDC, restricted by `sub` to this repository and to a
  protected environment; no access keys anywhere.
  (Refinement proposed in [ADR 0010](0010-github-oidc-trust-and-role-separation.md), D-73: one role per
  responsibility, immutable subject and workflow binding.)
- Validation without AWS: `terraform fmt -check`, `validate`, `terraform test` with
  `mock_provider`, tflint, Checkov or Trivy config scanning, and policy tests (OPA/conftest) on a
  plan produced with mocked providers.

## Consequences

Some behaviors cannot be validated offline (IAM evaluation, service quotas, eventual consistency);
they are listed in the v0.2.0 release notes and verified in the smoke test.
