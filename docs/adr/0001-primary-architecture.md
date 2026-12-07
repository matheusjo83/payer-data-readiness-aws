# ADR 0001 — Serverless hybrid as the primary architecture

Status: **accepted** (approved 2026-12-07, D-08 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.1.0

## Context

The AWS implementation must preserve the upstream v3.5.0 semantics and evidence standards, run
ephemerally within USD 50 per campaign and 24 hours, and demonstrate a cloud-native healthcare
data architecture portable to Azure and GCP. Four alternatives were compared in
[01-architecture-alternatives.md](../01-architecture-alternatives.md), with a weighted matrix in the
[assessment](../00-upstream-assessment.md#7-architecture-decision-matrix-summary) and priced
benchmark campaigns in the [cost estimate](../02-cost-estimate.md).

## Decision

Alternative **B**: the pipeline as ECS Fargate tasks (x86 by default, arm64 measured in v0.9.0),
both Postgres databases on RDS PostgreSQL 16 in private subnets, Parquet on S3 (ADR 0005), Step
Functions with EventBridge Scheduler for orchestration (ADR 0003), the API stack as one
multi-container ECS task reachable only inside the VPC. Compute is pinned to the database's
Availability Zone in experiment profiles.

The benchmark includes a **sidecar control**: 1x runs with both databases as containers in the
task, to measure the effect of RDS separately from the effect of Fargate.

## Alternatives

- **A. EC2 with Docker Compose.** Cheapest (USD 3.65 against 10.48 per benchmark campaign) and most
  faithful; rejected as the primary design because it demonstrates a VM rather than managed,
  per-task, ephemeral infrastructure. Its topology survives as the sidecar control.
- **C. Extended managed services.** Over the benchmark allocation (USD 16.40); its full form
  (Iceberg, dbt-athena, MWAA) changes the engine under the tests.
- **D. High availability.** USD 22.68 per benchmark; the upstream API state (in-memory export jobs
  and SMART keys) does not survive two tasks behind a load balancer.

## Consequences

- Adapters are needed where the upstream harness calls Docker or needs a Postgres superuser.
- RDS dominates the campaign cost; the infrastructure window is the main cost lever.
- Two facts decide feasibility and are unverified until the smoke test: wal2json logical decoding
  on RDS PostgreSQL 16, and the slot drill under RDS privileges (risks R-01, R-02).
