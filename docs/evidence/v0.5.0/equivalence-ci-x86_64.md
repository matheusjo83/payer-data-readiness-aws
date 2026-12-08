<!-- Equivalence workflow run 48151684690 (commit f518b35), artifact equivalence-reports; measured. -->
# Equivalence report: ci 1x x86_64

Result: **EQUIVALENT** (measured). A difference counts against the adapted run only if it does not also occur between two runs of upstream itself (the control, pooled with the other controls of the same workflow run: 3 more, and upstream_variation.json from earlier runs).

Data basis: upstream's CI sequence, whose `make changes` and `cdc-check` simulate changes unseeded on the wall clock. A CI test of the adapters: differences are judged against upstream's run-to-run variation; **not evidence of exact equivalence** (D-48).

| Check | Reference vs adapted | Also between two upstream runs | Unexplained |
|---|---|---|---|
| Step outcomes | same | | - |
| dbt results (384 nodes) | 0 differ | | - |
| Dataset fingerprint (files, legacy tables) | 1 differ | 1 | - |
| Gold relations, EXCEPT ALL | 8 differ | 8 | - |
| Row counts, every relation | 13 differ | 13 | - |
| Values in upstream's reports | 49 differ | 49 | - |

## Steps that fail on both sides for a listed environment reason

- **dq-check**: Upstream's quality history checks read the CI runs of main of the repository the run is in (GITHUB_REPOSITORY, workflow ci.yml) and expect at least two earlier runs of main with quality snapshots; outside upstream's own repository they cannot pass (measured 2026-12-08: same failed checks on both sides). The other dq-check checks are compared through data/quality_check.json.

## Gold relations that differ

| Relation | Rows (ref / adapted) | Only in ref / adapted | Columns that differ | Varies between upstream runs |
|---|---|---|---|---|
| cdc_latency | 6 / 6 | 6 / 6 | changes, inserts, updates, deletes, p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at | yes: changes, inserts, updates, deletes, p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| cdc_slot_lag | 1 / 1 | 1 / 1 | first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb, max_retained_mb, last_retained_mb | yes: first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb, max_retained_mb, last_retained_mb |
| fct_prior_auth_timeliness | 3009 / 3009 | 9 / 9 | requested_at, decided_at, decision_hours | yes: requested_at, decided_at |
| fhir_prior_authorization | 3009 / 3009 | 9 / 9 | resource | yes: resource |
| load_reliability | 46 / 46 | 46 / 46 | total_rows, last_max_rows, avg_seconds, last_load_at | yes: total_rows, last_max_rows, avg_seconds, last_load_at |
| quality_history | 378 / 378 | 378 / 378 | run_at, value | yes: run_at, value |
| quality_runs | 1 / 1 | 1 / 1 | run_at | yes: run_at |
| vd_legacy__prior_auth_summary | 3009 / 3009 | 9 / 9 | requested_at, decided_at | yes: requested_at, decided_at |

## Excluded rows: declared platform differences (tools/equivalence/volatile.json)

- quality_history: 0 (reference) / 0 (adapted) rows excluded; the rest compared exactly

## Declared report differences (tools/equivalence/volatile.json)

- `fhir_prior_auth.json notifications.x_retry_gaps[0]`: Upstream's notification retry gaps (fhir/prior_auth_check.py): wall-clock seconds between delivery attempts, rounded to whole seconds, so a gap near a half second rounds either way (measured run 48144038453, ci arm64: reference 33, adapted 32, control 33 for the 32 s retry). Timing, not an output; the backoff itself stays compared through upstream's own check ('provider Y: retries after 2, 4, 8, 16, 32 and 64 s (backoff)', each gap within -1 to +3 s), which must pass on both sides. Approved 2026-12-08 (D-59).
- `fhir_prior_auth.json notifications.y_retry_gaps[4]`: Upstream's notification retry gaps (fhir/prior_auth_check.py): wall-clock seconds between delivery attempts, rounded to whole seconds, so a gap near a half second rounds either way (measured run 48144038453, ci arm64: reference 33, adapted 32, control 33 for the 32 s retry). Timing, not an output; the backoff itself stays compared through upstream's own check ('provider Y: retries after 2, 4, 8, 16, 32 and 64 s (backoff)', each gap within -1 to +3 s), which must pass on both sides. Approved 2026-12-08 (D-59).
- `fhir_prior_auth.json notifications.y_retry_gaps[5]`: Upstream's notification retry gaps (fhir/prior_auth_check.py): wall-clock seconds between delivery attempts, rounded to whole seconds, so a gap near a half second rounds either way (measured run 48144038453, ci arm64: reference 33, adapted 32, control 33 for the 32 s retry). Timing, not an output; the backoff itself stays compared through upstream's own check ('provider Y: retries after 2, 4, 8, 16, 32 and 64 s (backoff)', each gap within -1 to +3 s), which must pass on both sides. Approved 2026-12-08 (D-59).
- `slot_drill.json checkpoint_method`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json lost_after_switches`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json variant`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json wal_method`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
