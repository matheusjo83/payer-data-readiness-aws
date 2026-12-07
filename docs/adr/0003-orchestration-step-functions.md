# ADR 0003 — Step Functions and EventBridge Scheduler in place of Airflow

Status: **accepted** (approved 2026-12-07, D-09 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.1.0 (designed), v0.3.0 (definitions)

## Context

Upstream v3.5.0 orchestrates with Airflow 3 (`airflow/dags/payer_lakehouse.py`): `legacy_cdc_refresh`
every 30 minutes (`cdc_sync` → `dbt_build`), `lakehouse_full_refresh` on demand (`cdc_sync` →
`load_fhir` → `load_pbm` → `load_terminology` → `views_check` → `dbt_build` → `dbt_coverage`),
`cdc_slot_monitor` every 5 minutes (`slot_check`). Each task retries twice except `slot_check`;
`dbt_build` runs in a one-slot pool because two concurrent builds would conflict in DuckLake. Airflow
only orchestrates: tasks call the same scripts as `make`. MWAA has an always-on hourly charge.

## Decision

- One Step Functions Standard state machine per DAG; each task is an ECS `RunTask` (`.sync`) of
  the pipeline image with the same command; `Retry` with `MaxAttempts: 2` except for the slot check.
- Schedules by EventBridge Scheduler (30 minutes, 5 minutes), disabled by default and enabled only
  inside a campaign.
- The slot check is a Lambda in the VPC (it reads only Postgres, so a stuck lakehouse cannot delay
  the alert, as upstream).
- The single-writer rule for `dbt_build` is enforced by a Postgres advisory lock on the DuckLake
  catalog taken by the task's entry point (no new service); a build that cannot take it fails and
  is retried, as an Airflow task waiting for its pool slot would eventually run.
- Every task and execution has a timeout.
- A local harness runs the state machine definitions against the local Compose stack (Step
  Functions Local or an equivalent interpreter of the same JSON) so the order, retries and lock
  are tested without AWS.

## Alternatives

MWAA (always-on cost, ADR not justified for three DAGs); Airflow on Fargate (an always-on
scheduler and metadata database); EventBridge-only chaining (no retries or ordering in one place).

## Consequences

Business semantics stay in the scripts. Airflow's UI and run history are replaced by Step
Functions execution history (exported to the evidence package). Step Functions Local may not
match the service exactly (documented as not verifiable locally).
