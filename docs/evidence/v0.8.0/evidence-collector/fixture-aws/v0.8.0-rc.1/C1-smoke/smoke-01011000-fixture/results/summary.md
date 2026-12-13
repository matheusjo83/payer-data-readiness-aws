# Evidence summary

> **FIXTURE: offline simulation, not evidence of an AWS run.** Every value is classified `simulated`.

- Provider: aws; campaign: C1-smoke; deployment: smoke-01011000-fixture
- Contract: pdr-aws-evidence-profile 2.0.0; phase: final
- Required C1 indicators satisfied: 0 of 58; **incomplete** (gaps: run.cloud_provider, run.region, run.campaign, run.deployment_id, run.started_at, run.finished_at, code.commit, code.tag, authorization.commit, authorization.approval_row, workflow.ref, workflow.run_id, image.pipeline.digest, upstream.version, toolchain.terraform_version, toolchain.providers, infra.planned.resource_count, infra.planned.by_type, infra.planned.compute, infra.planned.database, infra.planned.orchestration, provision.plan_seconds, provision.apply_seconds, provision.total_seconds, orchestration.executions, orchestration.states, orchestration.task_exit_codes, orchestration.task_startup_seconds, orchestration.task_run_seconds, orchestration.failures, orchestration.retries, orchestration.throttling, orchestration.timeouts, orchestration.cancellations, campaign.workload_seconds, campaign.stage_outcomes, steps.results, quality.functional, data.artifacts_published, smart.key_writer, performance.memory_peak_mb, security.stage_identities, security.image_scan, security.sbom_and_provenance, security.lease, cost.estimate_usd, cost.guard, cost.infrastructure_hours, cost.execution_estimate_usd, infra.observed.resource_count, infra.observed.by_kind, cleanup.seconds, cleanup.outcome, cleanup.evidence_bucket, audit.residual_count, audit.result, audit.lease_status, audit.audited_clean)

| Indicator | Tier | Classification | Value |
|---|---|---|---|
| run.cloud_provider | c1-required | simulated | "aws" |
| run.region | c1-required | simulated | "us-east-1" |
| run.campaign | c1-required | simulated | "C1-smoke" |
| run.deployment_id | c1-required | simulated | "smoke-01011000-fixture" |
| run.started_at | c1-required | simulated | "2026-01-01T10:00:00Z" |
| run.finished_at | c1-required | simulated | "2026-01-01T10:59:00Z" |
| code.commit | c1-required | simulated | "0000000000000000000000000000000000000000" |
| code.tag | c1-required | simulated | "v0.8.0-rc.1" |
| authorization.commit | c1-required | simulated | "1111111111111111111111111111111111111111" |
| authorization.approval_row | c1-required | simulated | "D-00" |
| workflow.ref | c1-required | simulated | "OWNER/REPO/.github/workflows/campaign.yml@refs/heads/main" |
| workflow.run_id | c1-required | simulated | "1" |
| image.pipeline.digest | c1-required | simulated | "sha256:ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff" |
| upstream.version | c1-required | simulated | "v3.9.0 (7920c4d)" |
| toolchain.terraform_version | c1-required | simulated | "~> 1.17.0" |
| toolchain.providers | c1-required | simulated | {"hashicorp/aws": "6.75.0"} |
| toolchain.python_version | c1-complementary | simulated | "3.12-slim" |
| toolchain.dbt_version | c1-complementary | not_available | null |
| dataset.generator | c1-complementary | not_available | null |
| infra.planned.resource_count | c1-required | simulated | 4 |
| infra.planned.by_type | c1-required | simulated | {"aws_cloudwatch_log_group": 1, "aws_db_instance": 1, "aws_ecs_task_definitio... |
| infra.planned.compute | c1-required | simulated | [{"cpu": "1024", "cpu_architecture": "ARM64", "family": "fixture-pipeline", "... |
| infra.planned.database | c1-required | simulated | [{"allocated_storage": 20, "engine": "postgres", "engine_version": null, "ins... |
| infra.planned.orchestration | c1-required | simulated | [{"name": "fixture-prepare", "type": null}] |
| infra.planned.log_retention_days | c1-complementary | simulated | [3] |
| provision.plan_seconds | c1-required | simulated | 60.0 |
| provision.apply_seconds | c1-required | simulated | 780.0 |
| provision.total_seconds | c1-required | simulated | 900.0 |
| orchestration.executions | c1-required | simulated | [{"machine": "lakehouse-full-refresh", "seconds": 240.0, "started_at": "2026-... |
| orchestration.states | c1-required | simulated | [{"entered_at": "2026-01-01T10:28:00Z", "exited_at": "2026-01-01T10:32:00Z", ... |
| orchestration.task_exit_codes | c1-required | simulated | [{"exit_codes": [0], "family": "fixture-lakehouse"}, {"exit_codes": [0], "fam... |
| orchestration.task_startup_seconds | c1-required | simulated | [{"family": "fixture-lakehouse", "pull_seconds": 30.0, "seconds": 45.0}, {"fa... |
| orchestration.task_run_seconds | c1-required | simulated | [{"family": "fixture-lakehouse", "seconds": 190.0}, {"family": "fixture-seed"... |
| orchestration.failures | c1-required | simulated | 0 |
| orchestration.retries | c1-required | simulated | 0 |
| orchestration.throttling | c1-required | simulated | 0 |
| orchestration.timeouts | c1-required | simulated | 0 |
| orchestration.cancellations | c1-required | simulated | 0 |
| campaign.workload_seconds | c1-required | simulated | 1200.0 |
| campaign.stage_outcomes | c1-required | simulated | {"audit": "success", "benchmark": "not run", "deploy": "success", "destroy": ... |
| steps.results | c1-required | simulated | [{"artifacts_published": {"bytes": 1048576, "files": 10}, "cgroup_memory_peak... |
| quality.functional | c1-required | simulated | true |
| data.artifacts_published | c1-required | simulated | {"pbm": {"bytes": 1048576, "files": 10}, "seed": {"bytes": 1048576, "files": ... |
| quality.dbt_summary | c1-complementary | simulated | [{"error": 0, "no_op": null, "pass": 120, "skip": 0, "total": 120, "warn": 0}] |
| fhir.resources_by_type | c1-complementary | not_available | null |
| smart.key_writer | c1-required | simulated | "SUCCEEDED" |
| fhir.validation | c2 | not_applicable | null |
| interop.crd_dtr_pas | c3 | not_applicable | null |
| performance.memory_peak_mb | c1-required | simulated | {"fhir-clients": 900.0, "lakehouse": 900.0, "pbm": 900.0, "seed": 900.0, "syn... |
| performance.cpu_mean_pct | c1-complementary | simulated | {"fhir-clients": 60.0, "lakehouse": 60.0, "pbm": 60.0, "seed": 60.0, "synthea... |
| performance.throughput_bytes_per_s | c1-complementary | simulated | {"pbm": 5668.0, "seed": 5668.0, "synthea": 5668.0} |
| performance.latency | c3 | not_applicable | null |
| performance.database_metrics | future | not_available | null |
| security.stage_identities | c1-required | simulated | {"audit": true, "deploy": true, "destroy": true, "smoke": true} |
| security.image_scan | c1-required | simulated | {"critical": 0, "high": 0, "status": "COMPLETE"} |
| security.sbom_and_provenance | c1-required | simulated | {"provenance": "attested", "sbom_sha256": "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee... |
| security.lease | c1-required | simulated | {"audit": "released", "deploy": 3, "destroy": 5} |
| security.historical_controls | c1-complementary | simulated | {"A1a": "docs/evidence/v0.8.0/a1a-results.md", "A1b": "29/29 (D-88)", "A2, wa... |
| cost.estimate_usd | c1-required | simulated | 2.48 |
| cost.guard | c1-required | simulated | [{"allocation_usd": 3, "projected_usd": 1.1, "state": "ok"}] |
| cost.infrastructure_hours | c1-required | simulated | 0.75 |
| cost.execution_estimate_usd | c1-required | simulated | 1.2 |
| cost.billed_usd | c1-complementary | not_available | null |
| infra.observed.resource_count | c1-required | simulated | 4 |
| infra.observed.by_kind | c1-required | simulated | {"db-instance": 1, "log-group": 1, "state-machine": 1, "task-definition": 1} |
| cleanup.seconds | c1-required | simulated | 1080.0 |
| cleanup.outcome | c1-required | simulated | {"outcome": "success", "registry": "audited-clean"} |
| cleanup.evidence_bucket | c1-required | simulated | "verified" |
| audit.residual_count | c1-required | simulated | 0 |
| audit.result | c1-required | simulated | {"agreement": "consistent", "outcome": "success"} |
| audit.lease_status | c1-required | simulated | "released" |
| audit.audited_clean | c1-required | simulated | true |
