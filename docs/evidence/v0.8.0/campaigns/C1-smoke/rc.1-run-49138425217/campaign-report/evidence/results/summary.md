# Evidence summary

- Provider: aws; campaign: C1-smoke; deployment: smoke-12131709-1158
- Contract: pdr-aws-evidence-profile 2.0.1; phase: final
- Required C1 indicators satisfied: 32 of 58; **incomplete** (gaps: infra.planned.resource_count, infra.planned.by_type, infra.planned.compute, infra.planned.database, infra.planned.orchestration, provision.plan_seconds, provision.apply_seconds, orchestration.executions, orchestration.states, orchestration.task_exit_codes, orchestration.task_startup_seconds, orchestration.task_run_seconds, orchestration.failures, orchestration.retries, orchestration.throttling, orchestration.timeouts, orchestration.cancellations, campaign.workload_seconds, steps.results, quality.functional, data.artifacts_published, smart.key_writer, performance.memory_peak_mb, cost.guard, infra.observed.by_kind, cleanup.evidence_bucket)

| Indicator | Tier | Classification | Value |
|---|---|---|---|
| run.cloud_provider | c1-required | measured | "aws" |
| run.region | c1-required | measured | "us-east-1" |
| run.campaign | c1-required | measured | "C1-smoke" |
| run.deployment_id | c1-required | measured | "smoke-12131709-1158" |
| run.started_at | c1-required | measured | "2026-12-13T17:08:18Z" |
| run.finished_at | c1-required | measured | "2026-12-13T17:10:58Z" |
| code.commit | c1-required | measured | "da0b69f58f15cb726181a02082862d65e997e622" |
| code.tag | c1-required | measured | "v0.8.0-rc.1" |
| authorization.commit | c1-required | measured | "051c27261a3e8a9e62efa7ff1374ef3655b154c7" |
| authorization.approval_row | c1-required | measured | "D-93" |
| workflow.ref | c1-required | measured | "matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/hea... |
| workflow.run_id | c1-required | measured | "49138425217" |
| image.pipeline.digest | c1-required | measured | "sha256:15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f" |
| upstream.version | c1-required | measured | "v3.9.0 (7920c4d)" |
| toolchain.terraform_version | c1-required | measured | "~> 1.17.0" |
| toolchain.providers | c1-required | measured | {"hashicorp/aws": "6.75.0"} |
| toolchain.python_version | c1-complementary | measured | "3.12-slim" |
| toolchain.dbt_version | c1-complementary | not_available | null |
| dataset.generator | c1-complementary | not_available | null |
| infra.planned.resource_count | c1-required | not_available | null |
| infra.planned.by_type | c1-required | not_available | null |
| infra.planned.compute | c1-required | not_available | null |
| infra.planned.database | c1-required | not_available | null |
| infra.planned.orchestration | c1-required | not_available | null |
| infra.planned.log_retention_days | c1-complementary | not_available | null |
| provision.plan_seconds | c1-required | not_available | null |
| provision.apply_seconds | c1-required | not_available | null |
| provision.total_seconds | c1-required | measured | 11.0 |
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
| security.sbom_and_provenance | c1-required | measured | {"provenance": "attested", "sbom_sha256": "84ba3e8ed26bb92ccf3f87cfd8a3a2d876... |
| security.lease | c1-required | measured | {"audit": "held", "deploy": null, "destroy": 1} |
| security.historical_controls | c1-complementary | measured | {"A1a": "docs/evidence/v0.8.0/a1a-results.md", "A1b": "29/29 (D-88)", "A2, wa... |
| cost.estimate_usd | c1-required | estimated | 2.4782 |
| cost.guard | c1-required | not_available | null |
| cost.infrastructure_hours | c1-required | measured | 0.021 |
| cost.execution_estimate_usd | c1-required | estimated | 1.08 |
| cost.billed_usd | c1-complementary | not_available | null |
| infra.observed.resource_count | c1-required | measured | 0 |
| infra.observed.by_kind | c1-required | not_available | null |
| cleanup.seconds | c1-required | measured | 6.0 |
| cleanup.outcome | c1-required | measured | {"outcome": "recovery", "registry": null} |
| cleanup.evidence_bucket | c1-required | not_available | null |
| audit.residual_count | c1-required | measured | 0 |
| audit.result | c1-required | measured | {"agreement": "consistent", "outcome": "failure"} |
| audit.lease_status | c1-required | measured | "held" |
| audit.audited_clean | c1-required | measured | false |
