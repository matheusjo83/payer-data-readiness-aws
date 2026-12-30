# Architecture decision records

One record per decision: context, decision, alternatives, consequences. Status **proposed** means
written for review and not yet accepted. ADRs 0001–0008 were accepted at the AWS v0.1.0
architecture review on 2026-12-07 (D-08 and D-09 in [05-approvals.md](../05-approvals.md)). A record
is never rewritten after acceptance: a changed decision gets a new record that supersedes it.

| ADR | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-primary-architecture.md) | Serverless hybrid (ECS Fargate, RDS, S3, Step Functions) as the primary architecture | accepted | 2026-12-07 |
| [0002](0002-upstream-pinning-and-release-gates.md) | Upstream consumed only as pinned releases; machine-readable release gates | accepted | 2026-12-07 |
| [0003](0003-orchestration-step-functions.md) | Step Functions and EventBridge Scheduler in place of Airflow, same semantics | accepted | 2026-12-07 |
| [0004](0004-network-egress-without-nat.md) | Experiment networking without a NAT gateway; inputs pre-staged | accepted | 2026-12-07 |
| [0005](0005-ducklake-on-aws.md) | DuckLake catalog on RDS; data path on S3 measured against task storage; Athena publication separate and later | accepted | 2026-12-07 |
| [0006](0006-encryption-and-secrets.md) | SSE-S3, AWS managed keys and RDS-managed secrets for experiments | accepted | 2026-12-07 |
| [0007](0007-infrastructure-as-code.md) | Terraform modules, S3 state with native locking, GitHub OIDC, tagging and naming | accepted | 2026-12-07 |
| [0008](0008-lifecycle-teardown-watchdog.md) | Automated lifecycle, evidence before destruction, independent watchdog | accepted | 2026-12-07 |
| [0009](0009-offline-policy-testing.md) | Offline policy tests with `terraform test` and mocks, not conftest on plan JSON (supersedes part of 0007) | accepted | 2026-12-07 |
| [0010](0010-github-oidc-trust-and-role-separation.md) | GitHub OIDC trust per environment and workflow, one IAM role per responsibility, shared guardrail denies (refines 0007) | accepted | 2026-12-11 |
| [0011](0011-candidate-identity.md) | Candidate identity: code at the pinned commit through its tag, authorization at a descendant with a records-only delta, build from the tag (refines B3) | accepted | 2026-12-13 |
| [0012](0012-eef-adoption.md) | Experimental Evidence Framework adopted: vendored kit 1.0.0 unchanged, the Evidence Collector as its AWS collection implementation, `pdr.cec/1.0` documents, conformance in CI | accepted | 2026-12-13 |
| [0013](0013-eef-kit-1.0.0-published.md) | The published EEF kit 1.0.0 (tag `eef-kit-v1.0.0`) replaces the pre-release snapshot; `eef.lock`; the AWS platform schema inside the provider package; conformance K1–K9 (supersedes part of 0012) | accepted | 2026-12-13 |
| [0014](0014-rc2-c1-corrections.md) | Corrections for candidate v0.8.0-rc.2 after the first C1 attempt: one version contract, inventory and IAM aligned (fail-closed kept), bounded registry scan wait, online pre-pin check, early-failure export | accepted (D-95) | 2026-12-13 |
| [0015](0015-tag-on-create-control-tags.md) | Control-tag guardrail that allows tagging at creation (compare request and resource tags per control key, deploy-only policy); destroy status from the observed state (C1 rc.2 cycle 1) | proposed | 2026-12-14 |
| [0016](0016-publication-barrier.md) | Fail-closed barrier before publication: records made in a private directory, a sanitized copy checked independently, a refusal that withholds the artifact and never stops a cleanup | accepted (D-117) | 2026-12-23 |
| [0017](0017-integration-and-operation-gates.md) | Two security decisions: a differential check for merging, the full gate for operation; the baseline grows only by the owner's review of the exact commit | accepted (D-126) | 2026-12-30 |
