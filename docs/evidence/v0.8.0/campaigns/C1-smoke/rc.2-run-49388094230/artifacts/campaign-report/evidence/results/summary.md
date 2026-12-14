# Evidence summary

- Provider: aws; campaign: C1-smoke; deployment: smoke-12142044-8aec
- Contract: pdr-aws-evidence-profile 2.0.1; phase: final
- Required C1 indicators satisfied: 40 of 58; **incomplete** (gaps: orchestration.executions, orchestration.states, orchestration.task_exit_codes, orchestration.task_startup_seconds, orchestration.task_run_seconds, orchestration.failures, orchestration.retries, orchestration.throttling, orchestration.timeouts, orchestration.cancellations, campaign.workload_seconds, steps.results, quality.functional, data.artifacts_published, smart.key_writer, performance.memory_peak_mb, cost.guard, cleanup.evidence_bucket)

| Indicator | Tier | Classification | Value |
|---|---|---|---|
| run.cloud_provider | c1-required | measured | "aws" |
| run.region | c1-required | measured | "us-east-1" |
| run.campaign | c1-required | measured | "C1-smoke" |
| run.deployment_id | c1-required | measured | "smoke-12142044-8aec" |
| run.started_at | c1-required | measured | "2026-12-14T20:43:25Z" |
| run.finished_at | c1-required | measured | "2026-12-14T20:48:15Z" |
| code.commit | c1-required | measured | "c331c789fbbff490563fecd169f8873f5cefbae1" |
| code.tag | c1-required | measured | "v0.8.0-rc.2" |
| authorization.commit | c1-required | measured | "00799e5b5d753063b12f9a88a05d6388e15a8045" |
| authorization.approval_row | c1-required | measured | "D-96" |
| workflow.ref | c1-required | measured | "matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/hea... |
| workflow.run_id | c1-required | measured | "49388094230" |
| image.pipeline.digest | c1-required | measured | "sha256:5d60baebe749b79f5e4156e219e07f7e442a8ef2b87c2d141ee191c68d58f82b" |
| upstream.version | c1-required | measured | "v3.9.0 (7920c4d)" |
| toolchain.terraform_version | c1-required | measured | "~> 1.17.0" |
| toolchain.providers | c1-required | measured | {"hashicorp/aws": "6.75.0"} |
| toolchain.python_version | c1-complementary | measured | "3.12-slim" |
| toolchain.dbt_version | c1-complementary | not_available | null |
| dataset.generator | c1-complementary | not_available | null |
| infra.planned.resource_count | c1-required | measured | 130 |
| infra.planned.by_type | c1-required | measured | {"aws_cloudwatch_log_group": 12, "aws_db_instance": 2, "aws_db_parameter_grou... |
| infra.planned.compute | c1-required | measured | [{"cpu": "4096", "cpu_architecture": "X86_64", "family": "pdr-smoke-12142044-... |
| infra.planned.database | c1-required | measured | [{"allocated_storage": 20, "engine": "postgres", "engine_version": "16", "ins... |
| infra.planned.orchestration | c1-required | measured | [{"name": "pdr-smoke-12142044-8aec-lakehouse-full-refresh", "type": "STANDARD... |
| infra.planned.log_retention_days | c1-complementary | measured | [1] |
| provision.plan_seconds | c1-required | measured | 4.213 |
| provision.apply_seconds | c1-required | measured | 64.523 |
| provision.total_seconds | c1-required | measured | 80.0 |
| orchestration.executions | c1-required | not_available | null |
| orchestration.states | c1-required | not_available | null |
| orchestration.task_exit_codes | c1-required | not_available | null |
| orchestration.task_startup_seconds | c1-required | not_available | null |
| orchestration.task_run_seconds | c1-required | not_available | null |
| orchestration.failures | c1-required | not_available | null |
| orchestration.retries | c1-required | not_available | null |
| orchestration.throttling | c1-required | not_available | null |
| orchestration.timeouts | c1-required | not_available | null |
| orchestration.cancellations | c1-required | not_available | null |
| campaign.workload_seconds | c1-required | not_available | null |
| campaign.stage_outcomes | c1-required | measured | {"audit": "failure", "benchmark": "not run", "deploy": "recovery", "destroy":... |
| steps.results | c1-required | not_available | null |
| quality.functional | c1-required | not_available | null |
| data.artifacts_published | c1-required | not_available | null |
| quality.dbt_summary | c1-complementary | not_available | null |
| fhir.resources_by_type | c1-complementary | not_available | null |
| smart.key_writer | c1-required | not_available | null |
| fhir.validation | c2 | not_applicable | null |
| interop.crd_dtr_pas | c3 | not_applicable | null |
| performance.memory_peak_mb | c1-required | not_available | null |
| performance.cpu_mean_pct | c1-complementary | not_available | null |
| performance.throughput_bytes_per_s | c1-complementary | not_available | null |
| performance.latency | c3 | not_applicable | null |
| performance.database_metrics | future | not_available | null |
| security.stage_identities | c1-required | measured | {"audit": true, "deploy": true, "destroy": true, "export": true, "preflight":... |
| security.image_scan | c1-required | measured | {"critical": 0, "high": 17, "status": "COMPLETE"} |
| security.sbom_and_provenance | c1-required | measured | {"provenance": "attested", "sbom_sha256": "5eec004df2be7eea21790f052f860c19ef... |
| security.lease | c1-required | measured | {"audit": "released", "deploy": null, "destroy": 1} |
| security.historical_controls | c1-complementary | measured | {"A1a": "docs/evidence/v0.8.0/a1a-results.md", "A1b": "29/29 (D-88)", "A2, wa... |
| cost.estimate_usd | c1-required | estimated | 2.4782 |
| cost.guard | c1-required | not_available | null |
| cost.infrastructure_hours | c1-required | measured | 0.052 |
| cost.execution_estimate_usd | c1-required | estimated | 1.08 |
| cost.billed_usd | c1-complementary | not_available | null |
| infra.observed.resource_count | c1-required | measured | 14 |
| infra.observed.by_kind | c1-required | measured | {"bucket": 3, "internet-gateway": 1, "route-table": 2, "security-group": 3, "... |
| cleanup.seconds | c1-required | measured | 38.0 |
| cleanup.outcome | c1-required | measured | {"outcome": "failure", "registry": "destroyed"} |
| cleanup.evidence_bucket | c1-required | not_available | null |
| audit.residual_count | c1-required | measured | 0 |
| audit.result | c1-required | measured | {"agreement": "disagrees with the destroy job", "outcome": "failure"} |
| audit.lease_status | c1-required | measured | "released" |
| audit.audited_clean | c1-required | measured | false |
