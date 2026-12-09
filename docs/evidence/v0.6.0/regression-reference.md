<!-- Regression workflow run 48193710766 (commit 31800b9), artifact regression-reports; measured. -->
# Regression report (reference side): v3.6.0 pipeline against v3.7.0

Result: **NO REGRESSION** (measured): 0 regression(s), 0 pending, 0 run(s) off the published figures.

Same data on every run (initial dataset, change batch parameters, legacy tables after the batch): **yes**.

Identity lineage: 0 models, `dbt ls` on v3.7.0 (tools/regression/lineage.json).

## Upstream's published identity figures (1x, seed 42, original names)

| Run | Version | Status | Differences |
|---|---|---|---|
| base | v3.6.0 | reproduced | "-" |
| head | v3.7.0 | no published figures | "-" |
| control | v3.7.0 | no published figures | "-" |
| head_other | v3.7.0 | no published figures | "-" |

## Terminology check on the same tables (upstream's terminology-equivalence)

Passed: **yes**.

| Run | Present | Equal | Other model version | Rows (other / this) | Aggregate (other / built) |
|---|---|---|---|---|---|
| base | True | True | v3.7.0 | 189840 / 189840 | 64 / 64 |
| head | True | True | v3.6.0 | 189840 / 189840 | 64 / 64 |
| head_other | True | True | v3.6.0 | 189840 / 189840 | 64 / 64 |

## ExplanationOfBenefit: identity link, key by key

Passed: **yes**. EOBs that differ: 0 (0 only in v3.7.0, 0 only in v3.6.0, 0 changed); unlinked: 0; rows of unchanged EOBs that differ: `fhir_explanation_of_benefit` 0, `fhir_explanation_of_benefit_basis` 0, `vd_legacy__eob_items` 0, `vd_legacy__eob_summary` 0.

| EOB | Cardholder | Change | member_xref base | member_xref head | Linked |
|---|---|---|---|---|---|

## Slot gate: `cdc / slot_max_pending_mb` (conditions met)

gate conditions met on every run; CDC data exact: fingerprint exact and captured CDC content identical on every run (10 tables of the pinned loader, legacy_mbr_p2p_rvk_changes included). slot_max_pending_mb (gold.cdc_slot_lag, the largest of pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn) over the syncs) is a diagnostic, not gated, without a numeric tolerance (A-45): it measures when background writes (the post-load autovacuum and autoanalyze, about 205 KB; an unidentified write of about 22.6 KB) fall against slot creation and sync 2 (docs/evidence/v0.5.0/slot-backlog.md). Not explained and kept documented: the 22.6 KB write and the 2.92 and 3.09 MB readings of v3.5.0 adapted runs 48110763711 and 48118217967 (before the probe)

| Run | Side | Version | Reading (diagnostic) | Slot start | Confirmed before | Consumed | Confirmed after | Backlog loader | Backlog probe | Same point | Confirmed after sync 2 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| base | reference | v3.6.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44031304 | 44031304 | 44715048 | 44715048 | 683744 | 683744 | yes | yes |
| head | reference | v3.7.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734432 | 44734432 | 683736 | 683736 | yes | yes |
| control | reference | v3.7.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734440 | 44734440 | 683744 | 683744 | yes | yes |
| head_other | adapted | v3.7.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.4} | 44291672 | 44291672 | 44715288 | 44715288 | 423616 | 423616 | yes | yes |
| side_control | reference | v3.7.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734440 | 44734440 | 683744 | 683744 | yes | yes |

Distinct readings across these runs (diagnostic): [0.4, 0.65].

## E: identity, expected (0)

No difference.

## T: no output change expected (0)

No difference.

## Q: quality metadata, item by item (147)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| counts | `bronze._quality_metrics` | explained | one row per metric: delta 1; metrics added minus removed: 1 [398 → 399] |
| counts | `gold.quality_history` | explained | one row per metric: delta 1; metrics added minus removed: 1 [398 → 399] |
| quality metric | `cdc / cdc_max_latency_seconds / ` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.4 → 1.68] |
| quality metric | `cdc / cdc_max_latency_seconds / clm_hdr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.4 → 1.68] |
| quality metric | `cdc / cdc_max_latency_seconds / clm_ln` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.4 → 1.68] |
| quality metric | `cdc / cdc_max_latency_seconds / mbr_cnsnt` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.39 → 1.67] |
| quality metric | `cdc / cdc_max_latency_seconds / mbr_mstr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.38 → 1.66] |
| quality metric | `cdc / cdc_max_latency_seconds / pa_req` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.39 → 1.67] |
| quality metric | `cdc / cdc_p50_latency_seconds / clm_hdr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.26 → 1.51] |
| quality metric | `cdc / cdc_p50_latency_seconds / clm_ln` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.26 → 1.51] |
| quality metric | `cdc / cdc_p50_latency_seconds / mbr_cnsnt` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.28 → 1.55] |
| quality metric | `cdc / cdc_p50_latency_seconds / mbr_mstr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.24 → 1.49] |
| quality metric | `cdc / cdc_p50_latency_seconds / pa_req` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.23 → 1.48] |
| quality metric | `cdc / cdc_p95_latency_seconds / ` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.39 → 1.67] |
| quality metric | `cdc / cdc_p95_latency_seconds / clm_hdr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.38 → 1.65] |
| quality metric | `cdc / cdc_p95_latency_seconds / clm_ln` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.37 → 1.65] |
| quality metric | `cdc / cdc_p95_latency_seconds / mbr_cnsnt` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.39 → 1.67] |
| quality metric | `cdc / cdc_p95_latency_seconds / mbr_mstr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.36 → 1.63] |
| quality metric | `cdc / cdc_p95_latency_seconds / pa_req` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.39 → 1.67] |
| quality metric | `cdc / reconcile_mismatched_rows / mbr_p2p_rvk` | explained | CDC reconciliation of the legacy table v3.7.0 adds (item 9.2; scripts/cdc_reconcile.py compares every table of the loader) [None → 0.0] |
| quality metric | `load / load_avg_seconds / legacy.cdc.clm_hdr` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.12] |
| quality metric | `load / load_avg_seconds / legacy.cdc.clm_ln` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.12] |
| quality metric | `load / load_avg_seconds / legacy.cdc.mbr_cnsnt` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.12] |
| quality metric | `load / load_avg_seconds / legacy.cdc.mbr_mstr` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.12] |
| quality metric | `load / load_avg_seconds / legacy.cdc.pa_req` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.12] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.clm_hdr` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.11 → 0.1] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.clm_ln` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.14] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.mbr_cnsnt` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.mbr_mstr` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.mbr_p2p_rvk` | run-to-run variation | average load time per source table (the control run varies in this metric) [None → 0.02] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.pa_req` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.pln` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.04 → 0.05] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.prv` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / pbm.pbm_claims` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.05 → 0.07] |
| quality metric | `load / load_avg_seconds / pbm.pbm_members` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / pbm.pbm_pharmacies` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.AllergyIntolerance` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.CarePlan` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.CareTeam` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.Claim` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.24 → 0.28] |
| quality metric | `load / load_avg_seconds / synthea.Condition` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.06 → 0.07] |
| quality metric | `load / load_avg_seconds / synthea.Device` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.DiagnosticReport` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.25 → 0.29] |
| quality metric | `load / load_avg_seconds / synthea.DocumentReference` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.19 → 0.17] |
| quality metric | `load / load_avg_seconds / synthea.Encounter` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.1 → 0.12] |
| quality metric | `load / load_avg_seconds / synthea.ExplanationOfBenefit` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.61 → 0.78] |
| quality metric | `load / load_avg_seconds / synthea.ImagingStudy` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.05] |
| quality metric | `load / load_avg_seconds / synthea.Immunization` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.Location` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.16] |
| quality metric | `load / load_avg_seconds / synthea.Medication` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.05] |
| quality metric | `load / load_avg_seconds / synthea.MedicationRequest` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.05 → 0.07] |
| quality metric | `load / load_avg_seconds / synthea.Observation` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.3 → 0.34] |
| quality metric | `load / load_avg_seconds / synthea.Organization` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.Practitioner` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.05 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.PractitionerRole` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.Procedure` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.08 → 0.1] |
| quality metric | `load / load_avg_seconds / synthea.Provenance` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.13] |
| quality metric | `load / load_avg_seconds / synthea.SupplyDelivery` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.06] |
| quality metric | `load / load_avg_seconds / terminology.icd10cm` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.61 → 0.68] |
| quality metric | `load / load_avg_seconds / terminology.ndc` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.2 → 0.24] |
| quality metric | `load / load_avg_seconds / terminology.releases` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.1] |
| quality metric | `load / load_failed_runs / legacy.snapshot.mbr_p2p_rvk` | explained | load metrics of the source v3.7.0 adds (legacy mbr_p2p_rvk's CDC snapshot, item 9.2) [None → 0.0] |
| quality metric | `load / load_runs / ` | explained | load runs over all sources: one more source in v3.7.0 (item 9.2); must grow by exactly the new source's runs, verified on gold.load_reliability (delta 1.0; runs of the new load source: 1, verified: True) [45.0 → 46.0] |
| quality metric | `load / load_runs / legacy.snapshot.mbr_p2p_rvk` | explained | load metrics of the source v3.7.0 adds (legacy mbr_p2p_rvk's CDC snapshot, item 9.2) [None → 1.0] |
| quality metric | `load / load_success_rate_pct / legacy.snapshot.mbr_p2p_rvk` | explained | load metrics of the source v3.7.0 adds (legacy mbr_p2p_rvk's CDC snapshot, item 9.2) [None → 100.0] |
| quality metric | `performance / dbt_build_seconds / ` | run-to-run variation | wall time of dbt build (v3.7.0 adds three models and fifteen tests, item 9.2) (the control run varies in this metric) [28.16456937789917 → 36.87821841239929] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:blocking_analysis` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [10.8 → 4.8] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:cdc_incremental_sync` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [5.7 → 0.0] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:cdc_initial_load` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [16.7 → 13.7] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:cdc_reconcile` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [5.2 → None] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_build` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [11.6 → 9.2] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_incremental` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [6.0 → 11.3] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_rebuild` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [10.6 → 12.4] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:fhir_terminology_load` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [2.8 → 11.7] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:blocking_analysis` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [0.1 → 22.1] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:cdc_incremental_sync` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [0.6 → 0.2] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:cdc_initial_load` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [11.8 → 0.1] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:cdc_reconcile` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [19.6 → None] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:dbt_build` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [3.2 → 7.2] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:dbt_incremental` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [0.1 → 2.8] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:dbt_rebuild` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [0.7 → 1.2] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [51.5 → 53.3] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:blocking_analysis` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [35.5 → 31.2] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:cdc_initial_load` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [31.5 → 31.6] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:cdc_reconcile` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [33.7 → None] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:dbt_build` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [48.2 → 49.4] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:dbt_rebuild` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [51.5 → 53.3] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:fhir_terminology_load` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [32.0 → 31.9] |
| quality metric | `scale / container_peak_mem_mb / legacy-db` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [49.6 → 48.5] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:blocking_analysis` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [47.1 → 47.7] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:cdc_incremental_sync` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [47.1 → 47.4] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:cdc_initial_load` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [45.7 → 45.4] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:cdc_reconcile` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [47.4 → None] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:dbt_build` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [47.3 → 48.5] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:dbt_incremental` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [47.5 → 47.8] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:dbt_rebuild` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [49.6 → 47.7] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:fhir_terminology_load` | run-to-run variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (the control run varies in this metric) [45.7 → 45.5] |
| quality metric | `scale / disk_mb / lakehouse_catalog` | explained | size of the catalog database (pg_database_size, page granular: it also differs between head and control by 16 KB in run 48111549901): the metadata rows of the new relations (tables, columns, statistics, file entries) and the quality metric rows inlined in bronze._quality_metrics. Verified per run: every table that stores differently is new in head, or quality metadata whose inlined rows move by exactly the metrics added minus removed (tables that differ: bronze._load_log (rows of the new load source), bronze._quality_metrics (quality metrics added), bronze.legacy_mbr_p2p_rvk_changes (new in head), gold.fhir_p2p_consent_revocation (new in head), gold.fhir_p2p_consent_revocation__dbt_backup (new in head), silver.cdc_current__mbr_p2p_rvk (new in head); catalog relations 235 to 240) [13.0 → 13.1] |
| quality metric | `scale / splink_model_seconds / identity_matches_splink` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [3.35 → 4.3] |
| quality metric | `scale / splink_model_seconds / identity_pbm_duplicates_splink` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [4.04 → 4.61] |
| quality metric | `scale / step_min_available_mb / blocking_analysis` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14059.8 → 14277.9] |
| quality metric | `scale / step_min_available_mb / cdc_incremental_sync` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14151.2 → 14373.9] |
| quality metric | `scale / step_min_available_mb / cdc_initial_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14635.2 → 14583.7] |
| quality metric | `scale / step_min_available_mb / cdc_reconcile` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [13944.5 → 14049.5] |
| quality metric | `scale / step_min_available_mb / change_batch` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14116.7 → 14350.5] |
| quality metric | `scale / step_min_available_mb / dbt_build` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [12624.2 → 12839.4] |
| quality metric | `scale / step_min_available_mb / dbt_incremental` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14186.7 → 14229.2] |
| quality metric | `scale / step_min_available_mb / dbt_rebuild` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [12745.0 → 12785.8] |
| quality metric | `scale / step_min_available_mb / fhir_terminology_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [13660.5 → 13810.5] |
| quality metric | `scale / step_min_available_mb / pbm` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14678.8 → 14582.9] |
| quality metric | `scale / step_min_available_mb / pbm_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14653.2 → 14658.8] |
| quality metric | `scale / step_min_available_mb / seed` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14692.9 → 14555.4] |
| quality metric | `scale / step_peak_rss_mb / blocking_analysis` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [253.9 → 253.6] |
| quality metric | `scale / step_peak_rss_mb / cdc_incremental_sync` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [184.9 → 185.6] |
| quality metric | `scale / step_peak_rss_mb / cdc_initial_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [252.5 → 252.3] |
| quality metric | `scale / step_peak_rss_mb / cdc_reconcile` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [313.8 → 310.5] |
| quality metric | `scale / step_peak_rss_mb / change_batch` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [184.9 → 184.4] |
| quality metric | `scale / step_peak_rss_mb / dbt_build` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [2456.2 → 2436.6] |
| quality metric | `scale / step_peak_rss_mb / dbt_incremental` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [708.5 → 701.7] |
| quality metric | `scale / step_peak_rss_mb / dbt_rebuild` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [2403.5 → 2251.9] |
| quality metric | `scale / step_peak_rss_mb / fhir_terminology_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [1308.1 → 1300.1] |
| quality metric | `scale / step_peak_rss_mb / pbm` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [51.0 → 50.9] |
| quality metric | `scale / step_peak_rss_mb / pbm_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [165.5 → 166.3] |
| quality metric | `scale / step_peak_rss_mb / seed` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [72.1 → 71.9] |
| quality metric | `scale / step_seconds / blocking_analysis` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [0.72 → 0.89] |
| quality metric | `scale / step_seconds / cdc_incremental_sync` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [1.21 → 1.5] |
| quality metric | `scale / step_seconds / cdc_initial_load` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [2.75 → 3.21] |
| quality metric | `scale / step_seconds / cdc_reconcile` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [1.22 → 1.69] |
| quality metric | `scale / step_seconds / change_batch` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [0.52 → 0.62] |
| quality metric | `scale / step_seconds / dbt_build` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [34.5 → 45.13] |
| quality metric | `scale / step_seconds / dbt_incremental` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [8.9 → 11.98] |
| quality metric | `scale / step_seconds / dbt_rebuild` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [36.19 → 46.37] |
| quality metric | `scale / step_seconds / fhir_terminology_load` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [5.63 → 6.9] |
| quality metric | `scale / step_seconds / pbm` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [0.33 → 0.43] |
| quality metric | `scale / step_seconds / pbm_load` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [0.54 → 0.68] |
| quality metric | `scale / step_seconds / seed` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [1.43 → 1.89] |
| quality metric | `scale / total_seconds / ` | run-to-run variation | wall times of the benchmark's steps and Splink models (the control run varies in this metric) [93.9 → 121.3] |
| quality metric | `tests / dbt_models / ` | explained | models v3.7.0 adds, all for one member's Payer-to-Payer consent (item 9.2): stg_legacy__p2p_revocations, cdc_current__mbr_p2p_rvk, fhir_p2p_consent_revocation; dbt ls counts 70 models at v3.6.0 and 73 at v3.7.0, none removed (measured) [70.0 → 73.0] |
| quality metric | `tests / dbt_tests / pass` | explained | tests v3.7.0 adds, all on its three new relations (item 9.2): 15, from accepted_values_cdc_current__mbr_p2p_rvk__op__S__I__U__D to unique_stg_legacy__p2p_revocations_revocation_id; dbt ls counts 304 tests at v3.6.0 and 319 at v3.7.0, none removed (measured) [299.0 → 314.0] |
| quality_runs column | `metrics` | explained | number of metrics in the run's snapshot (delta 1; metrics added minus removed: 1) [['398'] → ['399']] |
| quality_runs column | `release` | explained | each pipeline's release tag (gold.quality_runs.release, item 8.0): must be exactly the previous pin and the pinned release (expected v3.6.0 and v3.7.0) [['v3.6.0'] → ['v3.7.0']] |
| quality_runs column | `rules_version` | explained | the SHA-256 of each pipeline's dbt project definitions (upstream evidence.py rules_version), which v3.7.0 changes: three models, fifteen tests and cdc_latency (item 9.2, git diff v3.6.0 v3.7.0 -- dbt/) [['sha256:b3d15f69412e58af5647f57a4c4ba03d68c239a9652beee8af928ab3abb89252'] → ['sha256:e78cc7f67593cc9a67b32a218179cd602d13e49468b1a22a554fc78a02dac9af']] |
| quality_runs column | `run_at` | run-to-run variation | when the snapshot was taken (the control run varies in this metric) [['2026-12-09 00:15:48+00'] → ['2026-12-09 00:16:47+00']] |
| scale check | `evidence 1x | the snapshot's release, seeds and rules version` | explained | each pipeline's release and rules version (upstream evidence.py rules_version: the SHA-256 of the dbt project's definitions, which v3.7.0 changes: item 9.2's models and tests, and cdc_latency); the seeds are equal |
| scale check | `history | every metric in gold.quality_history` | explained | number of metrics of the run's snapshot in gold.quality_history (delta 1; metrics added minus removed: 1) |
| scale check | `history | their release, seeds and rules version in bronze._quality_runs` | explained | each pipeline's release and rules version (the SHA-256 of its dbt project's definitions, which v3.7.0 changes, item 9.2); the seeds are equal |
| slot gate | `cdc / slot_max_pending_mb` | diagnostic | gate conditions met on every run; CDC data exact: fingerprint exact and captured CDC content identical on every run (10 tables of the pinned loader, legacy_mbr_p2p_rvk_changes included). slot_max_pending_mb (gold.cdc_slot_lag, the largest of pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn) over the syncs) is a diagnostic, not gated, without a numeric tolerance (A-45): it measures when background writes (the post-load autovacuum and autoanalyze, about 205 KB; an unidentified write of about 22.6 KB) fall against slot creation and sync 2 (docs/evidence/v0.5.0/slot-backlog.md). Not explained and kept documented: the 22.6 KB write and the 2.92 and 3.09 MB readings of v3.5.0 adapted runs 48110763711 and 48118217967 (before the probe) |

## R: everything else (10)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| gold | `cdc_latency` | run-to-run variation | p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| gold | `cdc_slot_lag` | run-to-run variation | first_observed_at, last_observed_at, max_seconds_between_syncs |
| gold | `fhir_p2p_consent_revocation` | explained | new in head: a member's revocation published as a Consent (item 9.2) |
| gold | `load_reliability` | explained | the load source v3.7.0 adds: the CDC snapshot of legacy mbr_p2p_rvk (item 9.2, ingestion/cdc_legacy.py TABLES), one load run on each v3.7.0 run (measured, run 48167413252: 45 to 46 sources and log rows, on both sides and in the controls) (rows of legacy.snapshot.mbr_p2p_rvk only in head; every other row equal on source, runs, successful_runs, success_rate_pct, total_rows, last_max_rows) |
| counts | `bronze._load_log` | explained | the load source v3.7.0 adds: the CDC snapshot of legacy mbr_p2p_rvk (item 9.2, ingestion/cdc_legacy.py TABLES), one load run on each v3.7.0 run (measured, run 48167413252: 45 to 46 sources and log rows, on both sides and in the controls) (delta 1; the new source's runs: 1) |
| counts | `bronze.legacy_mbr_p2p_rvk_changes` | explained | the change table of the legacy table v3.7.0 adds (item 9.2, ingestion/cdc_legacy.py TABLES); its content is compared between the runs of v3.7.0 in the slot gate (cdc_new_in_head) |
| counts | `gold.fhir_p2p_consent_revocation` | explained | a member's revocation published as a Consent (item 9.2) |
| counts | `gold.load_reliability` | explained | the load source v3.7.0 adds: the CDC snapshot of legacy mbr_p2p_rvk (item 9.2, ingestion/cdc_legacy.py TABLES), one load run on each v3.7.0 run (measured, run 48167413252: 45 to 46 sources and log rows, on both sides and in the controls) (delta 1; the new source's rows: 1) |
| counts | `silver.cdc_current__mbr_p2p_rvk` | explained | current state of mbr_p2p_rvk from its CDC changes (item 9.2) |
| counts | `silver.stg_legacy__p2p_revocations` | explained | staging of a member's Payer-to-Payer consent revocations, legacy mbr_p2p_rvk (item 9.2) |
