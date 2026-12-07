# Architecture decision records

One record per decision: context, decision, alternatives, consequences. Status **proposed** means
written for the architecture review of AWS v0.1.0; nothing is accepted until that review approves
it. A record is never rewritten after acceptance: a changed decision gets a new record that
supersedes it.

| ADR | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-primary-architecture.md) | Serverless hybrid (ECS Fargate, RDS, S3, Step Functions) as the primary architecture | accepted | 2026-12-07 |
| [0002](0002-upstream-pinning-and-release-gates.md) | Upstream consumed only as pinned releases; machine-readable release gates | proposed | 2026-12-07 |
| [0003](0003-orchestration-step-functions.md) | Step Functions and EventBridge Scheduler in place of Airflow, same semantics | proposed | 2026-12-07 |
| [0004](0004-network-egress-without-nat.md) | Experiment networking without a NAT gateway; inputs pre-staged | proposed | 2026-12-07 |
| [0005](0005-ducklake-on-aws.md) | DuckLake catalog on RDS; data path on S3 measured against task storage; Athena publication separate and later | proposed | 2026-12-07 |
| [0006](0006-encryption-and-secrets.md) | SSE-S3, AWS managed keys and RDS-managed secrets for experiments | proposed | 2026-12-07 |
| [0007](0007-infrastructure-as-code.md) | Terraform modules, S3 state with native locking, GitHub OIDC, tagging and naming | proposed | 2026-12-07 |
| [0008](0008-lifecycle-teardown-watchdog.md) | Automated lifecycle, evidence before destruction, independent watchdog | proposed | 2026-12-07 |
