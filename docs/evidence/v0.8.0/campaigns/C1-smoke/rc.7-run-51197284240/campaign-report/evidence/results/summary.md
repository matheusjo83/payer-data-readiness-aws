# Evidence summary

- Provider: aws; campaign: C1-smoke; deployment: smoke-12222327-ce55
- Contract: pdr-aws-evidence-profile 2.0.1; phase: final
- Required C1 indicators satisfied: 58 of 58

| Indicator | Tier | Classification | Value |
|---|---|---|---|
| run.cloud_provider | c1-required | measured | "aws" |
| run.region | c1-required | measured | "us-east-1" |
| run.campaign | c1-required | measured | "C1-smoke" |
| run.deployment_id | c1-required | measured | "smoke-12222327-ce55" |
| run.started_at | c1-required | measured | "2026-12-22T23:25:53Z" |
| run.finished_at | c1-required | measured | "2026-12-22T23:55:46Z" |
| code.commit | c1-required | measured | "1116f197239e9bc86f337af4dae81483a75d6def" |
| code.tag | c1-required | measured | "v0.8.0-rc.7" |
| authorization.commit | c1-required | measured | "c4faa256951ad07303bab61f5b6cd04cee7e852d" |
| authorization.approval_row | c1-required | measured | "D-108" |
| workflow.ref | c1-required | measured | "matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/hea... |
| workflow.run_id | c1-required | measured | "51197284240" |
| image.pipeline.digest | c1-required | measured | "sha256:034a8cc8232d7d273447a1cfa93036e10b1d27ffdd5e2b17f88834d8cb930709" |
| upstream.version | c1-required | measured | "v3.9.0 (7920c4d)" |
| toolchain.terraform_version | c1-required | measured | "~> 1.17.0" |
| toolchain.providers | c1-required | measured | {"hashicorp/aws": "6.75.0"} |
| toolchain.python_version | c1-complementary | measured | "3.12-slim" |
| toolchain.dbt_version | c1-complementary | not_available | null |
| dataset.generator | c1-complementary | not_available | null |
| infra.planned.resource_count | c1-required | measured | 130 |
| infra.planned.by_type | c1-required | measured | {"aws_cloudwatch_log_group": 12, "aws_db_instance": 2, "aws_db_parameter_grou... |
| infra.planned.compute | c1-required | measured | [{"cpu": "4096", "cpu_architecture": "X86_64", "family": "pdr-smoke-12222327-... |
| infra.planned.database | c1-required | measured | [{"allocated_storage": 20, "engine": "postgres", "engine_version": "16", "ins... |
| infra.planned.orchestration | c1-required | measured | [{"name": "pdr-smoke-12222327-ce55-lakehouse-full-refresh", "type": "STANDARD... |
| infra.planned.log_retention_days | c1-complementary | measured | [1] |
| provision.plan_seconds | c1-required | measured | 4.95 |
| provision.apply_seconds | c1-required | measured | 443.62 |
| provision.total_seconds | c1-required | measured | 472.0 |
| orchestration.executions | c1-required | measured | [{"machine": "lakehouse-full-refresh", "seconds": 502.188, "started_at": "202... |
| orchestration.states | c1-required | measured | [{"entered_at": "2026-12-22T23:40:45.356000Z", "exited_at": "2026-12-22T23:40... |
| orchestration.task_exit_codes | c1-required | measured | [{"exit_codes": [0], "family": "pdr-smoke-12222327-ce55-pipeline"}, {"exit_co... |
| orchestration.task_startup_seconds | c1-required | measured | [{"family": "pdr-smoke-12222327-ce55-pipeline", "pull_seconds": 13.972, "seco... |
| orchestration.task_run_seconds | c1-required | measured | [{"family": "pdr-smoke-12222327-ce55-pipeline", "seconds": 17.355}, {"family"... |
| orchestration.failures | c1-required | measured | 0 |
| orchestration.retries | c1-required | measured | 0 |
| orchestration.throttling | c1-required | measured | 0 |
| orchestration.timeouts | c1-required | measured | 0 |
| orchestration.cancellations | c1-required | measured | 0 |
| campaign.workload_seconds | c1-required | measured | 846.416 |
| campaign.stage_outcomes | c1-required | measured | {"audit": "success", "benchmark": "success", "deploy": "success", "destroy": ... |
| steps.results | c1-required | measured | [{"architecture": "x86_64", "artifacts_published": null, "cgroup_memory_peak_... |
| quality.functional | c1-required | measured | true |
| data.artifacts_published | c1-required | measured | {"pbm": {"bytes": 859326, "files": 4}, "synthea": {"bytes": 1206495387, "file... |
| quality.dbt_summary | c1-complementary | measured | [{"error": 0, "no_op": 0, "pass": 396, "skip": 0, "total": 402, "warn": 6}] |
| fhir.resources_by_type | c1-complementary | not_available | null |
| smart.key_writer | c1-required | measured | "SUCCEEDED" |
| fhir.validation | c2 | not_applicable | null |
| interop.crd_dtr_pas | c3 | not_applicable | null |
| performance.memory_peak_mb | c1-required | measured | {"cdc-sync": 186.7, "dbt-build": 2574.5, "dbt-coverage": 287.1, "fhir-clients... |
| performance.cpu_mean_pct | c1-complementary | not_available | null |
| performance.throughput_bytes_per_s | c1-complementary | measured | {"pbm": 876863.3, "synthea": 10871286.6} |
| performance.latency | c3 | not_applicable | null |
| performance.database_metrics | future | not_available | null |
| security.stage_identities | c1-required | measured | {"audit": true, "deploy": true, "destroy": true, "export": true, "preflight":... |
| security.image_scan | c1-required | measured | {"critical": 0, "high": 17, "status": "COMPLETE"} |
| security.sbom_and_provenance | c1-required | measured | {"provenance": "attested", "sbom_sha256": "e1b6f9eecb1b9bedcc2ca01cf660484863... |
| security.lease | c1-required | measured | {"audit": "released", "deploy": 1, "destroy": 1} |
| security.historical_controls | c1-complementary | measured | {"A1a": "docs/evidence/v0.8.0/a1a-results.md", "A1b": "29/29 (D-88)", "A2, wa... |
| cost.estimate_usd | c1-required | estimated | 2.4782 |
| cost.guard | c1-required | estimated | [{"allocation_usd": 4.0, "basis": "estimate", "elapsed_hours": 0.134, "limit_... |
| cost.infrastructure_hours | c1-required | measured | 0.461 |
| cost.execution_estimate_usd | c1-required | estimated | 1.08 |
| cost.billed_usd | c1-complementary | not_available | null |
| infra.observed.resource_count | c1-required | measured | 59 |
| infra.observed.by_kind | c1-required | measured | {"bucket": 3, "cluster": 1, "db-instance": 2, "db-parameter-group": 2, "db-su... |
| cleanup.seconds | c1-required | measured | 190.0 |
| cleanup.outcome | c1-required | measured | {"outcome": "success", "registry": "audited-clean"} |
| cleanup.evidence_bucket | c1-required | measured | "verified" |
| audit.residual_count | c1-required | measured | 0 |
| audit.result | c1-required | measured | {"agreement": "consistent", "outcome": "success"} |
| audit.lease_status | c1-required | measured | "released" |
| audit.audited_clean | c1-required | measured | true |
