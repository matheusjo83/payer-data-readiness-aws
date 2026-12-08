<!-- Workflow run 47989698432 (commit 95b60be), artifacts eq-*; judged with tools/equivalence/compare.py and the committed upstream_variation.json. -->
# Equivalence report: scale 1x x86_64

Result: **EQUIVALENT** (measured). A difference counts against the adapted run only if it does not also occur between two runs of upstream itself (the control, pooled with the other controls of the same workflow run: 3 more, and upstream_variation.json from earlier runs).

| Check | Reference vs adapted | Also between two upstream runs | Unexplained |
|---|---|---|---|
| Step outcomes | same | | - |
| dbt results (0 nodes) | 0 differ | | - |
| Dataset fingerprint (files, legacy tables) | 1 differ | 1 | - |
| Gold relations, EXCEPT ALL | 19 differ | 19 | - |
| Row counts, every relation | 5 differ | 5 | - |
| Values in upstream's reports | 2 differ | 2 | - |

## Gold relations that differ

| Relation | Rows (ref / adapted) | Only in ref / adapted | Columns that differ | Varies between upstream runs |
|---|---|---|---|---|
| cdc_latency | 5 / 5 | 5 / 5 | changes, updates, deletes, p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at | yes: changes, updates, p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| cdc_slot_lag | 1 / 1 | 1 / 1 | first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb, max_retained_mb, last_retained_mb | yes: first_observed_at, last_observed_at, max_seconds_between_syncs |
| dim_member | 5000 / 5000 | 34 / 34 | updated_at | yes: updated_at |
| dq_issue_summary | 7 / 7 | 1 / 1 | population | no |
| fct_claims | 25070 / 25070 | 208 / 208 | claim_id, member_id, provider_id, claim_type, service_from_date, service_to_date, received_date, adjudicated_date, total_charged, total_paid, type_of_bill, institutional_setting, place_of_service_code, days_supply, dispense_as_written_code, refill_number, refills_authorized, updated_at, line_count, lines_charged, lines_paid, plan_id, eligibility_id, days_to_adjudicate | yes: claim_id, member_id, provider_id, claim_type, service_from_date, service_to_date, received_date, adjudicated_date, total_charged, total_paid, network_status, type_of_bill, institutional_setting, place_of_service_code, days_supply, dispense_as_written_code, refill_number, refills_authorized, updated_at, line_count, lines_charged, lines_paid, plan_id, eligibility_id, days_to_adjudicate |
| fct_prior_auth_timeliness | 3058 / 3058 | 145 / 145 | requested_at, decided_at, decision_hours | yes: requested_at, decided_at, decision_hours |
| fhir_explanation_of_benefit | 29185 / 29185 | 208 / 208 | id, resource | yes: id, resource |
| fhir_explanation_of_benefit_basis | 29185 / 29185 | 208 / 208 | id, resource | yes: id, resource |
| fhir_patient | 5000 / 5000 | 34 / 34 | resource | yes: resource |
| fhir_prior_authorization | 3058 / 3058 | 145 / 145 | resource | yes: resource |
| fhir_provider_consent | 138 / 138 | 26 / 26 | resource | yes: resource |
| fhir_view_parity | 8 / 8 | 1 / 1 | view_rows, reference_rows | no |
| load_reliability | 45 / 45 | 45 / 45 | total_rows, last_max_rows, avg_seconds, last_load_at | yes: total_rows, last_max_rows, avg_seconds, last_load_at |
| quality_history | 365 / 343 | 365 / 343 | run_key, run_at, short_commit, source, branch, scenario, metrics_from, area, metric, dimension, value, previous_run_key, previous_value, change | yes: run_key, run_at, short_commit, source, branch, scenario, metrics_from, area, metric, dimension, value, previous_run_key, previous_value, change |
| quality_runs | 1 / 1 | 1 / 1 | run_at, metrics | yes: run_at, metrics |
| terminology_code_check | 74 / 74 | 37 / 37 | resources, occurrences | yes: resources, occurrences |
| vd_legacy__eob_items | 66025 / 66030 | 25 / 30 | eob_id, item_sequence, product_system, product_code, serviced_start, net_amount | yes: eob_id, item_sequence, product_system, product_code, serviced_start, net_amount |
| vd_legacy__eob_summary | 29185 / 29185 | 130 / 130 | eob_id, patient_id, claim_type, created, billable_start, item_count, submitted_amount, paid_amount | yes: eob_id, patient_id, claim_type, outcome, created, billable_start, item_count, submitted_amount, paid_amount |
| vd_legacy__prior_auth_summary | 3058 / 3058 | 145 / 145 | requested_at, decided_at | yes: requested_at, decided_at |

## Accepted because they differed between two upstream runs in earlier workflow runs

(tools/equivalence/upstream_variation.json; not seen in this run's controls)

- gold: dq_issue_summary (runs 47985028014)
- gold: fhir_view_parity (runs 47985028014)
- counts: gold.vd_legacy__eob_items (runs 47985028014)

## Declared report differences (tools/equivalence/volatile.json)

- `scale/check.json checks[25].actual.1x[2]`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
- `scale/check.json checks[25].expected.1x[2]`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
- `scale/summary.json [0].sizes.lakehouse_parquet_files`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
