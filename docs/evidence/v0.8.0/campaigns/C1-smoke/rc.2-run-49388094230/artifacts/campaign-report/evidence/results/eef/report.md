# C1-smoke.smoke-12142044-8aec: C1-smoke on AWS (unknown)

_Common Evidence Contract pdr.cec/1.0; collection mode: live._

## 1. Executive summary

- Experiment C1-smoke.smoke-12142044-8aec — C1-smoke on AWS (unknown) (campaign, authorization D-96).
- Classification: required C1 evidence incomplete (final): 18 gap(s), 0 pending after cleanup [partial].
- Provider: aws, region us-east-1 [observed].
- Application payer-data-readiness-aws unknown at c331c789fbbff490563fecd169f8873f5cefbae1; upstream v3.9.0 (7920c4d).
- Test outcomes: failed 7, not run 4, passed 1.
- Cleanup: failed; financial reconciliation: pending.

## 2. Experiment configuration

| key | value |
|---|---|
| run.cloud_provider | aws [observed] |
| run.region | us-east-1 [observed] |
| run.campaign | C1-smoke [observed] |
| run.deployment_id | smoke-12142044-8aec [observed] |
| run.started_at | 2026-12-14T20:43:25Z [observed] |
| run.finished_at | 2026-12-14T20:48:15Z [observed] |
| code.commit | c331c789fbbff490563fecd169f8873f5cefbae1 [observed] |
| code.tag | v0.8.0-rc.2 [observed] |
| authorization.commit | 00799e5b5d753063b12f9a88a05d6388e15a8045 [observed] |
| authorization.approval_row | D-96 [observed] |
| workflow.ref | matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/heads/main [observed] |
| workflow.run_id | 49388094230 [observed] |
| image.pipeline.digest | sha256:5d60baebe749b79f5e4156e219e07f7e442a8ef2b87c2d141ee191c68d58f82b [observed] |
| upstream.version | v3.9.0 (7920c4d) [observed] |
| toolchain.terraform_version | ~> 1.17.0 [observed] |
| toolchain.python_version | 3.12-slim [observed] |
| toolchain.dbt_version | unavailable (not collected; upstream requirements not fetched where the package was built) |
| dataset.generator | unavailable (not collected; C1 uses upstream's pinned generator defaults; they are not exported separately by the workload (the prepared manifest records files and hashes)) |
| steps.results | unavailable (not collected; no step result in the task logs (the steps did not run, or their logs were not readable)) |
| data.artifacts_published | unavailable (not collected; no producing step reported published artifacts) |
| quality.dbt_summary | unavailable (not collected; dbt's summary line was not found in the task logs) |
| fhir.resources_by_type | unavailable (not collected; not printed by the C1 workload's steps in a parseable form) |
| fhir.validation | unavailable (not applicable; reserved for C2) |
| interop.crd_dtr_pas | unavailable (not applicable; reserved for C3) |
| cleanup.evidence_bucket | unavailable (not collected; the destroy record does not say) |
| audit.lease_status | released [observed] |

### Dataset

_No data in the evidence._

## 3. Resource inventory

| id | category | native type | layer | provisioned | after cleanup |
|---|---|---|---|---|---|
| aws_cloudwatch_log_group | logging | aws_cloudwatch_log_group | observability | unavailable (not recorded) | unavailable (not recorded) |
| aws_db_instance | database | aws_db_instance | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_db_parameter_group | database | aws_db_parameter_group | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_db_subnet_group | database | aws_db_subnet_group | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_default_security_group | other | aws_default_security_group | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_ecs_cluster | container_service | aws_ecs_cluster | processing | unavailable (not recorded) | unavailable (not recorded) |
| aws_ecs_cluster_capacity_providers | container_service | aws_ecs_cluster_capacity_providers | processing | unavailable (not recorded) | unavailable (not recorded) |
| aws_ecs_task_definition | container_service | aws_ecs_task_definition | processing | unavailable (not recorded) | unavailable (not recorded) |
| aws_iam_role | identity | aws_iam_role | identity_security | unavailable (not recorded) | unavailable (not recorded) |
| aws_iam_role_policy | identity | aws_iam_role_policy | identity_security | unavailable (not recorded) | unavailable (not recorded) |
| aws_internet_gateway | network | aws_internet_gateway | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_route | network | aws_route | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_route_table | network | aws_route_table | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_route_table_association | network | aws_route_table_association | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_s3_bucket | object_store | aws_s3_bucket | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_s3_bucket_lifecycle_configuration | object_store | aws_s3_bucket_lifecycle_configuration | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_s3_bucket_ownership_controls | object_store | aws_s3_bucket_ownership_controls | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_s3_bucket_policy | object_store | aws_s3_bucket_policy | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_s3_bucket_public_access_block | object_store | aws_s3_bucket_public_access_block | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_s3_bucket_server_side_encryption_configuration | object_store | aws_s3_bucket_server_side_encryption_configuration | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_s3_bucket_versioning | object_store | aws_s3_bucket_versioning | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_secretsmanager_secret | secret | aws_secretsmanager_secret | identity_security | unavailable (not recorded) | unavailable (not recorded) |
| aws_security_group | network | aws_security_group | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_sfn_state_machine | workflow | aws_sfn_state_machine | orchestration | unavailable (not recorded) | unavailable (not recorded) |
| aws_sns_topic | other | aws_sns_topic | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_subnet | network | aws_subnet | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_vpc | network | aws_vpc | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_vpc_endpoint | network | aws_vpc_endpoint | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_vpc_security_group_egress_rule | network | aws_vpc_security_group_egress_rule | campaign | unavailable (not recorded) | unavailable (not recorded) |
| aws_vpc_security_group_ingress_rule | network | aws_vpc_security_group_ingress_rule | campaign | unavailable (not recorded) | unavailable (not recorded) |
| terraform_data | other | terraform_data | campaign | unavailable (not recorded) | unavailable (not recorded) |

![Planned conceptual architecture](diagram-planned.svg)

_Not drawn (no evidence for that variant): Architecture defined in infrastructure as code; Architecture effectively provisioned; Architecture observed after cleanup._

## 4. Operational timeline

| checkpoint | status | started | ended | duration | source | errors | limitations |
|---|---|---|---|---|---|---|---|
| preflight | observed | 2026-12-14T20:43:25Z | 2026-12-14T20:43:25Z | unavailable (not recorded) | preflight stage record |  |  |
| lease_acquisition | observed |  |  | unavailable (not recorded) | security.lease (deploy, destroy and audit records) |  |  |
| provisioning | partial | 2026-12-14T20:44:25Z | 2026-12-14T20:45:45Z | unavailable (not recorded) | deploy stage record |  | stage outcome: recovery |
| post_provision_inventory | observed |  |  | unavailable (not recorded) | infra.observed.resource_count (destroy record) |  |  |
| effective_configuration | observed |  |  | unavailable (not recorded) | infra.planned.compute (deploy record) |  |  |
| execution_start | not_collected |  |  | unavailable (not recorded) | orchestration.executions (smoke records) |  | no orchestration record (the smoke stage did not run or could not read the history) |
| execution_sampling | not_collected |  |  | unavailable (not recorded) | steps.results (task logs (run role)) |  | no step result in the task logs (the steps did not run, or their logs were not readable) |
| functional_tests | not_collected |  |  | unavailable (not recorded) | quality.functional (smoke records) |  | executions or step results missing |
| failure_recovery_tests | not_applicable |  |  | unavailable (not recorded) | AWS Evidence Collector |  | C1 injects no faults; failure and recovery tests belong to C3 |
| evidence_export_before_cleanup | failed | 2026-12-14T20:46:10Z | 2026-12-14T20:46:10Z | unavailable (not recorded) | export stage record | campaign lease window known: --lease-valid-until is missing or invalid (the deploy job's output) | stage outcome: refused |
| cleanup | failed | 2026-12-14T20:46:53Z | 2026-12-14T20:47:31Z | unavailable (not recorded) | destroy stage record | destroy: failure | stage outcome: failure |
| post_cleanup_audit | failed | 2026-12-14T20:47:45Z | 2026-12-14T20:47:53Z | unavailable (not recorded) | audit stage record | audit: failure | stage outcome: failure |
| financial_reconciliation | pending |  |  | unavailable (not recorded) | billing (0.8-05) |  | billing is reconciled after the billing period closes |

![timeline](chart-timeline.svg)

## 5. Performance metrics

| name | unit | status | aggregation | interval_s | samples | summary | source | context |
|---|---|---|---|---|---|---|---|---|
| infra.planned.resource_count | count | observed | last |  | 0 | 130 count [observed] | deploy record | infrastructure |
| provision.plan_seconds | s | observed | last |  | 0 | 4.213 s [observed] | deploy record | infrastructure |
| provision.apply_seconds | s | observed | last |  | 0 | 64.52 s [observed] | deploy record | infrastructure |
| provision.total_seconds | s | observed | last |  | 0 | 80 s [observed] | deploy record | infrastructure |
| orchestration.task_startup_seconds | s | not_collected | last |  | 0 | unavailable (not collected) | smoke records | orchestration |
| orchestration.task_run_seconds | s | not_collected | last |  | 0 | unavailable (not collected) | smoke records | orchestration |
| orchestration.failures | count | not_collected | last |  | 0 | unavailable (not collected) | smoke records | orchestration |
| orchestration.retries | count | not_collected | last |  | 0 | unavailable (not collected) | smoke records | orchestration |
| orchestration.throttling | count | not_collected | last |  | 0 | unavailable (not collected) | smoke records | orchestration |
| orchestration.timeouts | count | not_collected | last |  | 0 | unavailable (not collected) | smoke records | orchestration |
| orchestration.cancellations | count | not_collected | last |  | 0 | unavailable (not collected) | smoke records | orchestration |
| campaign.workload_seconds | s | not_collected | last |  | 0 | unavailable (not collected) | smoke records | orchestration |
| performance.memory_peak_mb | MiB | not_collected | last |  | 0 | unavailable (not collected) | task logs | performance |
| performance.cpu_mean_pct | percent | not_collected | last |  | 0 | unavailable (not collected) | task logs | performance |
| performance.throughput_bytes_per_s | bytes/s | not_collected | last |  | 0 | unavailable (not collected) | derived | performance |
| cost.estimate_usd | USD | estimated | last |  | 0 | 2.478 USD [estimated] | preflight record | costs |
| cost.guard | USD | not_collected | last |  | 0 | unavailable (not collected) | smoke records | costs |
| cost.infrastructure_hours | h | observed | last |  | 0 | 0.052 h [observed] | report | costs |
| cost.execution_estimate_usd | USD | estimated | last |  | 0 | 1.08 USD [estimated] | report | costs |
| cost.billed_usd | USD | not_collected | last |  | 0 | unavailable (not collected) | not available at the run | costs |
| infra.observed.resource_count | count | observed | last |  | 0 | 14 count [observed] | destroy record | infrastructure |
| cleanup.seconds | s | observed | last |  | 0 | 38 s [observed] | destroy record | cleanup |
| audit.residual_count | count | observed | last |  | 0 | 0 count [observed] | audit record | audit |

![summary-s](chart-summary-s.svg)

## 6. Functional validation

| id | title | outcome | status | duration | finding |
|---|---|---|---|---|---|
| quality.functional | C1 functional validations | not_run | not_collected | unavailable (not recorded) |  |
| smart.key_writer | SMART key writer execution | not_run | not_collected | unavailable (not recorded) |  |
| audit.audited_clean | independent audit: nothing left | failed | failed | unavailable (not recorded) |  |
| stage.audit | stage audit | failed | failed | unavailable (not recorded) |  |
| stage.benchmark | stage benchmark | not_run | not_applicable | unavailable (not recorded) |  |
| stage.deploy | stage deploy | failed | failed | unavailable (not recorded) |  |
| stage.destroy | stage destroy | failed | failed | unavailable (not recorded) |  |
| stage.export | stage export | failed | failed | unavailable (not recorded) |  |
| stage.preflight | stage preflight | passed | observed | unavailable (not recorded) |  |
| stage.reconcile | stage reconcile | failed | failed | unavailable (not recorded) |  |
| stage.report | stage report | failed | failed | unavailable (not recorded) |  |
| stage.smoke | stage smoke | not_run | not_applicable | unavailable (not recorded) |  |

![tests](chart-tests.svg)

## 7. Security findings

| kind | id or key | detail |
|---|---|---|
| identity | stage.audit | True boolean [observed] |
| identity | stage.deploy | True boolean [observed] |
| identity | stage.destroy | True boolean [observed] |
| identity | stage.export | True boolean [observed] |
| identity | stage.preflight | False boolean [observed] |
| identity | stage.reconcile | True boolean [observed] |
| control | security.sbom_and_provenance | recorded text [observed] |
| control | security.lease | recorded text [observed] |
| control | security.historical_controls | recorded text [observed] |
| finding | image.pipeline.critical | critical [observed] pipeline image (registry scan) 0 finding(s) of this severity |
| finding | image.pipeline.high | high [observed] pipeline image (registry scan) 17 finding(s) of this severity |

## 8. Failure and recovery

_No data in the evidence._

## 9. Cost analysis

Reconciliation: pending. Next reading: after the billing period closes (0.8-05).

| kind | service | value | currency | period | exchange rate | source |
|---|---|---|---|---|---|---|
| estimate | campaign | 2.478 USD [estimated] | USD |  |  | cost.estimate_usd: list prices, us-east-1 |
| estimate | execution | 1.08 USD [estimated] | USD |  |  | cost.execution_estimate_usd: list prices, us-east-1 |
| billed_gross |  | unavailable (pending; billing data arrives after the campaign (Cost Explorer reconciliation, 0.8-05)) | USD |  |  |  |

![costs](chart-costs.svg)

## 10. Cleanup verification

| field | value |
|---|---|
| status | failed |
| verified by | independent audit (tag inventory, cleanup role) |
| started | 2026-12-14T20:46:53Z |
| finished | 2026-12-14T20:47:31Z |
| residual: resources | 0 count [observed] |

## 11. Limitations

- Costs are list-price estimates (us-east-1, USD); the billed figure is pending until reconciled.
- Database and per-task CloudWatch metrics are not collected (no role holds GetMetricData).
- Historical controls are referenced, not observed in this run.
- Offline conformance shows the document follows the contract; it does not show the collectors work in a real run.
- The required C1 evidence is incomplete; this run is not a full experimental success.

## 12. Evidence manifest

Generator pdr-aws-evidence-collector pdr-aws-evidence-profile 2.0.1. Every file of this report, with its SHA-256, role and origin, is listed in MANIFEST.json next to it. A hash proves integrity, not that a measurement is true.

| source | role | sha256 |
|---|---|---|
| results/execution/audit.json | original | 95ab7851bb13a669a3220e1f3cc1ded84ad49fb5c8eb36c92661505645510cab |
| results/execution/deploy.json | original | 11cd776ba9a8bf86d563cb6e095a1144bdaefa9efb42ab3774df03ea9c2c62f0 |
| results/execution/destroy.json | original | b6734c4fbbebca0102151a05455d03917a4fadd33d63a2e5fd2ca485c2121a9e |
| results/execution/export.json | original | d365d93d6743056b6594b9574ab6e8d447dea0c0d40e27e670c3814b50f204d9 |
| results/execution/indicators.json | original | ed3e099c721f67dc3cd90c623576bfab4f66070cf7534d4a90fefe3bec3b0b5e |
| results/execution/preflight.json | original | c7f0f009096c4f01b2e9fa5fd6c7359ef38478abcba6ef0f0fcb2c710dca3787 |
| results/execution/reconcile.json | original | ca164d30181039ba53f2b2dd24e83d1431d32b6bc07c3fd948a5ba542883321a |
| results/execution/report.json | original | a9e528a91191dd32f9a95965b6354542092ae43fe255aa67e7e4762cd63d6676 |
| results/summary.json | original | 0be29bf05bb30bc10c0dd354b22729dddf60213c67215eb18b85fcbb76a221e0 |

Transformations:

- tools/evidence/collector.py records -> eef/providers/aws/collectors.py to_cec
