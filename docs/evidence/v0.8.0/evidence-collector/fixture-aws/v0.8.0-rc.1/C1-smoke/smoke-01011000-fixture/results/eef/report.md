# C1-smoke.smoke-01011000-fixture: C1-smoke on AWS (v0.8.0-rc.1)

_Common Evidence Contract pdr.cec/1.0; collection mode: simulated._

## 1. Executive summary

- Experiment C1-smoke.smoke-01011000-fixture — C1-smoke on AWS (v0.8.0-rc.1) (campaign, authorization D-00).
- Classification: FIXTURE: offline simulation, not evidence of an AWS run [simulated].
- Provider: aws, region us-east-1 [simulated].
- Application payer-data-readiness-aws v0.8.0-rc.1 at 0000000000000000000000000000000000000000; upstream v3.9.0 (7920c4d).
- Test outcomes: not run 2, passed 10.
- Cleanup: simulated; financial reconciliation: pending.

## 2. Experiment configuration

| key | value |
|---|---|
| run.cloud_provider | aws [simulated] |
| run.region | us-east-1 [simulated] |
| run.campaign | C1-smoke [simulated] |
| run.deployment_id | smoke-01011000-fixture [simulated] |
| run.started_at | 2026-01-01T10:00:00Z [simulated] |
| run.finished_at | 2026-01-01T10:59:00Z [simulated] |
| code.commit | 0000000000000000000000000000000000000000 [simulated] |
| code.tag | v0.8.0-rc.1 [simulated] |
| authorization.commit | 1111111111111111111111111111111111111111 [simulated] |
| authorization.approval_row | D-00 [simulated] |
| workflow.ref | OWNER/REPO/.github/workflows/campaign.yml@refs/heads/main [simulated] |
| workflow.run_id | 1 [simulated] |
| image.pipeline.digest | sha256:ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff [simulated] |
| upstream.version | v3.9.0 (7920c4d) [simulated] |
| toolchain.terraform_version | ~> 1.17.0 [simulated] |
| toolchain.python_version | 3.12-slim [simulated] |
| toolchain.dbt_version | unavailable (not collected; upstream requirements not fetched where the package was built) |
| dataset.generator | unavailable (not collected; C1 uses upstream's pinned generator defaults; they are not exported separately by the workload (the prepared manifest records files and hashes)) |
| fhir.resources_by_type | unavailable (not collected; not printed by the C1 workload's steps in a parseable form) |
| fhir.validation | unavailable (not applicable; reserved for C2) |
| interop.crd_dtr_pas | unavailable (not applicable; reserved for C3) |
| cleanup.evidence_bucket | verified [simulated] |
| audit.lease_status | released [simulated] |

### Dataset

_No data in the evidence._

## 3. Resource inventory

| id | category | native type | layer | provisioned | after cleanup |
|---|---|---|---|---|---|
| aws_cloudwatch_log_group | logging | aws_cloudwatch_log_group | observability | unavailable (not recorded) | unavailable (not recorded) |
| aws_db_instance | database | aws_db_instance | persistence | unavailable (not recorded) | unavailable (not recorded) |
| aws_ecs_task_definition | container_service | aws_ecs_task_definition | processing | unavailable (not recorded) | unavailable (not recorded) |
| aws_sfn_state_machine | workflow | aws_sfn_state_machine | orchestration | unavailable (not recorded) | unavailable (not recorded) |

![Planned conceptual architecture](diagram-planned.svg)

_Not drawn (no evidence for that variant): Architecture defined in infrastructure as code; Architecture effectively provisioned; Architecture observed after cleanup._

## 4. Operational timeline

| checkpoint | status | started | ended | duration | source | errors | limitations |
|---|---|---|---|---|---|---|---|
| preflight | simulated | 2026-01-01T10:00:00Z | 2026-01-01T10:01:00Z | unavailable (not recorded) | preflight stage record |  |  |
| lease_acquisition | simulated |  |  | unavailable (not recorded) | security.lease (deploy, destroy and audit records) |  |  |
| provisioning | simulated | 2026-01-01T10:01:00Z | 2026-01-01T10:16:00Z | unavailable (not recorded) | deploy stage record |  |  |
| post_provision_inventory | simulated |  |  | unavailable (not recorded) | infra.observed.resource_count (destroy record) |  |  |
| effective_configuration | simulated |  |  | unavailable (not recorded) | infra.planned.compute (deploy record) |  |  |
| execution_start | simulated |  |  | unavailable (not recorded) | orchestration.executions (smoke records) |  |  |
| execution_sampling | simulated |  |  | unavailable (not recorded) | steps.results (task logs (run role)) |  |  |
| functional_tests | simulated |  |  | unavailable (not recorded) | quality.functional (smoke records) |  |  |
| failure_recovery_tests | not_applicable |  |  | unavailable (not recorded) | AWS Evidence Collector |  | C1 injects no faults; failure and recovery tests belong to C3 |
| evidence_export_before_cleanup | simulated | 2026-01-01T10:36:00Z | 2026-01-01T10:38:00Z | unavailable (not recorded) | export stage record |  |  |
| cleanup | simulated | 2026-01-01T10:38:00Z | 2026-01-01T10:56:00Z | unavailable (not recorded) | destroy stage record |  |  |
| post_cleanup_audit | simulated | 2026-01-01T10:57:00Z | 2026-01-01T10:58:00Z | unavailable (not recorded) | audit stage record |  |  |
| financial_reconciliation | pending |  |  | unavailable (not recorded) | billing (0.8-05) |  | billing is reconciled after the billing period closes |

![timeline](chart-timeline.svg)

## 5. Performance metrics

| name | unit | status | aggregation | interval_s | samples | summary | source | context |
|---|---|---|---|---|---|---|---|---|
| infra.planned.resource_count | count | simulated | last |  | 0 | 4 count [simulated] | deploy record | infrastructure |
| provision.plan_seconds | s | simulated | last |  | 0 | 60 s [simulated] | deploy record | infrastructure |
| provision.apply_seconds | s | simulated | last |  | 0 | 780 s [simulated] | deploy record | infrastructure |
| provision.total_seconds | s | simulated | last |  | 0 | 900 s [simulated] | deploy record | infrastructure |
| orchestration.failures | count | simulated | last |  | 0 | 0 count [simulated] | smoke records | orchestration |
| orchestration.retries | count | simulated | last |  | 0 | 0 count [simulated] | smoke records | orchestration |
| orchestration.throttling | count | simulated | last |  | 0 | 0 count [simulated] | smoke records | orchestration |
| orchestration.timeouts | count | simulated | last |  | 0 | 0 count [simulated] | smoke records | orchestration |
| orchestration.cancellations | count | simulated | last |  | 0 | 0 count [simulated] | smoke records | orchestration |
| campaign.workload_seconds | s | simulated | last |  | 0 | 1,200.0 s [simulated] | smoke records | orchestration |
| cost.estimate_usd | USD | simulated | last |  | 0 | 2.48 USD [simulated] | preflight record | costs |
| cost.infrastructure_hours | h | simulated | last |  | 0 | 0.75 h [simulated] | report | costs |
| cost.execution_estimate_usd | USD | simulated | last |  | 0 | 1.2 USD [simulated] | report | costs |
| cost.billed_usd | USD | not_collected | last |  | 0 | unavailable (not collected) | not available at the run | costs |
| infra.observed.resource_count | count | simulated | last |  | 0 | 4 count [simulated] | destroy record | infrastructure |
| cleanup.seconds | s | simulated | last |  | 0 | 1,080.0 s [simulated] | destroy record | cleanup |
| audit.residual_count | count | simulated | last |  | 0 | 0 count [simulated] | audit record | audit |

![summary-s](chart-summary-s.svg)

## 6. Functional validation

| id | title | outcome | status | duration | finding |
|---|---|---|---|---|---|
| quality.functional | C1 functional validations | passed | simulated | unavailable (not recorded) |  |
| smart.key_writer | SMART key writer execution | passed | simulated | unavailable (not recorded) |  |
| audit.audited_clean | independent audit: nothing left | passed | simulated | unavailable (not recorded) |  |
| stage.audit | stage audit | passed | simulated | unavailable (not recorded) |  |
| stage.benchmark | stage benchmark | not_run | not_applicable | unavailable (not recorded) |  |
| stage.deploy | stage deploy | passed | simulated | unavailable (not recorded) |  |
| stage.destroy | stage destroy | passed | simulated | unavailable (not recorded) |  |
| stage.export | stage export | passed | simulated | unavailable (not recorded) |  |
| stage.preflight | stage preflight | passed | simulated | unavailable (not recorded) |  |
| stage.reconcile | stage reconcile | not_run | not_applicable | unavailable (not recorded) |  |
| stage.report | stage report | passed | simulated | unavailable (not recorded) |  |
| stage.smoke | stage smoke | passed | simulated | unavailable (not recorded) |  |

![tests](chart-tests.svg)

## 7. Security findings

| kind | id or key | detail |
|---|---|---|
| identity | stage.audit | True boolean [simulated] |
| identity | stage.deploy | True boolean [simulated] |
| identity | stage.destroy | True boolean [simulated] |
| identity | stage.smoke | True boolean [simulated] |
| control | security.sbom_and_provenance | recorded text [simulated] |
| control | security.lease | recorded text [simulated] |
| control | security.historical_controls | recorded text [simulated] |
| finding | image.pipeline.critical | critical [simulated] pipeline image (registry scan) 0 finding(s) of this severity |
| finding | image.pipeline.high | high [simulated] pipeline image (registry scan) 0 finding(s) of this severity |

## 8. Failure and recovery

_No data in the evidence._

## 9. Cost analysis

Reconciliation: pending. Next reading: after the billing period closes (0.8-05).

| kind | service | value | currency | period | exchange rate | source |
|---|---|---|---|---|---|---|
| authorized_envelope |  | 3 USD [simulated] | USD |  |  | D-72 |
| estimate | campaign | 2.48 USD [hypothesis]; fixture: example value | USD |  |  | cost.estimate_usd: list prices, us-east-1 |
| estimate | execution | 1.2 USD [hypothesis]; fixture: example value | USD |  |  | cost.execution_estimate_usd: list prices, us-east-1 |
| provisional_observation |  | 1.1 USD [simulated] | USD |  |  | smoke records |
| billed_gross |  | unavailable (pending; billing data arrives after the campaign (Cost Explorer reconciliation, 0.8-05)) | USD |  |  |  |

![costs](chart-costs.svg)

## 10. Cleanup verification

| field | value |
|---|---|
| status | simulated |
| verified by | independent audit (tag inventory, cleanup role) |
| started | 2026-01-01T10:38:00Z |
| finished | 2026-01-01T10:56:00Z |
| residual: resources | 0 count [simulated] |

## 11. Limitations

- FIXTURE: produced offline from simulated records; not evidence of any cloud run.
- Costs are list-price estimates (us-east-1, USD); the billed figure is pending until reconciled.
- Database and per-task CloudWatch metrics are not collected (no role holds GetMetricData).
- Historical controls are referenced, not observed in this run.
- Offline conformance shows the document follows the contract; it does not show the collectors work in a real run.
- The required C1 evidence is incomplete; this run is not a full experimental success.

## 12. Evidence manifest

Generator pdr-aws-evidence-collector pdr-aws-evidence-profile 2.0.0. Every file of this report, with its SHA-256, role and origin, is listed in MANIFEST.json next to it. A hash proves integrity, not that a measurement is true.

| source | role | sha256 |
|---|---|---|
| results/execution/audit.json | original | 106fa33843d3fa728459903e50918af4b2033bfd9ca336d3320bc3d428595f25 |
| results/execution/deploy.json | original | 2902400220ee9c4770c000a5fb00a8993186b5989a75b3a54d4f99c5f38882e9 |
| results/execution/destroy.json | original | 43dd01006be5ff117df53b7bd60f8292a1e5f7156bef293d986b314a904292a3 |
| results/execution/export.json | original | c6288e98397c942f13b0422cd6890390a0cf6456bc6083d5040d1f36ee6bbc98 |
| results/execution/indicators.json | original | e3a131c2b90cf0d30fb3c71c60b98c95f133f98d388c7abb190f4a99c63594a8 |
| results/execution/preflight.json | original | f8c93141da904057640400edd83c04560801ea29391ea565320f0d1da3258863 |
| results/execution/report.json | original | 0e59a4e3a5971e4dfd90183e589c6b94bf5969f97cce08e02149bb95afd90a9d |
| results/execution/smoke.json | original | 0ab660df85d76f5800a51dc2ab95aff5b2bbd74c2963503d804266f3c66b2421 |
| results/summary.json | original | 8e1e4c9516bbb5a0a57c4b7bde9673eff890cb73dde1014926853915454c97c9 |

Transformations:

- tools/evidence/collector.py records -> eef/providers/aws/collectors.py to_cec
