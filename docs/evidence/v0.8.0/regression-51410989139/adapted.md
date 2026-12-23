# Regression report (adapted side): v3.9.0 pipeline against v3.10.0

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
| base | adapted | v3.9.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.4} | 44291672 | 44291672 | 44715256 | 44715256 | 423584 | 423584 | yes | yes |
| head | adapted | v3.10.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.21} | 44291672 | 44496824 | 44715296 | 44715296 | 218472 | 218472 | yes | yes |
| control | reference | v3.10.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734392 | 44734392 | 683696 | 683696 | yes | yes |
| head_other | reference | v3.10.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44050696 | 44050696 | 44734464 | 44734464 | 683768 | 683768 | yes | yes |
| side_control | adapted | v3.10.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.4} | 44291672 | 44291672 | 44715232 | 44715232 | 423560 | 423560 | yes | yes |

Distinct readings across these runs (diagnostic): [0.21, 0.4, 0.65].

## E: identity, expected (0)

No difference.

## T: no output change expected (0)

No difference.

## Q: quality metadata, item by item (95)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| quality metric | `cdc / cdc_max_latency_seconds / ` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.9 → 1.97] |
| quality metric | `cdc / cdc_max_latency_seconds / clm_hdr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.9 → 1.97] |
| quality metric | `cdc / cdc_max_latency_seconds / clm_ln` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.9 → 1.97] |
| quality metric | `cdc / cdc_max_latency_seconds / mbr_cnsnt` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.9 → 1.95] |
| quality metric | `cdc / cdc_max_latency_seconds / mbr_mstr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.88 → 1.94] |
| quality metric | `cdc / cdc_max_latency_seconds / pa_req` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.9 → 1.95] |
| quality metric | `cdc / cdc_p50_latency_seconds / clm_hdr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.76 → 1.81] |
| quality metric | `cdc / cdc_p50_latency_seconds / clm_ln` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.76 → 1.81] |
| quality metric | `cdc / cdc_p50_latency_seconds / mbr_cnsnt` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.79 → 1.84] |
| quality metric | `cdc / cdc_p50_latency_seconds / mbr_mstr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.74 → 1.79] |
| quality metric | `cdc / cdc_p50_latency_seconds / pa_req` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.74 → 1.79] |
| quality metric | `cdc / cdc_p95_latency_seconds / ` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.89 → 1.95] |
| quality metric | `cdc / cdc_p95_latency_seconds / clm_hdr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.88 → 1.93] |
| quality metric | `cdc / cdc_p95_latency_seconds / clm_ln` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.88 → 1.93] |
| quality metric | `cdc / cdc_p95_latency_seconds / mbr_cnsnt` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.89 → 1.95] |
| quality metric | `cdc / cdc_p95_latency_seconds / mbr_mstr` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.86 → 1.91] |
| quality metric | `cdc / cdc_p95_latency_seconds / pa_req` | inconclusive | change data capture latency, commit to load, of the change batch (measurements.py: inconclusive) [1.89 → 1.94] |
| quality metric | `load / load_avg_seconds / legacy.cdc.clm_hdr` | natural variation | average load time per source table (measurements.py: natural variation) [0.14 → 0.16] |
| quality metric | `load / load_avg_seconds / legacy.cdc.clm_ln` | natural variation | average load time per source table (measurements.py: natural variation) [0.14 → 0.16] |
| quality metric | `load / load_avg_seconds / legacy.cdc.mbr_cnsnt` | natural variation | average load time per source table (measurements.py: natural variation) [0.14 → 0.16] |
| quality metric | `load / load_avg_seconds / legacy.cdc.mbr_mstr` | natural variation | average load time per source table (measurements.py: natural variation) [0.14 → 0.16] |
| quality metric | `load / load_avg_seconds / legacy.cdc.pa_req` | natural variation | average load time per source table (measurements.py: natural variation) [0.14 → 0.16] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.clm_hdr` | natural variation | average load time per source table (measurements.py: natural variation) [0.09 → 0.1] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.clm_ln` | natural variation | average load time per source table (measurements.py: natural variation) [0.11 → 0.13] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.elig_span` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.mbr_cnsnt` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.mbr_p2p_rvk` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.pa_doc` | natural variation | average load time per source table (measurements.py: natural variation) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / pbm.pbm_pharmacies` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.AllergyIntolerance` | natural variation | average load time per source table (measurements.py: natural variation) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.CareTeam` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.04 → 0.05] |
| quality metric | `load / load_avg_seconds / synthea.Claim` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.4 → 0.44] |
| quality metric | `load / load_avg_seconds / synthea.Condition` | natural variation | average load time per source table (measurements.py: natural variation) [0.08 → 0.1] |
| quality metric | `load / load_avg_seconds / synthea.Device` | natural variation | average load time per source table (measurements.py: natural variation) [0.04 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.DiagnosticReport` | natural variation | average load time per source table (measurements.py: natural variation) [0.42 → 0.51] |
| quality metric | `load / load_avg_seconds / synthea.DocumentReference` | natural variation | average load time per source table (measurements.py: natural variation) [0.35 → 0.39] |
| quality metric | `load / load_avg_seconds / synthea.Encounter` | natural variation | average load time per source table (measurements.py: natural variation) [0.14 → 0.16] |
| quality metric | `load / load_avg_seconds / synthea.ExplanationOfBenefit` | natural variation | average load time per source table (measurements.py: natural variation) [1.1 → 1.21] |
| quality metric | `load / load_avg_seconds / synthea.ImagingStudy` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.Immunization` | natural variation | average load time per source table (measurements.py: natural variation) [0.05 → 0.06] |
| quality metric | `load / load_avg_seconds / synthea.Location` | natural variation | average load time per source table (measurements.py: natural variation) [0.04 → 0.03] |
| quality metric | `load / load_avg_seconds / synthea.Medication` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.04 → 0.05] |
| quality metric | `load / load_avg_seconds / synthea.MedicationAdministration` | natural variation | average load time per source table (measurements.py: natural variation) [0.05 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.MedicationRequest` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.09 → 0.11] |
| quality metric | `load / load_avg_seconds / synthea.Observation` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.6 → 0.63] |
| quality metric | `load / load_avg_seconds / synthea.Procedure` | natural variation | average load time per source table (measurements.py: natural variation) [0.16 → 0.21] |
| quality metric | `load / load_avg_seconds / synthea.Provenance` | natural variation | average load time per source table (measurements.py: natural variation) [0.25 → 0.28] |
| quality metric | `load / load_avg_seconds / synthea.SupplyDelivery` | natural variation | average load time per source table (measurements.py: natural variation) [0.04 → 0.05] |
| quality metric | `load / load_avg_seconds / terminology.icd10cm` | natural variation | average load time per source table (measurements.py: natural variation) [0.76 → 0.81] |
| quality metric | `load / load_avg_seconds / terminology.ndc` | inconclusive | average load time per source table (measurements.py: inconclusive) [0.35 → 0.3] |
| quality metric | `load / load_avg_seconds / terminology.releases` | natural variation | average load time per source table (measurements.py: natural variation) [0.09 → 0.1] |
| quality metric | `performance / dbt_build_seconds / ` | inconclusive | wall time of dbt build (measurements.py: inconclusive) [34.74463701248169 → 39.99834370613098] |
| quality metric | `scale / splink_model_seconds / identity_matches_splink` | natural variation | wall times of the benchmark's steps and Splink models (measurements.py: natural variation) [4.36 → 4.42] |
| quality metric | `scale / splink_model_seconds / identity_pbm_duplicates_splink` | natural variation | wall times of the benchmark's steps and Splink models (measurements.py: natural variation) [4.94 → 4.95] |
| quality metric | `scale / step_min_available_mb / blocking_analysis` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [13926.8 → 13664.2] |
| quality metric | `scale / step_min_available_mb / cdc_incremental_sync` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14044.5 → 13794.9] |
| quality metric | `scale / step_min_available_mb / cdc_initial_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14258.7 → 14162.8] |
| quality metric | `scale / step_min_available_mb / cdc_reconcile` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [13708.6 → 13823.8] |
| quality metric | `scale / step_min_available_mb / change_batch` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14036.6 → 13779.3] |
| quality metric | `scale / step_min_available_mb / dbt_build` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [12413.0 → 11713.9] |
| quality metric | `scale / step_min_available_mb / dbt_incremental` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [13904.5 → 13884.9] |
| quality metric | `scale / step_min_available_mb / dbt_rebuild` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [11888.1 → 11644.7] |
| quality metric | `scale / step_min_available_mb / fhir_terminology_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [13400.4 → 13451.0] |
| quality metric | `scale / step_min_available_mb / pbm` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14423.5 → 14251.2] |
| quality metric | `scale / step_min_available_mb / pbm_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [14440.5 → 14381.9] |
| quality metric | `scale / step_min_available_mb / seed` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [14363.7 → 14210.2] |
| quality metric | `scale / step_peak_rss_mb / blocking_analysis` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [290.3 → 292.4] |
| quality metric | `scale / step_peak_rss_mb / cdc_incremental_sync` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [226.1 → 226.3] |
| quality metric | `scale / step_peak_rss_mb / cdc_initial_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [264.4 → 264.6] |
| quality metric | `scale / step_peak_rss_mb / cdc_reconcile` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [356.8 → 355.0] |
| quality metric | `scale / step_peak_rss_mb / change_batch` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [224.0 → 223.9] |
| quality metric | `scale / step_peak_rss_mb / dbt_build` | accepted change | memory readings of the benchmark process and of the runner (measurements.py: accepted change) [2277.6 → 3008.8] |
| quality metric | `scale / step_peak_rss_mb / dbt_incremental` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [721.2 → 728.9] |
| quality metric | `scale / step_peak_rss_mb / dbt_rebuild` | accepted change | memory readings of the benchmark process and of the runner (measurements.py: accepted change) [2567.2 → 3434.7] |
| quality metric | `scale / step_peak_rss_mb / fhir_terminology_load` | natural variation | memory readings of the benchmark process and of the runner (measurements.py: natural variation) [1448.6 → 1578.5] |
| quality metric | `scale / step_peak_rss_mb / pbm_load` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [205.8 → 202.3] |
| quality metric | `scale / step_peak_rss_mb / seed` | inconclusive | memory readings of the benchmark process and of the runner (measurements.py: inconclusive) [71.9 → 71.5] |
| quality metric | `scale / step_seconds / blocking_analysis` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [0.99 → 0.97] |
| quality metric | `scale / step_seconds / cdc_incremental_sync` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [1.8 → 1.88] |
| quality metric | `scale / step_seconds / cdc_initial_load` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [3.91 → 4.23] |
| quality metric | `scale / step_seconds / cdc_reconcile` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [1.71 → 1.72] |
| quality metric | `scale / step_seconds / dbt_build` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [41.94 → 46.86] |
| quality metric | `scale / step_seconds / dbt_incremental` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [11.72 → 11.22] |
| quality metric | `scale / step_seconds / dbt_rebuild` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [44.7 → 49.57] |
| quality metric | `scale / step_seconds / fhir_terminology_load` | natural variation | wall times of the benchmark's steps and Splink models (measurements.py: natural variation) [8.39 → 8.96] |
| quality metric | `scale / step_seconds / pbm` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [0.38 → 0.36] |
| quality metric | `scale / step_seconds / pbm_load` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [0.76 → 0.86] |
| quality metric | `scale / step_seconds / seed` | natural variation | wall times of the benchmark's steps and Splink models (measurements.py: natural variation) [1.61 → 1.7] |
| quality metric | `scale / total_seconds / ` | inconclusive | wall times of the benchmark's steps and Splink models (measurements.py: inconclusive) [118.4 → 128.9] |
| quality_runs column | `release` | explained | each pipeline's release tag (gold.quality_runs.release, item 8.0): must be exactly the previous pin and the pinned release (expected v3.9.0 and v3.10.0) [['v3.9.0'] → ['v3.10.0']] |
| quality_runs column | `rules_version` | explained | SHA-256 of the dbt project's definitions, computed with upstream's scripts/evidence.py on both checkouts before the run: v3.10.0 adds macros/fhir_reference_contract.sql and rewrites the test assert_fhir_references_resolve; no model or seed changed (expected sha256:e78cc7f67593cc9a67b32a218179cd602d13e49468b1a22a554fc78a02dac9af and sha256:0ca6d874fbd9bcda059105dbaada563dc7bb81ed105269ee60d64a6f167554e4) [['sha256:e78cc7f67593cc9a67b32a218179cd602d13e49468b1a22a554fc78a02dac9af'] → ['sha256:0ca6d874fbd9bcda059105dbaada563dc7bb81ed105269ee60d64a6f167554e4']] |
| quality_runs column | `run_at` | run-to-run variation | when the snapshot was taken (the control run varies in this metric) [['2026-12-23 18:53:11+00'] → ['2026-12-23 18:53:28+00']] |
| scale check | `evidence 1x | the snapshot's release, seeds and rules version` | explained | each pipeline's release tag, v3.9.0 and v3.10.0, and the rules version, the SHA-256 of the dbt project's definitions: sha256:e78cc7f6... and sha256:0ca6d874..., which differ because v3.10.0 adds macros/fhir_reference_contract.sql and rewrites the test assert_fhir_references_resolve (computed on both checkouts, 2026-12-23); no model or seed changed, and the seeds are equal |
| scale check | `history | their release, seeds and rules version in bronze._quality_runs` | explained | each pipeline's release tag, v3.9.0 and v3.10.0, and the rules version, the SHA-256 of the dbt project's definitions: sha256:e78cc7f6... and sha256:0ca6d874..., which differ because v3.10.0 adds macros/fhir_reference_contract.sql and rewrites the test assert_fhir_references_resolve (computed on both checkouts, 2026-12-23); no model or seed changed, and the seeds are equal |
| slot gate | `cdc / slot_max_pending_mb` | diagnostic | gate conditions met on every run; CDC data exact: fingerprint exact and captured CDC content identical on every run (10 tables of the pinned loader, legacy_mbr_p2p_rvk_changes included). slot_max_pending_mb (gold.cdc_slot_lag, the largest of pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn) over the syncs) is a diagnostic, not gated, without a numeric tolerance (A-45): it measures when background writes (the post-load autovacuum and autoanalyze, about 205 KB; an unidentified write of about 22.6 KB) fall against slot creation and sync 2 (docs/evidence/v0.5.0/slot-backlog.md). Not explained and kept documented: the 22.6 KB write and the 2.92 and 3.09 MB readings of v3.5.0 adapted runs 48110763711 and 48118217967 (before the probe) |

## R: everything else (3)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| gold | `cdc_latency` | run-to-run variation | p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| gold | `cdc_slot_lag` | run-to-run variation | first_observed_at, last_observed_at, max_seconds_between_syncs, p95_pending_mb, max_pending_mb |
| gold | `load_reliability` | run-to-run variation | avg_seconds, last_load_at |
