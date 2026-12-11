# Equivalence report: ci-matched 1x x86_64

Result: **NOT SHOWN EQUIVALENT** (measured). A difference counts against the adapted run only if it does not also occur between two runs of upstream itself (the control, pooled with the other controls of the same workflow run: 0 more, and upstream_variation.json from earlier runs).

Data basis: upstream CDC and FHIR publication at 1x, with identical simulator parameters and legacy table fingerprints before and after the batch.

| Check | Reference vs adapted | Also between two upstream runs | Unexplained |
|---|---|---|---|
| Step outcomes | DIFFERENT | | fhir-validate-pdex, fhir-validate-provider |
| dbt results (402 nodes) | 0 differ | | - |
| Dataset fingerprint (files, legacy tables) | 0 differ | 0 | - |
| Gold relations, EXCEPT ALL | 3 differ | 3 | - |
| Row counts, every relation | 0 differ | 0 | - |
| Values in upstream's reports | 44 differ | 33 | fhir_validation_provider-access/summary.json by_resource.Basis.pharmacy.errors, fhir_validation_provider-access/summary.json by_resource.Basis.pharmacy.resources_with_errors, fhir_validation_provider-access/summary.json by_resource.Basis.pharmacy.terminology_unverified, fhir_validation_provider-access/summary.json top_messages[0].count, fhir_validation_provider-access/summary.json top_messages[0].message, fhir_validation_provider-access/summary.json top_messages[0].resource, fhir_validation_provider-access/summary.json top_messages[0].severity, fhir_validation_provider-access/summary.json top_messages[1].count, fhir_validation_provider-access/summary.json top_messages[1].message, fhir_validation_provider-access/summary.json top_messages[1].resource, fhir_validation_provider-access/summary.json top_messages[1].severity |

**The matched upstream repeat control failed its workload checks.**

## Gold relations that differ

| Relation | Rows (ref / adapted) | Only in ref / adapted | Columns that differ | Varies between upstream runs |
|---|---|---|---|---|
| cdc_latency | 5 / 5 | 5 / 5 | p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at | yes: p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| cdc_slot_lag | 1 / 1 | 1 / 1 | first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb, max_retained_mb, last_retained_mb | yes: first_observed_at, last_observed_at, max_seconds_between_syncs, max_pending_mb, max_retained_mb, last_retained_mb |
| load_reliability | 46 / 46 | 46 / 46 | avg_seconds, last_load_at | yes: avg_seconds, last_load_at |

## Excluded rows: declared platform differences (tools/equivalence/volatile.json)

- quality_history: 0 (reference) / 0 (adapted) rows excluded; the rest compared exactly

## Declared report differences (tools/equivalence/volatile.json)

- `slot_drill.json checkpoint_method`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json lost_after_switches`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json variant`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.
- `slot_drill.json wal_method`: The adapted run uses the slot drill adapter (D-28): WAL by pg_logical_emit_message and server checkpoints instead of pg_switch_wal() and CHECKPOINT. It records its method, and the slot is lost after a different number of rounds (measured 72 upstream, 67 adapter, design §5c); alert, loss and recovery are compared through the drill's checks.

## Report values that differ and do not vary between upstream runs

- `fhir_validation_provider-access/summary.json by_resource.Basis.pharmacy.errors`
- `fhir_validation_provider-access/summary.json by_resource.Basis.pharmacy.resources_with_errors`
- `fhir_validation_provider-access/summary.json by_resource.Basis.pharmacy.terminology_unverified`
- `fhir_validation_provider-access/summary.json top_messages[0].count`
- `fhir_validation_provider-access/summary.json top_messages[0].message`
- `fhir_validation_provider-access/summary.json top_messages[0].resource`
- `fhir_validation_provider-access/summary.json top_messages[0].severity`
- `fhir_validation_provider-access/summary.json top_messages[1].count`
- `fhir_validation_provider-access/summary.json top_messages[1].message`
- `fhir_validation_provider-access/summary.json top_messages[1].resource`
- `fhir_validation_provider-access/summary.json top_messages[1].severity`
