# C1-smoke.smoke-12131709-1158: C1-smoke on AWS (unknown)

_Common Evidence Contract pdr.cec/1.0; collection mode: live._

## 1. Executive summary

- Experiment C1-smoke.smoke-12131709-1158 — C1-smoke on AWS (unknown) (campaign, authorization D-93).
- Classification: required C1 evidence incomplete (final): 26 gap(s), 0 pending after cleanup [partial].
- Provider: aws, region us-east-1 [observed].
- Application payer-data-readiness-aws unknown at da0b69f58f15cb726181a02082862d65e997e622; upstream v3.9.0 (7920c4d).
- Test outcomes: failed 7, not run 4, passed 1.
- Cleanup: failed; financial reconciliation: pending.

## 2. Experiment configuration

| key | value |
|---|---|
| run.cloud_provider | aws [observed] |
| run.region | us-east-1 [observed] |
| run.campaign | C1-smoke [observed] |
| run.deployment_id | smoke-12131709-1158 [observed] |
| run.started_at | 2026-12-13T17:08:18Z [observed] |
| run.finished_at | 2026-12-13T17:10:58Z [observed] |
| code.commit | da0b69f58f15cb726181a02082862d65e997e622 [observed] |
| code.tag | v0.8.0-rc.1 [observed] |
| authorization.commit | 051c27261a3e8a9e62efa7ff1374ef3655b154c7 [observed] |
| authorization.approval_row | D-93 [observed] |
| workflow.ref | matheusjo83/payer-data-readiness-aws/.github/workflows/campaign.yml@refs/heads/main [observed] |
| workflow.run_id | 49138425217 [observed] |
| image.pipeline.digest | sha256:15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f [observed] |
| upstream.version | v3.9.0 (7920c4d) [observed] |
| toolchain.terraform_version | ~> 1.17.0 [observed] |
| toolchain.python_version | 3.12-slim [observed] |
| toolchain.dbt_version | unavailable (not collected; upstream requirements not fetched where the package was built) |
| dataset.generator | unavailable (not collected; C1 uses upstream's pinned generator defaults; they are not exported separately by the workload (the prepared manifest records files and hashes)) |
| infra.planned.by_type | unavailable (not collected; no planned infrastructure record (deploy did not reach the plan)) |
| infra.planned.compute | unavailable (not collected; no planned infrastructure record (deploy did not reach the plan)) |
| infra.planned.database | unavailable (not collected; no planned infrastructure record (deploy did not reach the plan)) |
| infra.planned.orchestration | unavailable (not collected; no planned infrastructure record (deploy did not reach the plan)) |
| infra.planned.log_retention_days | unavailable (not collected; no planned infrastructure record (deploy did not reach the plan)) |
| steps.results | unavailable (not collected; no step result in the task logs (the steps did not run, or their logs were not readable)) |
| data.artifacts_published | unavailable (not collected; no producing step reported published artifacts) |
| quality.dbt_summary | unavailable (not collected; dbt's summary line was not found in the task logs) |
| fhir.resources_by_type | unavailable (not collected; not printed by the C1 workload's steps in a parseable form) |
| fhir.validation | unavailable (not applicable; reserved for C2) |
| interop.crd_dtr_pas | unavailable (not applicable; reserved for C3) |
| infra.observed.by_kind | unavailable (not collected; no inventory before destroy) |
| cleanup.evidence_bucket | unavailable (not collected; the destroy record does not say) |
| audit.lease_status | held [observed] |

### Dataset

_No data in the evidence._

## 3. Resource inventory

_No data in the evidence._

_Not drawn (no evidence for that variant): Planned conceptual architecture; Architecture defined in infrastructure as code; Architecture effectively provisioned; Architecture observed after cleanup._

## 4. Operational timeline

| checkpoint | status | started | ended | duration | source | errors | limitations |
|---|---|---|---|---|---|---|---|
| preflight | observed | 2026-12-13T17:08:18Z | 2026-12-13T17:08:18Z | unavailable (not recorded) | preflight stage record |  |  |
| lease_acquisition | observed |  |  | unavailable (not recorded) | security.lease (deploy, destroy and audit records) |  |  |
| provisioning | partial | 2026-12-13T17:09:09Z | 2026-12-13T17:09:20Z | unavailable (not recorded) | deploy stage record |  | stage outcome: recovery |
| post_provision_inventory | observed |  |  | unavailable (not recorded) | infra.observed.resource_count (destroy record) |  |  |
| effective_configuration | not_collected |  |  | unavailable (not recorded) | infra.planned.compute (deploy record) |  | no planned infrastructure record (deploy did not reach the plan) |
| execution_start | not_collected |  |  | unavailable (not recorded) | orchestration.executions (smoke records) |  | no orchestration record (the smoke stage did not run or could not read the history) |
| execution_sampling | not_collected |  |  | unavailable (not recorded) | steps.results (task logs (run role)) |  | no step result in the task logs (the steps did not run, or their logs were not readable) |
| functional_tests | not_collected |  |  | unavailable (not recorded) | quality.functional (smoke records) |  | executions or step results missing |
| failure_recovery_tests | not_applicable |  |  | unavailable (not recorded) | AWS Evidence Collector |  | C1 injects no faults; failure and recovery tests belong to C3 |
| evidence_export_before_cleanup | failed | 2026-12-13T17:09:35Z | 2026-12-13T17:09:35Z | unavailable (not recorded) | export stage record | campaign lease window known: --lease-valid-until is missing or invalid (the deploy job's output) | stage outcome: refused |
| cleanup | partial | 2026-12-13T17:10:19Z | 2026-12-13T17:10:25Z | unavailable (not recorded) | destroy stage record |  | stage outcome: recovery |
| post_cleanup_audit | failed | 2026-12-13T17:10:38Z | 2026-12-13T17:10:41Z | unavailable (not recorded) | audit stage record | audit: failure | stage outcome: failure |
| financial_reconciliation | pending |  |  | unavailable (not recorded) | billing (0.8-05) |  | billing is reconciled after the billing period closes |

![timeline](chart-timeline.svg)

## 5. Performance metrics

| name | unit | status | aggregation | interval_s | samples | summary | source | context |
|---|---|---|---|---|---|---|---|---|
| infra.planned.resource_count | count | not_collected | last |  | 0 | unavailable (not collected) | deploy record | infrastructure |
| provision.plan_seconds | s | not_collected | last |  | 0 | unavailable (not collected) | deploy record | infrastructure |
| provision.apply_seconds | s | not_collected | last |  | 0 | unavailable (not collected) | deploy record | infrastructure |
| provision.total_seconds | s | observed | last |  | 0 | 11 s [observed] | deploy record | infrastructure |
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
| cost.infrastructure_hours | h | observed | last |  | 0 | 0.021 h [observed] | report | costs |
| cost.execution_estimate_usd | USD | estimated | last |  | 0 | 1.08 USD [estimated] | report | costs |
| cost.billed_usd | USD | not_collected | last |  | 0 | unavailable (not collected) | not available at the run | costs |
| infra.observed.resource_count | count | observed | last |  | 0 | 0 count [observed] | destroy record | infrastructure |
| cleanup.seconds | s | observed | last |  | 0 | 6 s [observed] | destroy record | cleanup |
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
| started | 2026-12-13T17:10:19Z |
| finished | 2026-12-13T17:10:25Z |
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
| results/execution/audit.json | original | 75a0110eadae892472d5e277d16d9cc3b005d5c524c58d833d997df65087fedb |
| results/execution/deploy.json | original | 38830d09be074834b5a640b72569478a2e98b716efe234630ec1c7a7c49c400a |
| results/execution/destroy.json | original | 500985f82a7e1c37d0b2892d134efae74d39d2cf370623257d860f9cb9fa6e8a |
| results/execution/export.json | original | fdb70d4b29138e399995d5a7d3dfbdb4362a7d2c82cfcd16869d5933f704159e |
| results/execution/indicators.json | original | c8e40678b0d93df727a24ac89f0148209fdf0de1d540f103ae9b1d86edbadd42 |
| results/execution/preflight.json | original | b58be5f1f4605ef049043d415b1e36a1c3a5756489798e975bfb7c58824e049e |
| results/execution/reconcile.json | original | 4b9d0a30219124ed78e9300ece78c4004875383f27f9aa5c472f745f0c6b3a76 |
| results/execution/report.json | original | 0077547e58953c859729fb0c7664bfd3a541f341827fd1dba1d39a1dd830d9e0 |
| results/summary.json | original | ebb73d6b3b04735ed50d46568d25640b2e03f5dfd95ffadd0620ddae633e6c35 |

Transformations:

- tools/evidence/collector.py records -> eef/providers/aws/collectors.py to_cec
