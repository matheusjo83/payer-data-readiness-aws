# Assumptions and decisions requiring approval

Status: AWS v0.1.0 review, 2026-12-07. Each item is either **decided** (by the version-gated plan
or another explicit instruction, with its source) or **open** (a proposal waiting for a decision).
Nothing open is acted on.

## Decided

| ID | Decision | Source |
|---|---|---|
| D-01 | Upstream baseline **v3.5.0** (`fb4d005`); upstream `main` never consumed | Version-gated plan §1 |
| D-02 | Authorized now: AWS v0.1.0–v0.4.0 only; **USD 0.00** AWS spend; no `terraform apply`, no AWS resources, no paid API calls | Plan §2 |
| D-03 | Releases v0.5.0–v1.0.0 blocked by their upstream releases and approvals | Plan §7–12 |
| D-04 | Planning allocations for the first cycle: smoke 3, benchmark 12, optimization 10, reliability and load 10, contingency 15 (USD 50) | Plan §13 |
| D-05 | Region us-east-1; campaign cap USD 50; infrastructure lifetime ≤ 24 hours; budget alerts at 5/10/20/35; suspend optional work at 20; preventive shutdown at an estimated 35 | First brief §4 |
| D-06 | No promotional credits assumed; free tier never assumed | Both briefs |
| D-07 | Upstream repository not modified | Both briefs |
| D-08 | **Primary architecture B** (serverless hybrid: ECS Fargate, RDS PostgreSQL, S3, Step Functions), ADR 0001 accepted | Approved by Matheus Julio de Oliveira, 2026-12-07 (former A-01) |

## Open: architecture review (needed to close v0.1.0)

| ID | Proposal | Alternatives | Recommendation | Reference |
|---|---|---|---|---|
| A-02 | Accept ADRs 0002–0008 as written, or with changes | — | Accept | `docs/adr/` |
| A-03 | Use a **dedicated AWS account** for experiments (no unrelated resources at all, the strongest guard for the cleanup) | Existing account with tag scoping only | Dedicated account | R-09 |
| A-04 | Benchmark database class **db.m7g.large** (non-burstable) instead of t4g | t4g.medium (cheaper, CPU-credit variance) | m7g.large | R-20, 02-cost-estimate.md |
| A-05 | Lakehouse data path **S3**, with a 1x task-storage comparison | Task storage only | S3 + comparison | ADR 0005 |
| A-06 | Experiment networking **without NAT**: tasks in a public subnet with no inbound rule | Private subnets + NAT or endpoints (adds about USD 1–2 per campaign) | Without NAT | ADR 0004, R-16 |
| A-07 | **SSE-S3** and AWS managed keys in experiments; CMKs only in production-like projections | SSE-KMS with CMK | SSE-S3 | ADR 0006 |
| A-08 | Authorization amounts are **gross USD before taxes**; the account owner confirms the billing currency and tax treatment before v0.8.0 | Net amounts including taxes | Confirm with the account owner | R-21 |
| A-09 | Upstream quality history, archive and dashboard stay in GitHub; AWS runs emit snapshots and evidence in the same format | Move them to AWS | Stay in GitHub | Assessment §6 |
| A-10 | The AWS repository's visibility (public or private) and license (upstream is MIT) | — | Public, MIT, if the evidence policy below is accepted | R-14 |
| A-11 | Evidence publication policy: no account IDs, ARNs with account IDs, endpoints, credentials; reviewed before any publication | — | Accept | 08-security-requirements.md |
| A-12 | Where the GitHub repository `payer-data-readiness-aws` is created (it exists only locally now) and whether GitHub-hosted runners are used for CI | Local only | Create under the upstream owner, when approved | — |

## Open: later decisions (not needed for v0.1.0)

| ID | Decision | Needed by |
|---|---|---|
| L-01 | Re-pricing of the benchmark from the released upstream evidence, and approval of any difference above USD 12 | v0.7.0 |
| L-02 | Explicit authorization of each cloud campaign (amount, window, account) | v0.8.0 |
| L-03 | DuckDB memory/thread variants and optional 100x scale (both outside the USD 50 plan) | v0.9.0 |
| L-04 | Athena publication of gold tables (ADR 0005, optional) | v0.9.0 |
| L-05 | High-availability experiment (alternative D) | v0.9.0 |
