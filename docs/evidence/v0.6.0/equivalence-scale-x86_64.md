<!-- Equivalence workflow run 48182766686 (commit 3423bd1), artifact equivalence-reports; measured. -->
# Equivalence report: scale 1x x86_64

Result: **EQUIVALENT** (measured). A difference counts against the adapted run only if it does not also occur between two runs of upstream itself (the control, pooled with the other controls of the same workflow run: 3 more, and upstream_variation.json from earlier runs).

Data basis: upstream's scale benchmark at 1x with its repeatable change batch (seed and as-of); the same initial dataset and the same applied batch on every side, checked exactly (D-48).

| Check | Reference vs adapted | Also between two upstream runs | Unexplained |
|---|---|---|---|
| Step outcomes | same | | - |
| dbt results (0 nodes) | 0 differ | | - |
| Dataset fingerprint (files, legacy tables) | 0 differ | 0 | - |
| Gold relations, EXCEPT ALL | 5 differ | 5 | - |
| Row counts, every relation | 0 differ | 0 | - |
| Values in upstream's reports | 0 differ | 0 | - |

## Same data, exactly (D-48)

Initial dataset (upstream's `dataset.fingerprint`), change batch parameters and the legacy tables after the batch was applied: **identical on every side**.

## Gold relations that differ

| Relation | Rows (ref / adapted) | Only in ref / adapted | Columns that differ | Varies between upstream runs |
|---|---|---|---|---|
| cdc_latency | 5 / 5 | 5 / 5 | p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at | yes: p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| cdc_slot_lag | 1 / 1 | 1 / 1 | first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb, max_retained_mb, last_retained_mb | yes: first_observed_at, last_observed_at, max_seconds_between_syncs |
| load_reliability | 46 / 46 | 46 / 46 | avg_seconds, last_load_at | yes: avg_seconds, last_load_at |
| quality_history | 395 / 369 | 369 / 369 | run_at, value | yes: run_at, value |
| quality_runs | 1 / 1 | 1 / 1 | run_at, metrics | yes: run_at, metrics |

## Excluded rows: declared platform differences (tools/equivalence/volatile.json)

- quality_history: 26 (reference) / 0 (adapted) rows excluded; the rest compared exactly
- row count bronze._quality_metrics: 395 / 369, a difference of exactly the excluded rows
- row count gold.quality_history: 395 / 369, a difference of exactly the excluded rows

## Declared report differences (tools/equivalence/volatile.json)

- `scale/check.json checks[40].actual.ci-48182766686-1x`: Upstream's history check counts every metric of the run in gold.quality_history; it differs by the container metric rows excluded above (rows.quality_history), whose count is checked exactly.
- `scale/check.json checks[40].expected.ci-48182766686-1x`: Upstream's history check counts every metric of the run in gold.quality_history; it differs by the container metric rows excluded above (rows.quality_history), whose count is checked exactly.
- `scale/check.json checks[45].actual.1x[2]`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
- `scale/check.json checks[45].expected.1x[2]`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
- `scale/summary.json [0].sizes.lakehouse_parquet_files`: Upstream counts the lakehouse's Parquet files on the local data path; with the data path on S3 it finds none (0). The adapted run measures the S3 prefix separately as a platform fact (design §5b'). Measured 2026-12-08: 134 / 0 files, scale check passes on both sides.
