<!-- Equivalence workflow run 48005422504 (commit 8c22a4c), artifact equivalence-reports; measured. -->
# Equivalence report: ci 1x arm64

Result: **EQUIVALENT** (measured). A difference counts against the adapted run only if it does not also occur between two runs of upstream itself (the control, pooled with the other controls of the same workflow run: 3 more, and upstream_variation.json from earlier runs).

| Check | Reference vs adapted | Also between two upstream runs | Unexplained |
|---|---|---|---|
| Step outcomes | same | | - |
| dbt results (360 nodes) | 0 differ | | - |
| Dataset fingerprint (files, legacy tables) | 0 differ | 0 | - |
| Gold relations, EXCEPT ALL | 8 differ | 8 | - |
| Row counts, every relation | 11 differ | 11 | - |
| Values in upstream's reports | 178 differ | 178 | - |

## Steps that fail on both sides for a listed environment reason

- **fhir-validate-all**: tx.fhir.org (live dependency, ADR 0004) now reports NUBC revenue codes as unknown in CodeSystem version 1.0.0 instead of unverifiable; upstream fixed its classification after v3.5.0 (upstream commit 0188ed6, 2026-12-07, not consumed). Measured 2026-12-08: the same errors on both sides and on both architectures, also locally. Re-check on an upstream upgrade.
- **dq-check**: Upstream's quality history checks read the CI runs of main of the repository the run is in (GITHUB_REPOSITORY, workflow ci.yml) and expect at least two earlier runs of main with quality snapshots; outside upstream's own repository they cannot pass (measured 2026-12-08: same failed checks on both sides). The other dq-check checks are compared through data/quality_check.json.

## Gold relations that differ

| Relation | Rows (ref / adapted) | Only in ref / adapted | Columns that differ | Varies between upstream runs |
|---|---|---|---|---|
| cdc_latency | 6 / 6 | 6 / 6 | changes, inserts, updates, deletes, p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at | yes: changes, inserts, updates, deletes, p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| cdc_slot_lag | 1 / 1 | 1 / 1 | first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb, max_retained_mb, last_retained_mb | yes: first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb, max_retained_mb, last_retained_mb |
| fct_prior_auth_timeliness | 3009 / 3009 | 9 / 9 | requested_at, decided_at, decision_hours | yes: requested_at, decided_at |
| fhir_prior_authorization | 3009 / 3009 | 9 / 9 | resource | yes: resource |
| load_reliability | 46 / 46 | 46 / 46 | total_rows, last_max_rows, avg_seconds, last_load_at | yes: total_rows, last_max_rows, avg_seconds, last_load_at |
| quality_history | 339 / 339 | 339 / 339 | run_at, value | yes: run_at, value |
| quality_runs | 1 / 1 | 1 / 1 | run_at | yes: run_at |
| vd_legacy__prior_auth_summary | 3009 / 3009 | 9 / 9 | requested_at, decided_at | yes: requested_at, decided_at |

## Excluded rows: declared platform differences (tools/equivalence/volatile.json)

- quality_history: 0 (reference) / 0 (adapted) rows excluded; the rest compared exactly

## Declared report differences (tools/equivalence/volatile.json)

- `slot_drill.json checkpoint_method`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json lost_after_switches`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json variant`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json wal_method`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
