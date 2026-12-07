# ADR 0008 — Automated lifecycle, evidence before destruction, independent watchdog

Status: **accepted** (approved 2026-12-07, D-09 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.1.0 (designed), v0.4.0 (implemented locally)

## Decision

Lifecycle: **Preflight → Deploy → Smoke test → Benchmark → Evidence export → Destroy → Residual
audit → Reconcile**, one GitHub Actions workflow per campaign, deployment blocked by default.

- **Preflight:** release gate, approval of the GitHub environment, account and region, cost
  estimate within the authorized amount, input bucket contents verified, no other campaign active.
- **Evidence export** runs on success, failure, cancellation and timeout (`if: always()`); the
  package is downloaded and its SHA-256 sums verified **outside AWS** (GitHub artifact and the
  operator's workstation) before its bucket can be destroyed.
- **Destroy** runs after export whatever the earlier outcome; it is `terraform destroy` on the
  campaign state, followed by a tag-scoped sweep for what Terraform does not own (ECS tasks started
  by Step Functions, RDS automated backups, log groups created by services, ENIs left by Lambda).
- **Residual audit:** the Resource Groups Tagging API and per-service listings (ECS, EC2, ENIs,
  EIPs, NAT gateways, VPC endpoints, load balancers, RDS instances, snapshots and automated
  backups, EBS volumes and snapshots, ECR, S3, Logs, Scheduler, Step Functions, Lambda, SQS, SNS,
  Secrets Manager, KMS) filtered by `pdr:deployment-id`; the result is part of the evidence.
- **Reconcile:** after billing data arrives (up to 24–48 hours), by the cost allocation tag.
- **Independent watchdog:** an hourly EventBridge Scheduler → Lambda in the `guardrails` state.
  It acts only on resources whose `pdr:project` and `pdr:deployment-id` tags match an entry in its
  registry (written at deploy) **and** whose `pdr:expires-at` has passed; it stops tasks, deletes
  RDS instances without a final snapshot and their automated backups, NAT gateways, load balancers
  and EIPs (the hourly charges) and notifies SNS; the full cleanup is then `terraform destroy`.
  It never acts on an untagged resource or a resource outside the registry, and it stays deployed
  until the residual audit is clean.
- Mandatory waiting periods (none expected with ADR 0006: no customer managed keys; Secrets
  Manager deleted without recovery window) are listed in the audit if any appears.

## Consequences

Two independent cleanup paths (GitHub and AWS) cover a failed workflow and a lost GitHub run. The
watchdog's own permissions are the most sensitive: delete actions conditioned on the project tag
(`aws:ResourceTag/pdr:project`), tested with the IAM policy simulator in the smoke test.
