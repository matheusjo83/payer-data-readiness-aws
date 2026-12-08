<!-- Regression workflow run 48157774099 (commit ed6726c), artifact regression-reports; measured. -->
# Regression report (adapted side): v3.5.0 pipeline against v3.6.0

Result: **NO REGRESSION** (measured): 0 regression(s), 0 pending, 0 run(s) off the published figures.

Same data on every run (initial dataset, change batch parameters, legacy tables after the batch): **yes**.

Identity lineage: 22 models, `dbt ls` on v3.6.0 (tools/regression/lineage.json).

## Upstream's published identity figures (1x, seed 42, original names)

| Run | Version | Status | Differences |
|---|---|---|---|
| base | v3.5.0 | reproduced | "-" |
| head | v3.6.0 | reproduced | "-" |
| control | v3.6.0 | reproduced | "-" |
| head_other | v3.6.0 | reproduced | "-" |

## Terminology check on the same tables (upstream's terminology-equivalence)

Passed: **yes**.

| Run | Present | Equal | Other model version | Rows (other / this) | Aggregate (other / built) |
|---|---|---|---|---|---|
| base | True | True | v3.6.0 | 189754 / 189754 | 64 / 64 |
| head | True | True | v3.5.0 | 189840 / 189840 | 64 / 64 |
| head_other | True | True | v3.5.0 | 189840 / 189840 | 64 / 64 |

## ExplanationOfBenefit: identity link, key by key

Passed: **yes**. EOBs that differ: 103 (73 only in v3.6.0, 30 only in v3.5.0, 0 changed); unlinked: 0; rows of unchanged EOBs that differ: `fhir_explanation_of_benefit` 0, `fhir_explanation_of_benefit_basis` 0, `vd_legacy__eob_items` 0, `vd_legacy__eob_summary` 0.

| EOB | Cardholder | Change | member_xref base | member_xref head | Linked |
|---|---|---|---|---|---|
| `PBM0000000065` | `RX000000033` | only in base | M000002610 (linked) | None (review) | yes |
| `PBM0000000066` | `RX000000033` | only in base | M000002610 (linked) | None (review) | yes |
| `PBM0000000067` | `RX000000033` | only in base | M000002610 (linked) | None (review) | yes |
| `PBM0000000068` | `RX000000033` | only in base | M000002610 (linked) | None (review) | yes |
| `PBM0000000117` | `RX000000072` | only in head | None (review) | M000001709 (linked) | yes |
| `PBM0000000118` | `RX000000072` | only in head | None (review) | M000001709 (linked) | yes |
| `PBM0000000119` | `RX000000076` | only in base | M000001549 (linked) | None (review) | yes |
| `PBM0000000545` | `RX000000343` | only in head | None (review) | M000003365 (linked) | yes |
| `PBM0000000546` | `RX000000343` | only in head | None (review) | M000003365 (linked) | yes |
| `PBM0000000547` | `RX000000343` | only in head | None (review) | M000003365 (linked) | yes |
| `PBM0000000575` | `RX000000361` | only in head | None (review) | M000002355 (linked) | yes |
| `PBM0000000700` | `RX000000435` | only in base | M000001924 (linked) | None (review) | yes |
| `PBM0000000701` | `RX000000435` | only in base | M000001924 (linked) | None (review) | yes |
| `PBM0000000987` | `RX000000594` | only in head | None (review) | M000002900 (linked) | yes |
| `PBM0000000988` | `RX000000594` | only in head | None (review) | M000002900 (linked) | yes |
| `PBM0000001078` | `RX000000649` | only in head | None (review) | M000004304 (linked) | yes |
| `PBM0000001444` | `RX000000873` | only in head | None (review) | M000003013 (linked) | yes |
| `PBM0000001486` | `RX000000903` | only in base | M000004685 (linked) | None (review) | yes |
| `PBM0000001553` | `RX000000948` | only in base | M000000179 (linked) | None (review) | yes |
| `PBM0000001583` | `RX000000963` | only in base | M000002262 (linked) | None (review) | yes |
| `PBM0000001584` | `RX000000963` | only in base | M000002262 (linked) | None (review) | yes |
| `PBM0000001673` | `RX000001031` | only in base | M000001584 (linked) | None (review) | yes |
| `PBM0000001689` | `RX000001047` | only in head | None (review) | M000000584 (linked) | yes |
| `PBM0000001857` | `RX000001148` | only in base | M000002551 (linked) | None (review) | yes |
| `PBM0000001858` | `RX000001148` | only in base | M000002551 (linked) | None (review) | yes |
| `PBM0000001859` | `RX000001148` | only in base | M000002551 (linked) | None (review) | yes |
| `PBM0000001961` | `RX000001221` | only in head | None (review) | M000000930 (linked) | yes |
| `PBM0000001962` | `RX000001221` | only in head | None (review) | M000000930 (linked) | yes |
| `PBM0000002078` | `RX000001293` | only in head | None (review) | M000002349 (linked) | yes |
| `PBM0000002079` | `RX000001293` | only in head | None (review) | M000002349 (linked) | yes |
| `PBM0000002080` | `RX000001293` | only in head | None (review) | M000002349 (linked) | yes |
| `PBM0000002132` | `RX000001329` | only in head | None (review) | M000000480 (linked) | yes |
| `PBM0000002133` | `RX000001329` | only in head | None (review) | M000000480 (linked) | yes |
| `PBM0000002223` | `RX000001389` | only in base | M000001754 (linked) | None (review) | yes |
| `PBM0000002224` | `RX000001389` | only in base | M000001754 (linked) | None (review) | yes |
| `PBM0000002225` | `RX000001389` | only in base | M000001754 (linked) | None (review) | yes |
| `PBM0000002226` | `RX000001389` | only in base | M000001754 (linked) | None (review) | yes |
| `PBM0000002252` | `RX000001407` | only in head | None (review) | M000001472 (linked) | yes |
| `PBM0000002253` | `RX000001407` | only in head | None (review) | M000001472 (linked) | yes |
| `PBM0000002254` | `RX000001407` | only in head | None (review) | M000001472 (linked) | yes |
| `PBM0000002255` | `RX000001407` | only in head | None (review) | M000001472 (linked) | yes |
| `PBM0000002350` | `RX000001463` | only in base | M000003647 (linked) | None (review) | yes |
| `PBM0000002484` | `RX000001548` | only in base | M000003318 (linked) | None (review) | yes |
| `PBM0000002485` | `RX000001548` | only in base | M000003318 (linked) | None (review) | yes |
| `PBM0000002486` | `RX000001548` | only in base | M000003318 (linked) | None (review) | yes |
| `PBM0000002487` | `RX000001548` | only in base | M000003318 (linked) | None (review) | yes |
| `PBM0000002811` | `RX000001735` | only in head | None (review) | M000002187 (linked) | yes |
| `PBM0000003054` | `RX000001891` | only in head | None (review) | M000000325 (linked) | yes |
| `PBM0000003055` | `RX000001891` | only in head | None (review) | M000000325 (linked) | yes |
| `PBM0000003056` | `RX000001891` | only in head | None (review) | M000000325 (linked) | yes |
| `PBM0000003057` | `RX000001891` | only in head | None (review) | M000000325 (linked) | yes |
| `PBM0000003366` | `RX000002088` | only in base | M000001981 (linked) | None (review) | yes |
| `PBM0000003367` | `RX000002088` | only in base | M000001981 (linked) | None (review) | yes |
| `PBM0000003669` | `RX000002267` | only in base | M000003657 (linked) | None (review) | yes |
| `PBM0000003977` | `RX000002483` | only in base | M000004596 (linked) | None (review) | yes |
| `PBM0000003978` | `RX000002483` | only in base | M000004596 (linked) | None (review) | yes |
| `PBM0000004153` | `RX000002588` | only in head | None (review) | M000002824 (linked) | yes |
| `PBM0000004154` | `RX000002588` | only in head | None (review) | M000002824 (linked) | yes |
| `PBM0000004155` | `RX000002588` | only in head | None (review) | M000002824 (linked) | yes |
| `PBM0000004156` | `RX000002588` | only in head | None (review) | M000002824 (linked) | yes |
| `PBM0000004868` | `RX000003011` | only in head | None (review) | M000002753 (linked) | yes |
| `PBM0000004869` | `RX000003011` | only in head | None (review) | M000002753 (linked) | yes |
| `PBM0000004870` | `RX000003011` | only in head | None (review) | M000002753 (linked) | yes |
| `PBM0000005019` | `RX000003096` | only in head | None (review) | M000004298 (linked) | yes |
| `PBM0000005020` | `RX000003096` | only in head | None (review) | M000004298 (linked) | yes |
| `PBM0000005021` | `RX000003096` | only in head | None (review) | M000004298 (linked) | yes |
| `PBM0000005053` | `RX000003118` | only in head | None (review) | M000001008 (linked) | yes |
| `PBM0000005054` | `RX000003118` | only in head | None (review) | M000001008 (linked) | yes |
| `PBM0000005055` | `RX000003118` | only in head | None (review) | M000001008 (linked) | yes |
| `PBM0000005056` | `RX000003118` | only in head | None (review) | M000001008 (linked) | yes |
| `PBM0000005066` | `RX000003127` | only in base | M000000378 (linked) | None (review) | yes |
| `PBM0000005143` | `RX000003177` | only in head | None (review) | M000001709 (linked) | yes |
| `PBM0000005144` | `RX000003177` | only in head | None (review) | M000001709 (linked) | yes |
| `PBM0000005145` | `RX000003177` | only in head | None (review) | M000001709 (linked) | yes |
| `PBM0000005168` | `RX000003189` | only in head | None (review) | M000003365 (linked) | yes |
| `PBM0000005169` | `RX000003189` | only in head | None (review) | M000003365 (linked) | yes |
| `PBM0000005170` | `RX000003189` | only in head | None (review) | M000003365 (linked) | yes |
| `PBM0000005171` | `RX000003189` | only in head | None (review) | M000003365 (linked) | yes |
| `PBM0000005172` | `RX000003190` | only in head | None (review) | M000002355 (linked) | yes |
| `PBM0000005179` | `RX000003196` | only in head | None (review) | M000002900 (linked) | yes |
| `PBM0000005188` | `RX000003202` | only in head | None (review) | M000003013 (linked) | yes |
| `PBM0000005189` | `RX000003202` | only in head | None (review) | M000003013 (linked) | yes |
| `PBM0000005190` | `RX000003202` | only in head | None (review) | M000003013 (linked) | yes |
| `PBM0000005195` | `RX000003205` | only in head | None (review) | M000000584 (linked) | yes |
| `PBM0000005196` | `RX000003205` | only in head | None (review) | M000000584 (linked) | yes |
| `PBM0000005200` | `RX000003211` | only in head | None (review) | M000000930 (linked) | yes |
| `PBM0000005204` | `RX000003215` | only in head | None (review) | M000000480 (linked) | yes |
| `PBM0000005210` | `RX000003220` | only in head | None (review) | M000002968 (linked) | yes |
| `PBM0000005211` | `RX000003221` | only in head | None (review) | M000001901 (linked) | yes |
| `PBM0000005212` | `RX000003221` | only in head | None (review) | M000001901 (linked) | yes |
| `PBM0000005214` | `RX000003225` | only in head | None (review) | M000001725 (linked) | yes |
| `PBM0000005215` | `RX000003225` | only in head | None (review) | M000001725 (linked) | yes |
| `PBM0000005220` | `RX000003229` | only in head | None (review) | M000002187 (linked) | yes |
| `PBM0000005221` | `RX000003229` | only in head | None (review) | M000002187 (linked) | yes |
| `PBM0000005222` | `RX000003229` | only in head | None (review) | M000002187 (linked) | yes |
| `PBM0000005224` | `RX000003232` | only in head | None (review) | M000000325 (linked) | yes |
| `PBM0000005225` | `RX000003232` | only in head | None (review) | M000000325 (linked) | yes |
| `PBM0000005244` | `RX000003248` | only in head | None (review) | M000002824 (linked) | yes |
| `PBM0000005263` | `RX000003262` | only in head | None (review) | M000001235 (linked) | yes |
| `PBM0000005271` | `RX000003267` | only in head | None (review) | M000004298 (linked) | yes |
| `PBM0000005272` | `RX000003267` | only in head | None (review) | M000004298 (linked) | yes |
| `PBM0000005273` | `RX000003268` | only in head | None (review) | M000001008 (linked) | yes |
| `PBM0000005274` | `RX000003268` | only in head | None (review) | M000001008 (linked) | yes |

## Slot gate: `cdc / slot_max_pending_mb` (conditions met)

gate conditions met on every run; CDC data exact: fingerprint exact and captured CDC content identical on every run. slot_max_pending_mb (gold.cdc_slot_lag, the largest of pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn) over the syncs) is a diagnostic, not gated, without a numeric tolerance (A-45): it measures when background writes (the post-load autovacuum and autoanalyze, about 205 KB; an unidentified write of about 22.6 KB) fall against slot creation and sync 2 (docs/evidence/v0.5.0/slot-backlog.md). Not explained and kept documented: the 22.6 KB write and the 2.92 and 3.09 MB readings of v3.5.0 adapted runs 48110763711 and 48118217967 (before the probe)

| Run | Side | Version | Reading (diagnostic) | Slot start | Confirmed before | Consumed | Confirmed after | Backlog loader | Backlog probe | Same point | Confirmed after sync 2 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| base | adapted | v3.5.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.4} | 44277536 | 44277536 | 44701184 | 44701184 | 423648 | 423648 | yes | yes |
| head | adapted | v3.6.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.4} | 44277536 | 44277536 | 44701088 | 44701088 | 423552 | 423552 | yes | yes |
| control | reference | v3.6.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44031304 | 44031304 | 44715032 | 44715032 | 683728 | 683728 | yes | yes |
| head_other | reference | v3.6.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.65} | 44031304 | 44031304 | 44715024 | 44715024 | 683720 | 683720 | yes | yes |
| side_control | adapted | v3.6.0 | {"cdc / slot_max_pending_mb / lakehouse_cdc": 0.4} | 44277536 | 44277536 | 44701072 | 44701072 | 423536 | 423536 | yes | yes |

Distinct readings across these runs (diagnostic): [0.4, 0.65].

## E: identity, expected (24)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| gold | `fct_pbm_claims` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `fhir_explanation_of_benefit` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true, "unchanged EOBs identical, every other EOB linked to identity": true} |
| gold | `fhir_explanation_of_benefit_basis` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true, "unchanged EOBs identical, every other EOB linked to identity": true} |
| gold | `fhir_patient` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `fhir_view_parity` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `identity_dedupe_quality` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `identity_eval_metrics` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `identity_match_quality` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `identity_matches_splink` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `identity_pbm_duplicates_splink` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `identity_pr_curve` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `identity_review_queue` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `member_xref` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `pbm_duplicate_pairs` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| gold | `pbm_persons` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true} |
| counts | `gold.fhir_explanation_of_benefit` | expected | as its relation |
| counts | `gold.fhir_explanation_of_benefit_basis` | expected | as its relation |
| counts | `gold.identity_eval_metrics` | expected | as its relation |
| counts | `gold.identity_matches_splink` | expected | as its relation |
| counts | `gold.identity_pbm_duplicates_splink` | expected | as its relation |
| counts | `gold.identity_pr_curve` | expected | as its relation |
| counts | `gold.identity_review_queue` | expected | as its relation |
| counts | `gold.pbm_duplicate_pairs` | expected | as its relation |
| reports | `scale/summary.json [0].candidate_pairs.link` | expected | linkage candidate pairs after blocking with the birth year (item 8.6); the same value as quality metric scale / candidate_pairs / link |

## T: no output change expected (5)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| gold | `terminology_code_check` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true, "same-input terminology equivalence": true, "its input EOBs linked to identity": true} |
| gold | `vd_legacy__eob_items` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true, "unchanged EOBs identical, every other EOB linked to identity": true} |
| gold | `vd_legacy__eob_summary` | expected | {"(a) in the dbt lineage": true, "(b) same on both sides": true, "(c) published figures reproduced": true, "unchanged EOBs identical, every other EOB linked to identity": true} |
| counts | `gold.vd_legacy__eob_items` | expected | as its relation |
| counts | `gold.vd_legacy__eob_summary` | expected | as its relation |

## Q: quality metadata, item by item (125)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| counts | `bronze._quality_metrics` | explained | one row per metric: delta 21; metrics added minus removed: 21 [343 → 364] |
| counts | `gold.quality_history` | explained | one row per metric: delta 21; metrics added minus removed: 21 [343 → 364] |
| quality metric | `cdc / cdc_max_latency_seconds / ` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.29 → 1.3] |
| quality metric | `cdc / cdc_max_latency_seconds / clm_hdr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.29 → 1.3] |
| quality metric | `cdc / cdc_max_latency_seconds / clm_ln` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.29 → 1.3] |
| quality metric | `cdc / cdc_max_latency_seconds / mbr_cnsnt` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.28 → 1.3] |
| quality metric | `cdc / cdc_max_latency_seconds / mbr_mstr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.28 → 1.3] |
| quality metric | `cdc / cdc_max_latency_seconds / pa_req` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.28 → 1.3] |
| quality metric | `cdc / cdc_p50_latency_seconds / clm_hdr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.21 → 1.22] |
| quality metric | `cdc / cdc_p50_latency_seconds / clm_ln` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.21 → 1.22] |
| quality metric | `cdc / cdc_p50_latency_seconds / mbr_cnsnt` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.22 → 1.24] |
| quality metric | `cdc / cdc_p50_latency_seconds / pa_req` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.19 → 1.2] |
| quality metric | `cdc / cdc_p95_latency_seconds / ` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.28 → 1.3] |
| quality metric | `cdc / cdc_p95_latency_seconds / clm_hdr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.27 → 1.29] |
| quality metric | `cdc / cdc_p95_latency_seconds / clm_ln` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.27 → 1.29] |
| quality metric | `cdc / cdc_p95_latency_seconds / mbr_cnsnt` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.28 → 1.3] |
| quality metric | `cdc / cdc_p95_latency_seconds / mbr_mstr` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.26 → 1.28] |
| quality metric | `cdc / cdc_p95_latency_seconds / pa_req` | run-to-run variation | change data capture latency, commit to load, of the change batch (the control run varies in this metric) [1.28 → 1.3] |
| quality metric | `fhir / terminology_codes / unverified` | expected | codes of the PBM pharmacy EOBs identity adds or removes, as counted by gold.terminology_code_check; that model gives the same output as v3.5.0's on the same tables (upstream's terminology-equivalence, this report) (head - base = 43.0; linked EOBs, head minus base: 43) [74674.0 → 74717.0] |
| quality metric | `fhir / terminology_codes / valid` | expected | codes of the PBM pharmacy EOBs identity adds or removes, as counted by gold.terminology_code_check; that model gives the same output as v3.5.0's on the same tables (upstream's terminology-equivalence, this report) (head - base = 43.0; linked EOBs, head minus base: 43) [115080.0 → 115123.0] |
| quality metric | `linkage / dedupe_in_review / splink` | expected | Splink identity figures (items 8.6, 8.7, 8.11: first-name guard, swapped-date level, birth-year blocking, birth date guard); the same figures as condition (c) checks against upstream's published ones [58.0 → 29.0] |
| quality metric | `linkage / dedupe_recall / splink` | expected | Splink identity figures (items 8.6, 8.7, 8.11: first-name guard, swapped-date level, birth-year blocking, birth date guard); the same figures as condition (c) checks against upstream's published ones [0.6702 → 0.9681] |
| quality metric | `linkage / eval_dedupe_cluster_f1 / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9838] |
| quality metric | `linkage / eval_dedupe_cluster_pairwise_f1 / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9838] |
| quality metric | `linkage / eval_dedupe_cluster_pairwise_precision / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 1.0] |
| quality metric | `linkage / eval_dedupe_cluster_pairwise_recall / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9681] |
| quality metric | `linkage / eval_dedupe_cluster_precision / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 1.0] |
| quality metric | `linkage / eval_dedupe_cluster_recall / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9681] |
| quality metric | `linkage / eval_dedupe_pair_f1 / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9838] |
| quality metric | `linkage / eval_dedupe_pair_precision / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 1.0] |
| quality metric | `linkage / eval_dedupe_pair_recall / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9681] |
| quality metric | `linkage / eval_linkage_pair_f1 / deterministic` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9634] |
| quality metric | `linkage / eval_linkage_pair_f1 / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9864] |
| quality metric | `linkage / eval_linkage_pair_precision / deterministic` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.995] |
| quality metric | `linkage / eval_linkage_pair_precision / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 1.0] |
| quality metric | `linkage / eval_linkage_pair_recall / deterministic` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9338] |
| quality metric | `linkage / eval_linkage_pair_recall / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9733] |
| quality metric | `linkage / eval_persons_cluster_f1 / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.985] |
| quality metric | `linkage / eval_persons_cluster_pairwise_f1 / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9859] |
| quality metric | `linkage / eval_persons_cluster_pairwise_precision / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 1.0] |
| quality metric | `linkage / eval_persons_cluster_pairwise_recall / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9721] |
| quality metric | `linkage / eval_persons_cluster_precision / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9972] |
| quality metric | `linkage / eval_persons_cluster_recall / splink` | explained | identity evaluation metrics on evaluation datasets apart from the calibration one (item 8.4: gold.identity_eval_metrics); absent before v3.6.0 [None → 0.9731] |
| quality metric | `linkage / match_in_review / splink` | expected | Splink identity figures (items 8.6, 8.7, 8.11: first-name guard, swapped-date level, birth-year blocking, birth date guard); the same figures as condition (c) checks against upstream's published ones [122.0 → 93.0] |
| quality metric | `linkage / match_recall / splink` | expected | Splink identity figures (items 8.6, 8.7, 8.11: first-name guard, swapped-date level, birth-year blocking, birth date guard); the same figures as condition (c) checks against upstream's published ones [0.9629 → 0.9733] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.clm_ln` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.08 → 0.09] |
| quality metric | `load / load_avg_seconds / legacy.snapshot.elig_span` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.02 → 0.03] |
| quality metric | `load / load_avg_seconds / pbm.pbm_claims` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.05 → 0.06] |
| quality metric | `load / load_avg_seconds / pbm.pbm_members` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.04] |
| quality metric | `load / load_avg_seconds / synthea.Condition` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.06 → 0.07] |
| quality metric | `load / load_avg_seconds / synthea.Device` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.03 → 0.02] |
| quality metric | `load / load_avg_seconds / synthea.DiagnosticReport` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.38 → 0.39] |
| quality metric | `load / load_avg_seconds / synthea.DocumentReference` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.28 → 0.29] |
| quality metric | `load / load_avg_seconds / synthea.Encounter` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.13 → 0.11] |
| quality metric | `load / load_avg_seconds / synthea.MedicationRequest` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.09 → 0.07] |
| quality metric | `load / load_avg_seconds / synthea.Observation` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.51 → 0.48] |
| quality metric | `load / load_avg_seconds / synthea.Provenance` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.21 → 0.22] |
| quality metric | `load / load_avg_seconds / terminology.icd10cm` | run-to-run variation | average load time per source table (the control run varies in this metric) [0.69 → 0.71] |
| quality metric | `performance / dbt_build_seconds / ` | run-to-run variation | wall time of dbt build; v3.6.0 also made the terminology check about 93% faster (item 8.2) and the SQL on FHIR views 48-60% faster (item 8.3) (the control run varies in this metric) [115.50273513793945 → 26.770555019378662] |
| quality metric | `scale / candidate_pairs / link` | expected | linkage blocking with the birth year (item 8.6): rule first_name_canonical+last_name becomes first_name_canonical+last_name+YEAR(birth_date), so its key changes and the later rules add the pairs it no longer covers; the dedupe rules and their candidate pairs are unchanged [75031.0 → 4626.0] |
| quality metric | `scale / candidate_pairs / link:first_name_canonical+last_name` | expected | linkage blocking with the birth year (item 8.6): rule first_name_canonical+last_name becomes first_name_canonical+last_name+YEAR(birth_date), so its key changes and the later rules add the pairs it no longer covers; the dedupe rules and their candidate pairs are unchanged [71357.0 → None] |
| quality metric | `scale / candidate_pairs / link:first_name_canonical+last_name+YEAR(birth_date)` | expected | linkage blocking with the birth year (item 8.6): rule first_name_canonical+last_name becomes first_name_canonical+last_name+YEAR(birth_date), so its key changes and the later rules add the pairs it no longer covers; the dedupe rules and their candidate pairs are unchanged [None → 841.0] |
| quality metric | `scale / candidate_pairs / link:last_name+zip_code` | expected | linkage blocking with the birth year (item 8.6): rule first_name_canonical+last_name becomes first_name_canonical+last_name+YEAR(birth_date), so its key changes and the later rules add the pairs it no longer covers; the dedupe rules and their candidate pairs are unchanged [165.0 → 276.0] |
| quality metric | `scale / disk_mb / lakehouse_catalog` | explained | size of the catalog database (pg_database_size, page granular: it also differs between head and control by 16 KB in run 48111549901): the metadata rows of the new relations (tables, columns, statistics, file entries) and the 21 quality metric rows inlined in bronze._quality_metrics. Verified per run: every table that stores differently is new in head, an identity relation, or quality metadata whose inlined rows move by exactly the metrics added minus removed (tables that differ: bronze._quality_metrics (quality metrics added), gold.identity_eval_metrics (new in head), gold.identity_eval_metrics__dbt_backup (new in head), gold.identity_pr_curve (new in head), gold.identity_pr_curve__dbt_backup (new in head), silver.first_name_nicknames_public (new in head); catalog relations 231 to 235) [12.8 → 13.0] |
| quality metric | `scale / scored_pairs / dedupe` | expected | pairs the two Splink models scored (gold.identity_matches_splink, gold.identity_pbm_duplicates_splink; their row counts move by the same amounts), outputs of the changed identity models (items 8.6, 8.7) [152.0 → 130.0] |
| quality metric | `scale / scored_pairs / link` | expected | pairs the two Splink models scored (gold.identity_matches_splink, gold.identity_pbm_duplicates_splink; their row counts move by the same amounts), outputs of the changed identity models (items 8.6, 8.7) [3701.0 → 3206.0] |
| quality metric | `scale / splink_model_seconds / identity_matches_splink` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [2.53 → 2.95] |
| quality metric | `scale / splink_model_seconds / identity_pbm_duplicates_splink` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [4.55 → 3.35] |
| quality metric | `scale / step_min_available_mb / blocking_analysis` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14253.3 → 13453.3] |
| quality metric | `scale / step_min_available_mb / cdc_incremental_sync` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14197.3 → 13585.8] |
| quality metric | `scale / step_min_available_mb / cdc_initial_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14047.2 → 14053.6] |
| quality metric | `scale / step_min_available_mb / cdc_reconcile` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14043.4 → 13406.6] |
| quality metric | `scale / step_min_available_mb / change_batch` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14250.8 → 13562.0] |
| quality metric | `scale / step_min_available_mb / dbt_build` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [11552.4 → 11834.5] |
| quality metric | `scale / step_min_available_mb / dbt_incremental` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [13804.6 → 13650.9] |
| quality metric | `scale / step_min_available_mb / dbt_rebuild` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [11662.4 → 11931.8] |
| quality metric | `scale / step_min_available_mb / fhir_terminology_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [13254.6 → 13201.7] |
| quality metric | `scale / step_min_available_mb / pbm` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14142.8 → 14036.6] |
| quality metric | `scale / step_min_available_mb / pbm_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14166.2 → 14146.9] |
| quality metric | `scale / step_min_available_mb / seed` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [14107.4 → 13971.6] |
| quality metric | `scale / step_peak_rss_mb / blocking_analysis` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [292.5 → 291.8] |
| quality metric | `scale / step_peak_rss_mb / cdc_incremental_sync` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [223.6 → 225.9] |
| quality metric | `scale / step_peak_rss_mb / cdc_initial_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [252.1 → 243.8] |
| quality metric | `scale / step_peak_rss_mb / cdc_reconcile` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [360.5 → 349.2] |
| quality metric | `scale / step_peak_rss_mb / change_batch` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [222.8 → 220.4] |
| quality metric | `scale / step_peak_rss_mb / dbt_build` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [3297.1 → 2871.3] |
| quality metric | `scale / step_peak_rss_mb / dbt_incremental` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [727.0 → 732.6] |
| quality metric | `scale / step_peak_rss_mb / dbt_rebuild` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [3006.2 → 2585.7] |
| quality metric | `scale / step_peak_rss_mb / fhir_terminology_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [1422.8 → 1556.0] |
| quality metric | `scale / step_peak_rss_mb / pbm` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [50.7 → 50.4] |
| quality metric | `scale / step_peak_rss_mb / pbm_load` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [198.5 → 198.9] |
| quality metric | `scale / step_peak_rss_mb / seed` | run-to-run variation | memory readings of the benchmark process and of the runner (the control run varies in this metric) [71.5 → 71.4] |
| quality metric | `scale / step_seconds / cdc_incremental_sync` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [1.27 → 1.26] |
| quality metric | `scale / step_seconds / cdc_initial_load` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [3.07 → 2.89] |
| quality metric | `scale / step_seconds / change_batch` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [0.33 → 0.35] |
| quality metric | `scale / step_seconds / dbt_build` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [120.78 → 32.48] |
| quality metric | `scale / step_seconds / dbt_incremental` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [7.73 → 8.05] |
| quality metric | `scale / step_seconds / dbt_rebuild` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [126.21 → 33.09] |
| quality metric | `scale / step_seconds / fhir_terminology_load` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [6.66 → 6.8] |
| quality metric | `scale / step_seconds / pbm` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [0.28 → 0.29] |
| quality metric | `scale / step_seconds / pbm_load` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [0.58 → 0.59] |
| quality metric | `scale / step_seconds / seed` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [1.22 → 1.58] |
| quality metric | `scale / total_seconds / ` | run-to-run variation | wall times of the benchmark's steps and Splink models; the dbt steps also faster from items 8.2 and 8.3 (the control run varies in this metric) [270.0 → 89.3] |
| quality metric | `tests / dbt_models / ` | explained | models v3.6.0 adds: identity_eval_metrics and identity_pr_curve (item 8.4); dbt ls counts 68 models at v3.5.0 and 70 at v3.6.0 (measured) [68.0 → 70.0] |
| quality metric | `tests / dbt_tests / pass` | explained | tests v3.6.0 adds, all on new relations: 12 on identity_eval_metrics and identity_pr_curve, assert_identity_eval_consistent among them (item 8.4), 3 on the first_name_nicknames_public seed (item 8.5); dbt ls counts 289 tests at v3.5.0 and 304 at v3.6.0, none removed (measured) [284.0 → 299.0] |
| quality metric | `volume / fhir_explanations_of_benefit / ` | expected | PBM pharmacy EOBs exported only when identity links the cardholder (upstream macros/fhir_explanation_of_benefit.sql) (head - base = 43.0; linked EOBs, head minus base: 43) [29177.0 → 29220.0] |
| quality_runs column | `metrics` | explained | number of metrics in the run's snapshot (delta 21; metrics added minus removed: 21) [['343'] → ['364']] |
| quality_runs column | `release` | explained | columns v3.6.0 adds to gold.quality_runs (upstream dbt/models/marts/quality/quality_runs.sql, items 8.0 and 8.1) [None → ['v3.6.0']] |
| quality_runs column | `rules_version` | explained | columns v3.6.0 adds to gold.quality_runs (upstream dbt/models/marts/quality/quality_runs.sql, items 8.0 and 8.1) [None → ['sha256:b3d15f69412e58af5647f57a4c4ba03d68c239a9652beee8af928ab3abb89252']] |
| quality_runs column | `run_at` | run-to-run variation | when the snapshot was taken (the control run varies in this metric) [['2026-12-08 20:54:36+00'] → ['2026-12-08 20:51:42+00']] |
| quality_runs column | `seeds` | explained | columns v3.6.0 adds to gold.quality_runs (upstream dbt/models/marts/quality/quality_runs.sql, items 8.0 and 8.1) [None → ['{"change_batch": 42, "legacy": 42, "pbm": 42, "synthea": 42, "synthea_clinician": 42}']] |
| scale check | `(group) identity evaluation 1x passed` | explained | every check passed on both runs; moves by checks added minus removed (2 - 1) |
| scale check | `(group) identity evaluation 1x total` | explained | every check passed on both runs; moves by checks added minus removed (2 - 1) |
| scale check | `(summary) passed` | explained | every check passed on both runs; moves by checks added minus removed (2 - 1) |
| scale check | `(summary) total` | explained | every check passed on both runs; moves by checks added minus removed (2 - 1) |
| scale check | `benchmark 1x | link: the pairs each rule adds sum to the running total` | expected | linkage candidate pairs per blocking rule (item 8.6, birth-year blocking); the check passes on both |
| scale check | `dashboard | one row per scale factor, with the snapshot's values` | explained | the dashboard row repeats the run's lakehouse size, linkage candidate pairs and linkage recall, each judged as a quality metric above |
| scale check | `evidence 1x | the snapshot's release, seeds and rules version` | explained | each pipeline's release and rules version (upstream evidence.py rules_version: the SHA-256 of the dbt project's definitions, which v3.6.0 changes); the seeds are equal |
| scale check | `history | every metric in gold.quality_history` | explained | number of metrics of the run's snapshot in gold.quality_history (delta 21; metrics added minus removed: 21) |
| scale check | `history | their release, seeds and rules version in bronze._quality_runs` | explained | each pipeline's release and rules version (the SHA-256 of its dbt project's definitions); the seeds are equal |
| scale check | `identity evaluation 1x | link: one completeness row per blocking rule` | expected | the linkage blocking rule renamed by item 8.6 (first_name_canonical+last_name+YEAR(birth_date)); the check passes on both |
| scale check | `identity evaluation 1x | no evaluation models: a pipeline before item 8.4` | explained | upstream's check for a pipeline without the evaluation models, run only on such a pipeline (v3.5.0) |
| scale check | `identity evaluation 1x | the metrics as the snapshot recorded them` | explained | checks of the evaluation models v3.6.0 adds (item 8.4), run only on a pipeline that has them |
| scale check | `identity evaluation 1x | the precision-recall curves: recall never rises with the threshold` | explained | checks of the evaluation models v3.6.0 adds (item 8.4), run only on a pipeline that has them |
| slot gate | `cdc / slot_max_pending_mb` | diagnostic | gate conditions met on every run; CDC data exact: fingerprint exact and captured CDC content identical on every run. slot_max_pending_mb (gold.cdc_slot_lag, the largest of pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn) over the syncs) is a diagnostic, not gated, without a numeric tolerance (A-45): it measures when background writes (the post-load autovacuum and autoanalyze, about 205 KB; an unidentified write of about 22.6 KB) fall against slot creation and sync 2 (docs/evidence/v0.5.0/slot-backlog.md). Not explained and kept documented: the 22.6 KB write and the 2.92 and 3.09 MB readings of v3.5.0 adapted runs 48110763711 and 48118217967 (before the probe) |

## R: everything else (4)

| Section | Item | Verdict | Detail |
|---|---|---|---|
| gold | `cdc_latency` | run-to-run variation | p50_latency_seconds, p95_latency_seconds, max_latency_seconds, last_commit_at, last_loaded_at |
| gold | `cdc_slot_lag` | run-to-run variation | first_observed_at, last_observed_at, max_seconds_between_syncs |
| gold | `load_reliability` | run-to-run variation | avg_seconds, last_load_at |
| counts | `silver.first_name_nicknames_public` | explained | the public-names scenario's nickname seed (item 8.5, dbt/seeds/first_name_nicknames_public.csv); loaded in every scenario, read by identity_people only when the dbt var name_scenario is public (upstream identity_people.sql), and this run uses original names (exact data: change batch parameters.names) |
