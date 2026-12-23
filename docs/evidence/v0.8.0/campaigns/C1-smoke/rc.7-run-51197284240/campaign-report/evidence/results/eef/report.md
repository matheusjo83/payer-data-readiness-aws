# C1-smoke.smoke-12222327-ce55: C1-smoke on AWS (unknown)

_Common Evidence Contract pdr.cec/1.0; collection mode: live._

## 1. Executive summary

- Experiment C1-smoke.smoke-12222327-ce55 — C1-smoke on AWS (unknown) (campaign, authorization D-108).
- Classification: required C1 evidence complete [observed].
- Provider: aws, region us-east-1 [observed].
- Application payer-data-readiness-aws unknown at 1116f197239e9bc86f337af4dae81483a75d6def; upstream v3.9.0 (7920c4d).
- Test outcomes: not run 1, passed 11.
- Cleanup: observed; financial reconciliation: pending.

## 2. Experiment configuration

| key | value |
|---|---|
| run.cloud_provider | aws [observed] |
| run.region | us-east-1 [observed] |
| run.campaign | C1-smoke [observed] |
| run.deployment_id | smoke-12222327-ce55 [observed] |
| run.started_at | 2026-12-22T23:25:53Z [observed] |
| run.finished_at | 2026-12-22T23:55:46Z [observed] |
| code.commit | 1116f197239e9bc86f337af4dae81483a75d6def [observed] |
| code.tag | v0.8.0-rc.7 [observed] |
| authorization.commit | c4faa256951ad07303bab61f5b6cd04cee7e852d [observed] |
| authorization.approval_row | D-108 [observed] |
| workflow.ref | matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/heads/main [observed] |
| workflow.run_id | 51197284240 [observed] |
| image.pipeline.digest | sha256:034a8cc8232d7d273447a1cfa93036e10b1d27ffdd5e2b17f88834d8cb930709 [observed] |
| upstream.version | v3.9.0 (7920c4d) [observed] |
| toolchain.terraform_version | ~> 1.17.0 [observed] |
| toolchain.python_version | 3.12-slim [observed] |
| toolchain.dbt_version | unavailable (not collected; upstream requirements not fetched where the package was built) |
| dataset.generator | unavailable (not collected; C1 uses upstream's pinned generator defaults; they are not exported separately by the workload (the prepared manifest records files and hashes)) |
| fhir.resources_by_type | unavailable (not collected; not printed by the C1 workload's steps in a parseable form) |
| fhir.validation | unavailable (not applicable; reserved for C2) |
| interop.crd_dtr_pas | unavailable (not applicable; reserved for C3) |
| cleanup.evidence_bucket | verified [observed] |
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
| preflight | observed | 2026-12-22T23:25:53Z | 2026-12-22T23:25:53Z | unavailable (not recorded) | preflight stage record |  |  |
| lease_acquisition | observed |  |  | unavailable (not recorded) | security.lease (deploy, destroy and audit records) |  |  |
| provisioning | observed | 2026-12-22T23:27:45Z | 2026-12-22T23:35:37Z | unavailable (not recorded) | deploy stage record |  |  |
| post_provision_inventory | observed |  |  | unavailable (not recorded) | infra.observed.resource_count (destroy record) |  |  |
| effective_configuration | observed |  |  | unavailable (not recorded) | infra.planned.compute (deploy record) |  |  |
| execution_start | observed |  |  | unavailable (not recorded) | orchestration.executions (smoke records) |  |  |
| execution_sampling | observed |  |  | unavailable (not recorded) | steps.results (task logs (run role)) |  |  |
| functional_tests | observed |  |  | unavailable (not recorded) | quality.functional (smoke records) |  |  |
| failure_recovery_tests | not_applicable |  |  | unavailable (not recorded) | AWS Evidence Collector |  | C1 injects no faults; failure and recovery tests belong to C3 |
| evidence_export_before_cleanup | observed | 2026-12-22T23:51:16Z | 2026-12-22T23:51:31Z | unavailable (not recorded) | export stage record |  |  |
| cleanup | observed | 2026-12-22T23:52:16Z | 2026-12-22T23:55:26Z | unavailable (not recorded) | destroy stage record |  |  |
| post_cleanup_audit | observed | 2026-12-22T23:55:40Z | 2026-12-22T23:55:46Z | unavailable (not recorded) | audit stage record |  |  |
| financial_reconciliation | pending |  |  | unavailable (not recorded) | billing (0.8-05) |  | billing is reconciled after the billing period closes |

![timeline](chart-timeline.svg)

## 5. Performance metrics

| name | unit | status | aggregation | interval_s | samples | summary | source | context |
|---|---|---|---|---|---|---|---|---|
| infra.planned.resource_count | count | observed | last |  | 0 | 130 count [observed] | deploy record | infrastructure |
| provision.plan_seconds | s | observed | last |  | 0 | 4.95 s [observed] | deploy record | infrastructure |
| provision.apply_seconds | s | observed | last |  | 0 | 443.6 s [observed] | deploy record | infrastructure |
| provision.total_seconds | s | observed | last |  | 0 | 472 s [observed] | deploy record | infrastructure |
| orchestration.failures | count | observed | last |  | 0 | 0 count [observed] | smoke records | orchestration |
| orchestration.retries | count | observed | last |  | 0 | 0 count [observed] | smoke records | orchestration |
| orchestration.throttling | count | observed | last |  | 0 | 0 count [observed] | smoke records | orchestration |
| orchestration.timeouts | count | observed | last |  | 0 | 0 count [observed] | smoke records | orchestration |
| orchestration.cancellations | count | observed | last |  | 0 | 0 count [observed] | smoke records | orchestration |
| campaign.workload_seconds | s | observed | last |  | 0 | 846.4 s [observed] | smoke records | orchestration |
| performance.cpu_mean_pct | percent | not_collected | last |  | 0 | unavailable (not collected) | task logs | performance |
| cost.estimate_usd | USD | estimated | last |  | 0 | 2.478 USD [estimated] | preflight record | costs |
| cost.infrastructure_hours | h | observed | last |  | 0 | 0.461 h [observed] | report | costs |
| cost.execution_estimate_usd | USD | estimated | last |  | 0 | 1.08 USD [estimated] | report | costs |
| cost.billed_usd | USD | not_collected | last |  | 0 | unavailable (not collected) | not available at the run | costs |
| infra.observed.resource_count | count | observed | last |  | 0 | 59 count [observed] | destroy record | infrastructure |
| cleanup.seconds | s | observed | last |  | 0 | 190 s [observed] | destroy record | cleanup |
| audit.residual_count | count | observed | last |  | 0 | 0 count [observed] | audit record | audit |

![summary-s](chart-summary-s.svg)

## 6. Functional validation

| id | title | outcome | status | duration | finding |
|---|---|---|---|---|---|
| quality.functional | C1 functional validations | passed | observed | unavailable (not recorded) |  |
| smart.key_writer | SMART key writer execution | passed | observed | unavailable (not recorded) |  |
| audit.audited_clean | independent audit: nothing left | passed | observed | unavailable (not recorded) |  |
| stage.audit | stage audit | passed | observed | unavailable (not recorded) |  |
| stage.benchmark | stage benchmark | passed | observed | unavailable (not recorded) |  |
| stage.deploy | stage deploy | passed | observed | unavailable (not recorded) |  |
| stage.destroy | stage destroy | passed | observed | unavailable (not recorded) |  |
| stage.export | stage export | passed | observed | unavailable (not recorded) |  |
| stage.preflight | stage preflight | passed | observed | unavailable (not recorded) |  |
| stage.reconcile | stage reconcile | not_run | not_applicable | unavailable (not recorded) |  |
| stage.report | stage report | passed | observed | unavailable (not recorded) |  |
| stage.smoke | stage smoke | passed | observed | unavailable (not recorded) |  |

![tests](chart-tests.svg)

## 7. Security findings

| kind | id or key | detail |
|---|---|---|
| identity | stage.audit | True boolean [observed] |
| identity | stage.deploy | True boolean [observed] |
| identity | stage.destroy | True boolean [observed] |
| identity | stage.export | True boolean [observed] |
| identity | stage.preflight | False boolean [observed] |
| identity | stage.smoke | True boolean [observed] |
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
| provisional_observation |  | 0.1478 USD [estimated] | USD |  |  | smoke records |
| billed_gross |  | unavailable (pending; billing data arrives after the campaign (Cost Explorer reconciliation, 0.8-05)) | USD |  |  |  |

![costs](chart-costs.svg)

## 10. Cleanup verification

| field | value |
|---|---|
| status | observed |
| verified by | independent audit (tag inventory, cleanup role) |
| started | 2026-12-22T23:52:16Z |
| finished | 2026-12-22T23:55:26Z |
| residual: resources | 0 count [observed] |

## 11. Limitations

- Costs are list-price estimates (us-east-1, USD); the billed figure is pending until reconciled.
- Database and per-task CloudWatch metrics are not collected (no role holds GetMetricData).
- Historical controls are referenced, not observed in this run.
- Offline conformance shows the document follows the contract; it does not show the collectors work in a real run.

## 12. Evidence manifest

Generator pdr-aws-evidence-collector pdr-aws-evidence-profile 2.0.1. Every file of this report, with its SHA-256, role and origin, is listed in MANIFEST.json next to it. A hash proves integrity, not that a measurement is true.

| source | role | sha256 |
|---|---|---|
| results/execution/audit.json | original | eda7939d3f40c8edcfb885a435da05e0f379cfb39ac77a86312d33d3b205b813 |
| results/execution/benchmark.json | original | add30344757e72d9dc0527a962e3f51bec7e968b2f52c23e9c4732dcfefe4cf1 |
| results/execution/deploy.json | original | 72b6dc03f705691cfd734a7c0e198a0d1d7ba80cb2d8d548a8560118cd15f608 |
| results/execution/destroy.json | original | 199416eeeef986c4822373b8fbb3dd19cf24acb3016ff310e219583c1f9f14d4 |
| results/execution/export.json | original | 07b156edaecfbac4bca936404ef907e1bd7dfef13efa9c8c2a8bafb7c4706281 |
| results/execution/indicators.json | original | 9d4939a138e181907e94a090fd00d63e28f2263baf6bd641ff9b5ba984b1a7c7 |
| results/execution/preflight.json | original | 5d76b2ee0a0150545b4ef3e5ffa3b21e95bda05128adc6646c25d090e8159add |
| results/execution/report.json | original | fee173d004e3f5ef1666b8e6e793b1ca5a4ce14922e2ae153beaba491b0f08f2 |
| results/execution/smoke.json | original | 58cef6c5b271a28a9459d99b46e1212e44fb808b977089d9c5d537cea48bf021 |
| results/summary.json | original | 767672482095d7c46c3a9ec605b49e7c2f909b43662eac5ae2885fbb509a4e30 |

Transformations:

- tools/evidence/collector.py records -> eef/providers/aws/collectors.py to_cec
