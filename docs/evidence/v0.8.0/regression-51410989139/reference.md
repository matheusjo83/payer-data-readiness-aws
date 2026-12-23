# Regression report (reference side): v3.9.0 pipeline against v3.10.0

Result: **NO REGRESSION OF DATA, COUNTS, QUALITY OR BEHAVIOUR; PERFORMANCE: ACCEPTED CHANGES** (measured): 0 regression(s), 0 pending, 0 run(s) off the published figures.

Method 2 (tools/regression/method.json): times, memory and sizes are judged in the measurements report. Accepted changes, not absence of a performance regression: scale / step_peak_rss_mb / dbt_build, scale / step_peak_rss_mb / dbt_rebuild. Inconclusive measurements are no evidence of equal performance.

Same data on every run (initial dataset, change batch parameters, legacy tables after the batch): **yes**.

Identity lineage: 0 models, `dbt ls` on v3.10.0 (tools/regression/lineage.json).

## Upstream's published identity figures (1x, seed 42, original names)

| Run | Version | Status | Differences |
|---|---|---|---|
| base | v3.9.0 | no published figures | "-" |
| head | v3.10.0 | no published figures | "-" |
| control | v3.10.0 | no published figures | "-" |
| head_other | v3.10.0 | no published figures | "-" |

## Terminology check on the same tables (upstream's terminology-equivalence)

Passed: **yes**.

| Run | Present | Equal | Other model version | Rows (other / this) | Aggregate (other / built) |
|---|---|---|---|---|---|
| base | True | True | v3.10.0 | 189840 / 189840 | 64 / 64 |
| head | True | True | v3.9.0 | 189840 / 189840 | 64 / 64 |
| head_other | True | True | v3.9.0 | 189840 / 189840 | 64 / 64 |

## ExplanationOfBenefit: identity link, key by key

Passed: **yes**. EOBs that differ: 0 (0 only in v3.10.0, 0 only in v3.9.0, 0 changed); unlinked: 0; rows of unchanged EOBs that differ: `fhir_explanation_of_benefit` 0, `fhir_explanation_of_benefit_basis` 0, `vd_legacy__eob_items` 0, `vd_legacy__eob_summary` 0.

| EOB | Cardholder | Change | member_xref base | member_xref head | Linked |
|---|---|---|---|---|---|

## Slot gate: `cdc / slot_max_pending_mb` (conditions met)

gate conditions met on every run; CDC data exact: fingerprint exact and captured CDC content identical on every run (10 tables of the pinned loader, legacy_mbr_p2p_rvk_changes included). slot_max_pending_mb (gold.cdc_slot_lag, the largest of pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn) over the syncs) is a diagnostic, not gated, without a numeric tolerance (A-45): it measures when background writes (the post-load autovacuum and autoanalyze, about 205 KB; an unidentified write of about 22.6 KB) fall against slot creation and sync 2 (docs/evidence/v0.5.0/slot-backlog.md). Not explained and kept documented: the 22.6 KB write and the 2.92 and 3.09 MB readings of v3.5.0 adapted runs 48110763711 and 48118217967 (before the probe)

| Run | Side | Version | Reading (diagnostic) | Slot start | Confirmed before | Consumed | Confirmed after | Backlog loader | Backlog probe | Same point | Confirmed after sync 2 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| base | reference | v3.9.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734344 | 44734344 | 683648 | 683648 | yes | yes |
| head | reference | v3.10.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734464 | 44734464 | 683768 | 683768 | yes | yes |
| control | reference | v3.10.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734392 | 44734392 | 683696 | 683696 | yes | yes |
| head_other | adapted | v3.10.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.21} | 44291672 | 44496824 | 44715296 | 44715296 | 218472 | 218472 | yes | yes |
| side_control | reference | v3.10.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734392 | 44734392 | 683696 | 683696 | yes | yes |

Distinct readings across these runs (diagnostic): [0.21, 0.65].

## E: identity, expected (0)

No difference.

## T: no output change expected (0)

No difference.

## Q: quality metadata, item by item (136)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| quality metric | `cdc / cdc_max_latency_seconds / ` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.07 → 1.71] |
| quality metric | `cdc / cdc_max_latency_seconds / clm_hdr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.07 → 1.71] |
| quality metric | `cdc / cdc_max_latency_seconds / clm_ln` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.07 → 1.71] |
| quality metric | `cdc / cdc_max_latency_seconds / mbr_cnsnt` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.06 → 1.71] |
| quality metric | `cdc / cdc_max_latency_seconds / mbr_mstr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.06 → 1.69] |
| quality metric | `cdc / cdc_max_latency_seconds / pa_req` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.06 → 1.71] |
| quality metric | `cdc / cdc_p50_latency_seconds / clm_hdr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [0.98 → 1.53] |
| quality metric | `cdc / cdc_p50_latency_seconds / clm_ln` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [0.98 → 1.53] |
| quality metric | `cdc / cdc_p50_latency_seconds / mbr_cnsnt` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.0 → 1.57] |
| quality metric | `cdc / cdc_p50_latency_seconds / mbr_mstr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [0.97 → 1.51] |
| quality metric | `cdc / cdc_p50_latency_seconds / pa_req` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [0.97 → 1.5] |
| quality metric | `cdc / cdc_p95_latency_seconds / ` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.06 → 1.7] |
| quality metric | `cdc / cdc_p95_latency_seconds / clm_hdr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.05 → 1.68] |
| quality metric | `cdc / cdc_p95_latency_seconds / clm_ln` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.05 → 1.68] |
| quality metric | `cdc / cdc_p95_latency_seconds / mbr_cnsnt` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.06 → 1.7] |
| quality metric | `cdc / cdc_p95_latency_seconds / mbr_mstr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.04 → 1.65] |
| quality metric | `cdc / cdc_p95_latency_seconds / pa_req` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.06 → 1.7] |
| quality metric | `load / load_avg_seconds / legacy.cdc.clm_hdr` | natural variation | average load time per source table (measurements.py: natural variation) [0.09 → 0.13] |
| quality metric | `load / load_avg_seconds / legacy.cdc.clm_ln` | natural variation | average load time per source table (measurements.py: natural variation) [0.09 → 0.13] |
| quality metric | `load / load_avg_seconds / legacy.cdc.mbr_cnsnt` | natural variation | average load time per source table (measurements.py: natural variation) [0.09 → 0.13] |
| quality metric | `load / load_avg_seconds / legacy.cdc.mbr_mstr` | natural variation | average load time per source table (measurements.py: natural variation) [0.09 → 0.13] |
| quality metric | `load / load_avg_seconds / legacy.cdc.pa_req` | natural variation | average load time per source table (measurements.py: natural variation) [0.09 → 0.13] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.clm_hdr` | natural variation | average load time per source table (measurements.py: natural variation) [0.07 → 0.1] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.clm_ln` | natural variation | average load time per source table (measurements.py: natural variation) [0.08 → 0.13] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.elig_span` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.mbr_cnsnt` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.mbr_mstr` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.02 → 0.04] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.pa_req` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.02 → 0.04] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.pln` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.05] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.prv` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / pbm.pbm_claims` | natural variation | average load time per source table (measurements.py: natural variation) [0.05 → 0.07] |
| quality metric | `load / load_avg_seconds / pbm.pbm_members` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / pbm.truth` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.AllergyIntolerance` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.CarePlan` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.CareTeam` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.Claim` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.22 → 0.28] |
| quality metric | `load / load_avg_seconds / synthea.Condition` | natural variation | average load time per source table (measurements.py: natural variation) [0.06 → 0.07] |
| quality metric | `load / load_avg_seconds / synthea.Device` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.DiagnosticReport` | natural variation | average load time per source table (measurements.py: natural variation) [0.23 → 0.29] |
| quality metric | `load / load_avg_seconds / synthea.DocumentReference` | natural variation | average load time per source table (measurements.py: natural variation) [0.19 → 0.17] |
| quality metric | `load / load_avg_seconds / synthea.Encounter` | natural variation | average load time per source table (measurements.py: natural variation) [0.11 → 0.15] |
| quality metric | `load / load_avg_seconds / synthea.ExplanationOfBenefit` | natural variation | average load time per source table (measurements.py: natural variation) [0.57 → 0.78] |
| quality metric | `load / load_avg_seconds / synthea.ImagingStudy` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.Immunization` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.06] |
| quality metric | `load / load_avg_seconds / synthea.Medication` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.MedicationAdministration` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.05] |
| quality metric | `load / load_avg_seconds / synthea.MedicationRequest` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.06 → 0.08] |
| quality metric | `load / load_avg_seconds / synthea.Observation` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.26 → 0.37] |
| quality metric | `load / load_avg_seconds / synthea.Organization` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.Practitioner` | natural variation | average load time per source table (measurements.py: natural variation) [0.04 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.PractitionerRole` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.Procedure` | natural variation | average load time per source table (measurements.py: natural variation) [0.11 → 0.12] |
| quality metric | `load / load_avg_seconds / synthea.Provenance` | natural variation | average load time per source table (measurements.py: natural variation) [0.11 → 0.18] |
| quality metric | `load / load_avg_seconds / synthea.SupplyDelivery` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / terminology.icd10cm` | natural variation | average load time per source table (measurements.py: natural variation) [0.63 → 0.69] |
| quality metric | `load / load_avg_seconds / terminology.ndc` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.18 → 0.25] |
| quality metric | `load / load_avg_seconds / terminology.releases` | natural variation | average load time per source table (measurements.py: natural variation) [0.07 → 0.1] |
| quality metric | `performance / dbt_build_seconds / ` | inconclusive | wall time of dbt build (measurements.py: inconclusive) [26.30836796760559 → 42.02001070976257] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:blocking_analysis` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [6.8 → None] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:cdc_incremental_sync` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [None → 0.0] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:cdc_initial_load` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [13.7 → 21.5] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_build` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [7.1 → 10.5] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_incremental` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [19.3 → 6.7] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_rebuild` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [11.4 → 10.1] |
| quality metric | `scale / container_mean_cpu_pct / lakehouse-catalog:fhir_terminology_load` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [8.4 → 5.9] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:blocking_analysis` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [9.1 → None] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:cdc_incremental_sync` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [None → 0.8] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:cdc_initial_load` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [4.3 → 0.1] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:dbt_build` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [5.2 → 7.0] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:dbt_incremental` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [0.1 → 3.1] |
| quality metric | `scale / container_mean_cpu_pct / legacy-db:dbt_rebuild` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [1.6 → 1.2] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [52.1 → 52.4] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:blocking_analysis` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [29.5 → None] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:cdc_incremental_sync` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [None → 31.4] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:cdc_initial_load` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [34.9 → 31.5] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:dbt_build` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [46.8 → 49.6] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:dbt_incremental` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [46.2 → 38.0] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:dbt_rebuild` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [52.1 → 52.4] |
| quality metric | `scale / container_peak_mem_mb / lakehouse-catalog:fhir_terminology_load` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [27.4 → 31.7] |
| quality metric | `scale / container_peak_mem_mb / legacy-db` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [49.1 → 50.4] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:blocking_analysis` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [49.1 → None] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:cdc_incremental_sync` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [None → 47.3] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:cdc_initial_load` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [45.4 → 45.9] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:dbt_build` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [47.4 → 50.4] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:dbt_incremental` | inconclusive | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: inconclusive) [47.2 → 47.6] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:dbt_rebuild` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [48.0 → 47.8] |
| quality metric | `scale / container_peak_mem_mb / legacy-db:fhir_terminology_load` | natural variation | docker stats readings of the two database containers; upstream's sampler polls about once a second (scripts/scale_benchmark.py DockerSampler), so a step shorter than that (change_batch, blocking_analysis) has a reading only when a poll fell inside it (measurements.py: natural variation) [45.4 → 45.5] |
| quality metric | `scale / disk_mb / lakehouse_catalog` | explained | size of the catalog database (pg_database_size, page granular: it also differs between head and control by 16 KB in run 48111549901): the metadata rows of the new relations (tables, columns, statistics, file entries) and the quality metric rows inlined in bronze._quality_metrics. Verified per run: every table that stores differently is new in head, or quality metadata whose inlined rows move by exactly the metrics added minus removed (tables that differ: ; catalog relations 240 to 240) [13.1 → 13.0] |
| quality metric | `scale / disk_mb / lakehouse_parquet` | natural variation | size of the lakehouse's Parquet files (measurements.py: natural variation) [269.5 → 269.3] |
| quality metric | `scale / splink_model_seconds / identity_matches_splink` | natural variation | wall times of the benchmark's steps and Splink models (measurements.py: natural variation) [3.23 → 4.26] |
| quality metric | `scale / splink_model_seconds / identity_pbm_duplicates_splink` | natural variation | wall times of the benchmark's steps and Splink models (measurements.py: natural variation) [3.83 → 4.61] |
| quality metric | `scale / step_min_available_mb / blocking_analysis` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [13905.7 → 14085.5] |
| quality metric | `scale / step_min_available_mb / cdc_incremental_sync` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14037.0 → 14241.9] |
| quality metric | `scale / step_min_available_mb / cdc_initial_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14250.3 → 14660.6] |
| quality metric | `scale / step_min_available_mb / cdc_reconcile` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [13963.8 → 13862.1] |
| quality metric | `scale / step_min_available_mb / change_batch` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [13983.8 → 14186.9] |
| quality metric | `scale / step_min_available_mb / dbt_build` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [12708.5 → 12396.8] |
| quality metric | `scale / step_min_available_mb / dbt_incremental` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [13966.0 → 14210.7] |
| quality metric | `scale / step_min_available_mb / dbt_rebuild` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [12579.3 → 12288.7] |
| quality metric | `scale / step_min_available_mb / fhir_terminology_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [13392.9 → 13468.0] |
| quality metric | `scale / step_min_available_mb / pbm` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14415.8 → 14716.9] |
| quality metric | `scale / step_min_available_mb / pbm_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14271.0 → 14673.4] |
| quality metric | `scale / step_min_available_mb / seed` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [14405.6 → 14669.2] |
| quality metric | `scale / step_peak_rss_mb / blocking_analysis` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [252.1 → 253.7] |
| quality metric | `scale / step_peak_rss_mb / cdc_incremental_sync` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [188.4 → 186.2] |
| quality metric | `scale / step_peak_rss_mb / cdc_initial_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [236.0 → 236.4] |
| quality metric | `scale / step_peak_rss_mb / cdc_reconcile` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [314.1 → 300.4] |
| quality metric | `scale / step_peak_rss_mb / change_batch` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [182.9 → 183.8] |
| quality metric | `scale / step_peak_rss_mb / dbt_build` | accepted change | memory readings of the benchmark process and of the runner (measurements.py: accepted change) [2437.3 → 2759.4] |
| quality metric | `scale / step_peak_rss_mb / dbt_incremental` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [686.5 → 687.8] |
| quality metric | `scale / step_peak_rss_mb / dbt_rebuild` | accepted change | memory readings of the benchmark process and of the runner (measurements.py: accepted change) [2583.4 → 2835.5] |
| quality metric | `scale / step_peak_rss_mb / fhir_terminology_load` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [1394.9 → 1493.3] |
| quality metric | `scale / step_peak_rss_mb / pbm` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [51.0 → 51.2] |
| quality metric | `scale / step_peak_rss_mb / pbm_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [161.5 → 163.3] |
| quality metric | `scale / step_peak_rss_mb / seed` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [71.9 → 72.0] |
| quality metric | `scale / step_seconds / blocking_analysis` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [0.62 → 0.89] |
| quality metric | `scale / step_seconds / cdc_incremental_sync` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [1.04 → 1.53] |
| quality metric | `scale / step_seconds / cdc_initial_load` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [2.18 → 3.04] |
| quality metric | `scale / step_seconds / cdc_reconcile` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [1.14 → 1.64] |
| quality metric | `scale / step_seconds / change_batch` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [0.33 → 0.64] |
| quality metric | `scale / step_seconds / dbt_build` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [32.34 → 50.27] |
| quality metric | `scale / step_seconds / dbt_incremental` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [8.2 → 12.45] |
| quality metric | `scale / step_seconds / dbt_rebuild` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [32.82 → 52.7] |
| quality metric | `scale / step_seconds / fhir_terminology_load` | natural variation | wall times of the benchmark's steps and Splink models (measurements.py: natural variation) [5.29 → 7.04] |
| quality metric | `scale / step_seconds / pbm` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [0.28 → 0.43] |
| quality metric | `scale / step_seconds / pbm_load` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [0.5 → 0.67] |
| quality metric | `scale / step_seconds / seed` | natural variation | wall times of the benchmark's steps and Splink models (measurements.py: natural variation) [1.16 → 1.88] |
| quality metric | `scale / total_seconds / ` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [85.9 → 133.2] |
| quality_runs column | `release` | explained | each pipeline's release tag (gold.quality_runs.release, item 8.0): must be exactly the previous pin and the pinned release (expected v3.9.0 and v3.10.0) [['v3.9.0'] → ['v3.10.0']] |
| quality_runs column | `rules_version` | explained | SHA-256 of the dbt project's definitions, computed with upstream's scripts/evidence.py on both checkouts before the run: v3.10.0 adds macros/fhir_reference_contract.sql and rewrites the test assert_fhir_references_resolve; no model or seed changed (expected sha256:e78cc7f67593cc9a67b32a218179cd602d13e49468b1a22a554fc78a02dac9af and sha256:0ca6d874fbd9bcda059105dbaada563dc7bb81ed105269ee60d64a6f167554e4) [['sha256:e78cc7f67593cc9a67b32a218179cd602d13e49468b1a22a554fc78a02dac9af'] → ['sha256:0ca6d874fbd9bcda059105dbaada563dc7bb81ed105269ee60d64a6f167554e4']] |
| quality_runs column | `run_at` | run-to-run variation | when the snapshot was taken (the control run varies in this metric) [['2026-12-23 18:52:41+00'] → ['2026-12-23 18:54:01+00']] |
| scale check | `dashboard | one row per scale factor, with the snapshot's values` | explained | the dashboard row repeats the run's lakehouse size, linkage candidate pairs and linkage recall, each judged as a quality metric above |
| scale check | `evidence 1x | the snapshot's release, seeds and rules version` | explained | each pipeline's release tag, v3.9.0 and v3.10.0, and the rules version, the SHA-256 of the dbt project's definitions: sha256:e78cc7f6... and sha256:0ca6d874..., which differ because v3.10.0 adds macros/fhir_reference_contract.sql and rewrites the test assert_fhir_references_resolve (computed on both checkouts, 2026-12-23); no model or seed changed, and the seeds are equal |
| scale check | `history | their release, seeds and rules version in bronze._quality_runs` | explained | each pipeline's release tag, v3.9.0 and v3.10.0, and the rules version, the SHA-256 of the dbt project's definitions: sha256:e78cc7f6... and sha256:0ca6d874..., which differ because v3.10.0 adds macros/fhir_reference_contract.sql and rewrites the test assert_fhir_references_resolve (computed on both checkouts, 2026-12-23); no model or seed changed, and the seeds are equal |
| slot gate | `cdc / slot_max_pending_mb` | diagnostic | gate conditions met on every run; CDC data exact: fingerprint exact and captured CDC content identical on every run (10 tables of the pinned loader, legacy_mbr_p2p_rvk_changes included). slot_max_pending_mb (gold.cdc_slot_lag, the largest of pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn) over the syncs) is a diagnostic, not gated, without a numeric tolerance (A-45): it measures when background writes (the post-load autovacuum and autoanalyze, about 205 KB; an unidentified write of about 22.6 KB) fall against slot creation and sync 2 (docs/evidence/v0.5.0/slot-backlog.md). Not explained and kept documented: the 22.6 KB write and the 2.92 and 3.09 MB readings of v3.5.0 adapted runs 48110763711 and 48118217967 (before the probe) |

## R: everything else (3)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| gold | `cdc_latency` | run-to-run variation | p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| gold | `cdc_slot_lag` | run-to-run variation | first_observed_at, last_observed_at, max_seconds_between_syncs |
| gold | `load_reliability` | run-to-run variation | avg_seconds, last_load_at |
