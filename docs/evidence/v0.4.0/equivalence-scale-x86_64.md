<!-- Equivalence workflow run 48005422504 (commit 8c22a4c), artifact equivalence-reports; measured. -->
# Equivalence report: scale 1x x86_64

Result: **EQUIVALENT** (measured). A difference counts against the adapted run only if it does not also occur between two runs of upstream itself (the control, pooled with the other controls of the same workflow run: 3 more, and upstream_variation.json from earlier runs).

| Check | Reference vs adapted | Also between two upstream runs | Unexplained |
|---|---|---|---|
| Step outcomes | same | | - |
| dbt results (0 nodes) | 0 differ | | - |
| Dataset fingerprint (files, legacy tables) | 1 differ | 1 | - |
| Gold relations, EXCEPT ALL | 19 differ | 19 | - |
| Row counts, every relation | 6 differ | 6 | - |
| Values in upstream's reports | 0 differ | 0 | - |

## Gold relations that differ

| Relation | Rows (ref / adapted) | Only in ref / adapted | Columns that differ | Varies between upstream runs |
|---|---|---|---|---|
| cdc_latency | 5 / 5 | 5 / 5 | changes, updates, deletes, p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at | yes: changes, updates, deletes, p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| cdc_slot_lag | 1 / 1 | 1 / 1 | first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb, max_retained_mb, last_retained_mb | yes: first_observed_at, last_observed_at, max_seconds_between_syncs |
| dim_member | 5000 / 5000 | 34 / 34 | updated_at | yes: updated_at |
| dq_issue_summary | 7 / 7 | 3 / 3 | issue_count, population | yes: population |
| fct_claims | 25070 / 25070 | 207 / 207 | claim_id, member_id, provider_id, claim_type, service_from_date, service_to_date, received_date, adjudicated_date, total_charged, total_paid, network_status, type_of_bill, institutional_setting, place_of_service_code, days_supply, dispense_as_written_code, refill_number, refills_authorized, updated_at, line_count, lines_charged, lines_paid, has_known_member, plan_id, eligibility_id, is_within_eligibility, days_to_adjudicate | yes: claim_id, member_id, provider_id, claim_type, service_from_date, service_to_date, received_date, adjudicated_date, total_charged, total_paid, network_status, type_of_bill, institutional_setting, place_of_service_code, days_supply, dispense_as_written_code, refill_number, refills_authorized, updated_at, line_count, lines_charged, lines_paid, plan_id, eligibility_id, days_to_adjudicate |
| fct_prior_auth_timeliness | 3058 / 3058 | 147 / 147 | requested_at, decided_at, decision_hours, within_timeframe | yes: requested_at, decided_at, decision_hours, within_timeframe |
| fhir_explanation_of_benefit | 29185 / 29186 | 206 / 207 | id, resource | yes: id, resource |
| fhir_explanation_of_benefit_basis | 29185 / 29186 | 206 / 207 | id, resource | yes: id, resource |
| fhir_patient | 5000 / 5000 | 34 / 34 | resource | yes: resource |
| fhir_prior_authorization | 3058 / 3058 | 147 / 147 | resource | yes: resource |
| fhir_provider_consent | 138 / 138 | 26 / 26 | resource | yes: resource |
| fhir_view_parity | 8 / 8 | 2 / 2 | view_rows, reference_rows | yes: view_rows, reference_rows |
| load_reliability | 45 / 45 | 45 / 45 | total_rows, last_max_rows, avg_seconds, last_load_at | yes: total_rows, last_max_rows, avg_seconds, last_load_at |
| quality_history | 369 / 343 | 343 / 343 | run_at, value | yes: run_at, value |
| quality_runs | 1 / 1 | 1 / 1 | run_at, metrics | yes: run_at |
| terminology_code_check | 74 / 74 | 47 / 47 | resources, occurrences | yes: resources, occurrences |
| vd_legacy__eob_items | 66034 / 66033 | 22 / 21 | eob_id, item_sequence, product_system, product_code, serviced_start, net_amount | yes: eob_id, item_sequence, product_system, product_code, serviced_start, net_amount |
| vd_legacy__eob_summary | 29185 / 29186 | 127 / 128 | eob_id, patient_id, claim_type, status, outcome, created, billable_start, item_count, submitted_amount, paid_amount | yes: eob_id, patient_id, claim_type, created, billable_start, item_count, submitted_amount, paid_amount |
| vd_legacy__prior_auth_summary | 3058 / 3058 | 147 / 147 | requested_at, decided_at | yes: requested_at, decided_at |

## Excluded rows: declared platform differences (tools/equivalence/volatile.json)

- quality_history: 26 (reference) / 0 (adapted) rows excluded; the rest compared exactly
- row count bronze._quality_metrics: 369 / 343, a difference of exactly the excluded rows
- row count gold.quality_history: 369 / 343, a difference of exactly the excluded rows

## Declared report differences (tools/equivalence/volatile.json)

- `scale/check.json checks[21].actual.ci-48005422504-1x`: Upstream's history check counts every metric of the run in gold.quality_history; it differs by the container metric rows excluded above (rows.quality_history), whose count is checked exactly.
- `scale/check.json checks[21].expected.ci-48005422504-1x`: Upstream's history check counts every metric of the run in gold.quality_history; it differs by the container metric rows excluded above (rows.quality_history), whose count is checked exactly.
- `scale/check.json checks[25].actual.1x[2]`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
- `scale/check.json checks[25].expected.1x[2]`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
- `scale/summary.json [0].sizes.lakehouse_parquet_files`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
