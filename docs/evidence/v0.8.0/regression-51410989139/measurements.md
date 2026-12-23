# Measurements between versions (regression method 2, D-113)

Result: **NOTHING BLOCKS**. 0 proven regression, 0 measurable change, adverse, 0 over the accepted bound, 0 inconclusive, evidence missing, 2 accepted change, 79 inconclusive, 0 measurable change, favourable, 65 natural variation.

Per side: one run of the previous version, the evaluated run and 5 controls of the pinned one. Gap: distance of the previous version outside those six, in spreads of the controls; clear 0.5, strong 1.0, extreme 3.0. Positive is worse. Inconclusive does not block and is no evidence of equal performance: these runs cannot tell the version from chance.

- Condition that differs between machines: cpu_model: AMD EPYC 7763 64-Core Processor, AMD EPYC 9V45 96-Core Processor, AMD EPYC 9V74 80-Core Processor, INTEL(R) XEON(R) PLATINUM 8573C, Intel(R) Xeon(R) 6975P-C, Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz
- Condition that differs between machines: kernel: 7.0.0-1018-aws, 7.0.0-1020-azure
- Condition that differs between machines: memory_gb: 15.3, 15.6

## Accepted change (2)

| Item | Side | Previous | Evaluated | Controls: min, median, max | MAD | Median ratio | Gap | Smallest separation seen |
|---|---|---:|---:|---|---:|---:|---:|---:|
| `scale / step_peak_rss_mb / dbt_build` | reference | 2437 | 2759 | 2774, 2805, 3075 | 31.6 | 1.151 | 1.20 | 5.3% |
| `scale / step_peak_rss_mb / dbt_build` | adapted | 2278 | 3009 | 2977, 3081, 3230 | 42.2 | 1.353 | 3.28 | 4.2% |
| `scale / step_peak_rss_mb / dbt_build` | D-114: measured as proven regression; largest run against the previous version: reference 1.262, adapted 1.418; bound 1.5 | | | | | | | |
| `scale / step_peak_rss_mb / dbt_rebuild` | reference | 2583 | 2836 | 2781, 2933, 3124 | 83.6 | 1.135 | 0.63 | 6.0% |
| `scale / step_peak_rss_mb / dbt_rebuild` | adapted | 2567 | 3435 | 2937, 3055, 3337 | 87 | 1.190 | 1.06 | 6.6% |
| `scale / step_peak_rss_mb / dbt_rebuild` | D-114: measured as measurable change, adverse; largest run against the previous version: reference 1.209, adapted 1.338; bound 1.5 | | | | | | | |

## Inconclusive (79)

| Item | Side | Previous | Evaluated | Controls: min, median, max | MAD | Median ratio | Gap | Smallest separation seen |
|---|---|---:|---:|---|---:|---:|---:|---:|
| `cdc / cdc_max_latency_seconds / ` | reference | 1.07 | 1.71 | 1.09, 1.69, 1.84 | 0.15 | 1.574 | 0.04 | 29.7% |
| `cdc / cdc_max_latency_seconds / ` | adapted | 1.9 | 1.97 | 1.27, 1.33, 1.92 | 0.06 | 0.702 | 0.00 | 22.8% |
| `cdc / cdc_max_latency_seconds / clm_hdr` | reference | 1.07 | 1.71 | 1.09, 1.69, 1.84 | 0.15 | 1.574 | 0.04 | 29.7% |
| `cdc / cdc_max_latency_seconds / clm_hdr` | adapted | 1.9 | 1.97 | 1.27, 1.33, 1.92 | 0.06 | 0.702 | 0.00 | 22.8% |
| `cdc / cdc_max_latency_seconds / clm_ln` | reference | 1.07 | 1.71 | 1.09, 1.69, 1.84 | 0.15 | 1.574 | 0.04 | 29.7% |
| `cdc / cdc_max_latency_seconds / clm_ln` | adapted | 1.9 | 1.97 | 1.27, 1.33, 1.92 | 0.06 | 0.702 | 0.00 | 22.8% |
| `cdc / cdc_max_latency_seconds / mbr_cnsnt` | reference | 1.06 | 1.71 | 1.09, 1.69, 1.84 | 0.15 | 1.589 | 0.05 | 29.7% |
| `cdc / cdc_max_latency_seconds / mbr_cnsnt` | adapted | 1.9 | 1.95 | 1.27, 1.33, 1.91 | 0.06 | 0.702 | 0.00 | 22.5% |
| `cdc / cdc_max_latency_seconds / mbr_mstr` | reference | 1.06 | 1.69 | 1.08, 1.67, 1.83 | 0.16 | 1.570 | 0.04 | 29.9% |
| `cdc / cdc_max_latency_seconds / mbr_mstr` | adapted | 1.88 | 1.94 | 1.26, 1.32, 1.9 | 0.06 | 0.704 | 0.00 | 22.6% |
| `cdc / cdc_max_latency_seconds / pa_req` | reference | 1.06 | 1.71 | 1.09, 1.69, 1.84 | 0.15 | 1.589 | 0.05 | 29.7% |
| `cdc / cdc_max_latency_seconds / pa_req` | adapted | 1.9 | 1.95 | 1.27, 1.33, 1.91 | 0.06 | 0.702 | 0.00 | 22.5% |
| `cdc / cdc_p50_latency_seconds / clm_hdr` | reference | 0.98 | 1.53 | 1.02, 1.52, 1.69 | 0.17 | 1.545 | 0.08 | 28.5% |
| `cdc / cdc_p50_latency_seconds / clm_hdr` | adapted | 1.76 | 1.81 | 1.18, 1.26, 1.8 | 0.05 | 0.718 | 0.00 | 23.3% |
| `cdc / cdc_p50_latency_seconds / clm_ln` | reference | 0.98 | 1.53 | 1.02, 1.52, 1.7 | 0.18 | 1.545 | 0.08 | 28.8% |
| `cdc / cdc_p50_latency_seconds / clm_ln` | adapted | 1.76 | 1.81 | 1.18, 1.26, 1.8 | 0.05 | 0.718 | 0.00 | 23.3% |
| `cdc / cdc_p50_latency_seconds / mbr_cnsnt` | reference | 1 | 1.57 | 1.03, 1.55, 1.73 | 0.18 | 1.545 | 0.06 | 29.3% |
| `cdc / cdc_p50_latency_seconds / mbr_cnsnt` | adapted | 1.79 | 1.84 | 1.2, 1.28, 1.83 | 0.05 | 0.717 | 0.00 | 23.3% |
| `cdc / cdc_p50_latency_seconds / mbr_mstr` | reference | 0.97 | 1.51 | 1.01, 1.5, 1.68 | 0.18 | 1.541 | 0.08 | 28.7% |
| `cdc / cdc_p50_latency_seconds / mbr_mstr` | adapted | 1.74 | 1.79 | 1.17, 1.25, 1.79 | 0.06 | 0.720 | 0.00 | 23.5% |
| `cdc / cdc_p50_latency_seconds / pa_req` | reference | 0.97 | 1.5 | 1, 1.49, 1.67 | 0.18 | 1.531 | 0.06 | 29.0% |
| `cdc / cdc_p50_latency_seconds / pa_req` | adapted | 1.74 | 1.79 | 1.17, 1.25, 1.78 | 0.06 | 0.720 | 0.00 | 23.2% |
| `cdc / cdc_p95_latency_seconds / ` | reference | 1.06 | 1.7 | 1.09, 1.68, 1.84 | 0.16 | 1.579 | 0.05 | 29.7% |
| `cdc / cdc_p95_latency_seconds / ` | adapted | 1.89 | 1.95 | 1.27, 1.33, 1.91 | 0.06 | 0.705 | 0.00 | 22.5% |
| `cdc / cdc_p95_latency_seconds / clm_hdr` | reference | 1.05 | 1.68 | 1.07, 1.66, 1.82 | 0.16 | 1.575 | 0.04 | 30.2% |
| `cdc / cdc_p95_latency_seconds / clm_hdr` | adapted | 1.88 | 1.93 | 1.26, 1.32, 1.9 | 0.06 | 0.704 | 0.00 | 22.6% |
| `cdc / cdc_p95_latency_seconds / clm_ln` | reference | 1.05 | 1.68 | 1.07, 1.66, 1.82 | 0.16 | 1.575 | 0.04 | 30.2% |
| `cdc / cdc_p95_latency_seconds / clm_ln` | adapted | 1.88 | 1.93 | 1.26, 1.32, 1.9 | 0.06 | 0.704 | 0.00 | 22.6% |
| `cdc / cdc_p95_latency_seconds / mbr_cnsnt` | reference | 1.06 | 1.7 | 1.09, 1.68, 1.84 | 0.16 | 1.579 | 0.05 | 29.7% |
| `cdc / cdc_p95_latency_seconds / mbr_cnsnt` | adapted | 1.89 | 1.95 | 1.27, 1.33, 1.91 | 0.06 | 0.705 | 0.00 | 22.5% |
| `cdc / cdc_p95_latency_seconds / mbr_mstr` | reference | 1.04 | 1.65 | 1.06, 1.64, 1.8 | 0.16 | 1.571 | 0.04 | 30.1% |
| `cdc / cdc_p95_latency_seconds / mbr_mstr` | adapted | 1.86 | 1.91 | 1.25, 1.31, 1.88 | 0.06 | 0.706 | 0.00 | 22.5% |
| `cdc / cdc_p95_latency_seconds / pa_req` | reference | 1.06 | 1.7 | 1.08, 1.68, 1.83 | 0.15 | 1.579 | 0.04 | 29.9% |
| `cdc / cdc_p95_latency_seconds / pa_req` | adapted | 1.89 | 1.94 | 1.27, 1.32, 1.91 | 0.05 | 0.700 | 0.00 | 22.5% |
| `load / load_avg_seconds / legacy.snapshot.mbr_mstr` | reference | 0.02 | 0.04 | 0.03, 0.04, 0.05 | 0.01 | 1.667 | 0.50 | 22.5% |
| `load / load_avg_seconds / legacy.snapshot.mbr_mstr` | adapted | 0.04 | 0.04 | 0.03, 0.03, 0.03 | 0 | 0.800 | 0.00 | 11.8% |
| `load / load_avg_seconds / legacy.snapshot.pa_req` | reference | 0.02 | 0.04 | 0.03, 0.03, 0.04 | 0 | 1.333 | 0.50 | 11.8% |
| `load / load_avg_seconds / legacy.snapshot.pa_req` | adapted | 0.04 | 0.04 | 0.03, 0.03, 0.03 | 0 | 0.800 | 0.00 | 11.8% |
| `load / load_avg_seconds / pbm.truth` | reference | 0.02 | 0.03 | 0.03, 0.03, 0.04 | 0 | 1.333 | 0.50 | 11.8% |
| `load / load_avg_seconds / pbm.truth` | adapted | 0.04 | 0.04 | 0.03, 0.03, 0.08 | 0 | 0.800 | 0.00 | 50.0% |
| `load / load_avg_seconds / synthea.CareTeam` | reference | 0.02 | 0.03 | 0.03, 0.03, 0.04 | 0 | 1.333 | 0.50 | 11.8% |
| `load / load_avg_seconds / synthea.CareTeam` | adapted | 0.04 | 0.05 | 0.03, 0.03, 0.09 | 0 | 0.800 | 0.00 | 58.1% |
| `load / load_avg_seconds / synthea.Claim` | reference | 0.22 | 0.28 | 0.23, 0.28, 0.31 | 0.03 | 1.261 | 0.15 | 15.5% |
| `load / load_avg_seconds / synthea.Claim` | adapted | 0.4 | 0.44 | 0.28, 0.33, 0.4 | 0.04 | 0.829 | 0.00 | 18.9% |
| `load / load_avg_seconds / synthea.ImagingStudy` | reference | 0.02 | 0.03 | 0.03, 0.03, 0.04 | 0 | 1.333 | 0.50 | 11.8% |
| `load / load_avg_seconds / synthea.ImagingStudy` | adapted | 0.03 | 0.04 | 0.03, 0.03, 0.05 | 0 | 1.000 | 0.00 | 22.5% |
| `load / load_avg_seconds / synthea.Medication` | reference | 0.02 | 0.03 | 0.03, 0.03, 0.05 | 0 | 1.333 | 0.50 | 22.5% |
| `load / load_avg_seconds / synthea.Medication` | adapted | 0.04 | 0.05 | 0.03, 0.03, 0.04 | 0 | 0.800 | 0.00 | 11.8% |
| `load / load_avg_seconds / synthea.MedicationRequest` | reference | 0.06 | 0.08 | 0.07, 0.08, 0.1 | 0.01 | 1.286 | 0.42 | 17.3% |
| `load / load_avg_seconds / synthea.MedicationRequest` | adapted | 0.09 | 0.11 | 0.08, 0.09, 0.25 | 0.01 | 1.000 | 0.00 | 70.0% |
| `load / load_avg_seconds / synthea.Observation` | reference | 0.26 | 0.37 | 0.28, 0.34, 0.38 | 0.04 | 1.296 | 0.24 | 16.0% |
| `load / load_avg_seconds / synthea.Observation` | adapted | 0.6 | 0.63 | 0.42, 0.53, 0.71 | 0.1 | 0.885 | 0.00 | 29.4% |
| `load / load_avg_seconds / terminology.ndc` | reference | 0.18 | 0.25 | 0.19, 0.22, 0.29 | 0.02 | 1.211 | 0.13 | 22.5% |
| `load / load_avg_seconds / terminology.ndc` | adapted | 0.35 | 0.3 | 0.19, 0.23, 0.24 | 0.01 | 0.667 | -0.67 | 11.8% |
| `performance / dbt_build_seconds / ` | reference | 26.31 | 42.02 | 28.21, 40.57, 44.42 | 3.853 | 1.542 | 0.15 | 25.5% |
| `performance / dbt_build_seconds / ` | adapted | 34.74 | 40 | 28.23, 28.85, 33.56 | 0.6165 | 0.830 | 0.00 | 9.0% |
| `scale / container_mean_cpu_pct / lakehouse-catalog:blocking_analysis` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / lakehouse-catalog:cdc_incremental_sync` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / lakehouse-catalog:cdc_reconcile` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / lakehouse-catalog:change_batch` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_build` | reference | 7.1 | 10.5 | 8.7, 9.6, 9.9 | 0.3 | 1.347 | 1.57 | 6.6% |
| `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_incremental` | reference | 19.3 | 6.7 | 2.6, 10.1, 13.7 | 0.6 | 0.526 | -0.21 | 126.1% |
| `scale / container_mean_cpu_pct / lakehouse-catalog:pbm_load` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / legacy-db:blocking_analysis` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / legacy-db:cdc_incremental_sync` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / legacy-db:cdc_reconcile` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / legacy-db:change_batch` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_mean_cpu_pct / legacy-db:pbm_load` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / lakehouse-catalog:blocking_analysis` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / lakehouse-catalog:cdc_incremental_sync` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / lakehouse-catalog:cdc_initial_load` | reference | 34.9 | 31.5 | 31.4, 31.6, 32.8 | 0.1 | 0.906 | -1.42 | 2.2% |
| `scale / container_peak_mem_mb / lakehouse-catalog:cdc_reconcile` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / lakehouse-catalog:change_batch` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / lakehouse-catalog:dbt_build` | reference | 46.8 | 49.6 | 47, 48.5, 52.8 | 1.5 | 1.036 | 0.04 | 6.0% |
| `scale / container_peak_mem_mb / lakehouse-catalog:pbm_load` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / legacy-db:blocking_analysis` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / legacy-db:cdc_incremental_sync` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / legacy-db:cdc_reconcile` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / legacy-db:change_batch` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / container_peak_mem_mb / legacy-db:dbt_incremental` | reference | 47.2 | 47.6 | 47.4, 47.5, 47.8 | 0.1 | 1.006 | 0.50 | 0.4% |
| `scale / container_peak_mem_mb / legacy-db:pbm_load` | reference: step too short, not sampled on every run | | | | | | | |
| `scale / step_min_available_mb / blocking_analysis` | reference | 13906 | 14086 | 13981, 14038, 14357 | 56.3 | 1.009 | -0.20 | 1.3% |
| `scale / step_min_available_mb / blocking_analysis` | adapted | 13927 | 13664 | 13464, 13595, 13756 | 104.2 | 0.976 | 0.57 | 1.1% |
| `scale / step_min_available_mb / cdc_incremental_sync` | reference | 14037 | 14242 | 14116, 14187, 14426 | 54.7 | 1.011 | -0.26 | 1.1% |
| `scale / step_min_available_mb / cdc_incremental_sync` | adapted | 14044 | 13795 | 13542, 13728, 13884 | 117.1 | 0.977 | 0.46 | 1.3% |
| `scale / step_min_available_mb / cdc_initial_load` | reference | 14250 | 14661 | 14351, 14557, 14684 | 110.3 | 1.022 | -0.31 | 1.2% |
| `scale / step_min_available_mb / cdc_initial_load` | adapted | 14259 | 14163 | 13914, 14254, 14308 | 54.1 | 1.000 | 0.00 | 1.4% |
| `scale / step_min_available_mb / change_batch` | reference | 13984 | 14187 | 14066, 14147, 14426 | 80.2 | 1.012 | -0.23 | 1.3% |
| `scale / step_min_available_mb / change_batch` | adapted | 14037 | 13779 | 13534, 13720, 13858 | 132.2 | 0.977 | 0.54 | 1.2% |
| `scale / step_min_available_mb / dbt_build` | reference | 12708 | 12397 | 12212, 12469, 12575 | 105.7 | 0.981 | 0.36 | 1.5% |
| `scale / step_min_available_mb / dbt_build` | adapted | 12413 | 11714 | 11658, 11960, 12301 | 259.3 | 0.964 | 0.17 | 2.7% |
| `scale / step_min_available_mb / dbt_incremental` | reference | 13966 | 14211 | 13926, 14165, 14221 | 30 | 1.014 | 0.00 | 1.1% |
| `scale / step_min_available_mb / dbt_incremental` | adapted | 13904 | 13885 | 13586, 13822, 13867 | 44.6 | 0.994 | 0.07 | 1.0% |
| `scale / step_min_available_mb / fhir_terminology_load` | reference | 13393 | 13468 | 13406, 13527, 13671 | 66 | 1.010 | -0.05 | 1.0% |
| `scale / step_min_available_mb / fhir_terminology_load` | adapted | 13400 | 13451 | 12965, 13392, 13462 | 70.1 | 0.999 | 0.00 | 1.9% |
| `scale / step_min_available_mb / pbm` | reference | 14416 | 14717 | 14387, 14705, 14728 | 8.6 | 1.020 | 0.00 | 1.2% |
| `scale / step_min_available_mb / pbm` | adapted | 14424 | 14251 | 14052, 14350, 14415 | 65.7 | 0.995 | 0.02 | 1.3% |
| `scale / step_min_available_mb / pbm_load` | reference | 14271 | 14673 | 14399, 14655, 14714 | 43.2 | 1.027 | -0.41 | 1.1% |
| `scale / step_min_available_mb / pbm_load` | adapted | 14440 | 14382 | 14031, 14306, 14388 | 81.6 | 0.991 | 0.14 | 1.3% |
| `scale / step_peak_rss_mb / cdc_initial_load` | reference | 236 | 236.4 | 236.1, 236.2, 252.2 | 0.1 | 1.001 | 0.01 | 3.4% |
| `scale / step_peak_rss_mb / cdc_initial_load` | adapted | 264.4 | 264.6 | 251.3, 252, 254.1 | 0.7 | 0.953 | 0.00 | 0.6% |
| `scale / step_peak_rss_mb / cdc_reconcile` | reference | 314.1 | 300.4 | 306.7, 309.7, 312 | 2.1 | 0.986 | -0.39 | 0.9% |
| `scale / step_peak_rss_mb / cdc_reconcile` | adapted | 356.8 | 355 | 344.4, 349.1, 349.7 | 0.6 | 0.978 | -0.33 | 0.8% |
| `scale / step_peak_rss_mb / change_batch` | reference | 182.9 | 183.8 | 182.3, 184.7, 184.8 | 0.1 | 1.010 | 0.00 | 0.7% |
| `scale / step_peak_rss_mb / change_batch` | adapted | 224 | 223.9 | 222.5, 222.7, 223.7 | 0.2 | 0.994 | -0.08 | 0.3% |
| `scale / step_peak_rss_mb / dbt_incremental` | reference | 686.5 | 687.8 | 686.3, 696.2, 708.4 | 7.5 | 1.014 | 0.00 | 1.6% |
| `scale / step_peak_rss_mb / dbt_incremental` | adapted | 721.2 | 728.9 | 730, 732.7, 739.3 | 2.7 | 1.016 | 0.84 | 0.6% |
| `scale / step_peak_rss_mb / pbm_load` | reference | 161.5 | 163.3 | 162, 163.1, 166.8 | 0.4 | 1.010 | 0.11 | 1.5% |
| `scale / step_peak_rss_mb / pbm_load` | adapted | 205.8 | 202.3 | 201.2, 204.2, 206.3 | 1.8 | 0.992 | 0.00 | 1.3% |
| `scale / step_peak_rss_mb / seed` | reference | 71.9 | 72 | 71.9, 72, 72 | 0 | 1.001 | 0.00 | 0.1% |
| `scale / step_peak_rss_mb / seed` | adapted | 71.9 | 71.5 | 71.5, 71.6, 71.8 | 0.1 | 0.996 | -0.33 | 0.2% |
| `scale / step_seconds / blocking_analysis` | reference | 0.62 | 0.89 | 0.61, 0.89, 0.96 | 0.07 | 1.429 | 0.00 | 25.1% |
| `scale / step_seconds / blocking_analysis` | adapted | 0.99 | 0.97 | 0.66, 0.7, 0.86 | 0.04 | 0.710 | -0.08 | 14.0% |
| `scale / step_seconds / cdc_incremental_sync` | reference | 1.04 | 1.53 | 1.05, 1.54, 1.73 | 0.19 | 1.476 | 0.02 | 28.1% |
| `scale / step_seconds / cdc_incremental_sync` | adapted | 1.8 | 1.88 | 1.23, 1.31, 1.8 | 0.08 | 0.729 | 0.00 | 20.8% |
| `scale / step_seconds / cdc_initial_load` | reference | 2.18 | 3.04 | 2.24, 3.35, 3.42 | 0.07 | 1.534 | 0.06 | 23.5% |
| `scale / step_seconds / cdc_initial_load` | adapted | 3.91 | 4.23 | 2.74, 2.97, 3.61 | 0.23 | 0.760 | 0.00 | 14.7% |
| `scale / step_seconds / cdc_reconcile` | reference | 1.14 | 1.64 | 1.15, 1.66, 1.81 | 0.15 | 1.452 | 0.02 | 25.3% |
| `scale / step_seconds / cdc_reconcile` | adapted | 1.71 | 1.72 | 1.18, 1.22, 1.45 | 0.04 | 0.715 | 0.00 | 10.8% |
| `scale / step_seconds / change_batch` | reference | 0.33 | 0.64 | 0.36, 0.57, 0.59 | 0.02 | 1.706 | 0.17 | 27.3% |
| `scale / step_seconds / change_batch` | adapted | 0.53 | 0.53 | 0.33, 0.36, 0.47 | 0.03 | 0.685 | 0.00 | 18.8% |
| `scale / step_seconds / dbt_build` | reference | 32.34 | 50.27 | 33.99, 49.06, 52.52 | 3.46 | 1.517 | 0.11 | 24.3% |
| `scale / step_seconds / dbt_build` | adapted | 41.94 | 46.86 | 33.39, 34.17, 39.81 | 0.78 | 0.815 | 0.00 | 9.2% |
| `scale / step_seconds / dbt_incremental` | reference | 8.2 | 12.45 | 8.16, 12.03, 12.67 | 0.64 | 1.467 | 0.00 | 24.6% |
| `scale / step_seconds / dbt_incremental` | adapted | 11.72 | 11.22 | 7.93, 8.49, 9.93 | 0.56 | 0.725 | -0.19 | 11.9% |
| `scale / step_seconds / dbt_rebuild` | reference | 32.82 | 52.7 | 35.43, 50.95, 55.6 | 4.65 | 1.552 | 0.17 | 25.3% |
| `scale / step_seconds / dbt_rebuild` | adapted | 44.7 | 49.57 | 35.33, 36.43, 42.12 | 1.1 | 0.815 | 0.00 | 9.2% |
| `scale / step_seconds / pbm` | reference | 0.28 | 0.43 | 0.29, 0.42, 0.43 | 0.01 | 1.483 | 0.09 | 21.1% |
| `scale / step_seconds / pbm` | adapted | 0.38 | 0.36 | 0.26, 0.28, 0.33 | 0.02 | 0.744 | -0.23 | 12.2% |
| `scale / step_seconds / pbm_load` | reference | 0.5 | 0.67 | 0.52, 0.69, 0.83 | 0.14 | 1.373 | 0.08 | 25.9% |
| `scale / step_seconds / pbm_load` | adapted | 0.76 | 0.86 | 0.56, 0.64, 0.77 | 0.05 | 0.844 | 0.00 | 17.0% |
| `scale / total_seconds / ` | reference | 85.9 | 133.2 | 90.2, 131, 139.9 | 8.9 | 1.525 | 0.11 | 24.5% |
| `scale / total_seconds / ` | adapted | 118.4 | 128.9 | 92.5, 94.2, 111.3 | 1.7 | 0.796 | 0.00 | 9.7% |

## Natural variation (65)

| Item | Side | Previous | Evaluated | Controls: min, median, max | MAD | Median ratio | Gap | Smallest separation seen |
|---|---|---:|---:|---|---:|---:|---:|---:|
| `load / load_avg_seconds / legacy.cdc.clm_hdr` | reference | 0.09 | 0.13 | 0.09, 0.12, 0.14 | 0.02 | 1.300 | 0.00 | 22.5% |
| `load / load_avg_seconds / legacy.cdc.clm_hdr` | adapted | 0.14 | 0.16 | 0.1, 0.11, 0.13 | 0.01 | 0.800 | 0.00 | 12.8% |
| `load / load_avg_seconds / legacy.cdc.clm_ln` | reference | 0.09 | 0.13 | 0.09, 0.12, 0.14 | 0.02 | 1.300 | 0.00 | 22.5% |
| `load / load_avg_seconds / legacy.cdc.clm_ln` | adapted | 0.14 | 0.16 | 0.1, 0.11, 0.13 | 0.01 | 0.800 | 0.00 | 12.8% |
| `load / load_avg_seconds / legacy.cdc.mbr_cnsnt` | reference | 0.09 | 0.13 | 0.09, 0.12, 0.14 | 0.02 | 1.300 | 0.00 | 22.5% |
| `load / load_avg_seconds / legacy.cdc.mbr_cnsnt` | adapted | 0.14 | 0.16 | 0.1, 0.11, 0.13 | 0.01 | 0.800 | 0.00 | 12.8% |
| `load / load_avg_seconds / legacy.cdc.mbr_mstr` | reference | 0.09 | 0.13 | 0.09, 0.12, 0.14 | 0.02 | 1.300 | 0.00 | 22.5% |
| `load / load_avg_seconds / legacy.cdc.mbr_mstr` | adapted | 0.14 | 0.16 | 0.1, 0.11, 0.13 | 0.01 | 0.800 | 0.00 | 12.8% |
| `load / load_avg_seconds / legacy.cdc.pa_req` | reference | 0.09 | 0.13 | 0.09, 0.12, 0.14 | 0.02 | 1.300 | 0.00 | 22.5% |
| `load / load_avg_seconds / legacy.cdc.pa_req` | adapted | 0.14 | 0.16 | 0.1, 0.11, 0.13 | 0.01 | 0.800 | 0.00 | 12.8% |
| `load / load_avg_seconds / legacy.snapshot.clm_hdr` | reference | 0.07 | 0.1 | 0.07, 0.1, 0.11 | 0.01 | 1.375 | 0.00 | 22.5% |
| `load / load_avg_seconds / legacy.snapshot.clm_hdr` | adapted | 0.09 | 0.1 | 0.07, 0.07, 0.1 | 0 | 0.800 | 0.00 | 17.3% |
| `load / load_avg_seconds / legacy.snapshot.clm_ln` | reference | 0.08 | 0.13 | 0.08, 0.12, 0.13 | 0.01 | 1.444 | 0.00 | 24.7% |
| `load / load_avg_seconds / legacy.snapshot.clm_ln` | adapted | 0.11 | 0.13 | 0.08, 0.09, 0.11 | 0.01 | 0.833 | 0.00 | 15.5% |
| `load / load_avg_seconds / legacy.snapshot.elig_span` | reference | 0.02 | 0.03 | 0.02, 0.03, 0.04 | 0.01 | 1.333 | 0.00 | 29.1% |
| `load / load_avg_seconds / legacy.snapshot.elig_span` | adapted | 0.03 | 0.04 | 0.02, 0.03, 0.03 | 0 | 1.000 | 0.00 | 15.5% |
| `load / load_avg_seconds / legacy.snapshot.mbr_cnsnt` | reference | 0.02 | 0.03 | 0.02, 0.03, 0.03 | 0 | 1.333 | 0.00 | 15.5% |
| `load / load_avg_seconds / legacy.snapshot.mbr_cnsnt` | adapted | 0.03 | 0.04 | 0.02, 0.02, 0.03 | 0 | 0.750 | 0.00 | 15.5% |
| `load / load_avg_seconds / legacy.snapshot.mbr_p2p_rvk` | reference | 0.02 | 0.02 | 0.02, 0.02, 0.03 | 0 | 1.000 | 0.00 | 15.5% |
| `load / load_avg_seconds / legacy.snapshot.mbr_p2p_rvk` | adapted | 0.02 | 0.03 | 0.02, 0.02, 0.02 | 0 | 1.000 | 0.00 | 15.5% |
| `load / load_avg_seconds / legacy.snapshot.pa_doc` | reference | 0.02 | 0.02 | 0.02, 0.02, 0.04 | 0 | 1.000 | 0.00 | 29.1% |
| `load / load_avg_seconds / legacy.snapshot.pa_doc` | adapted | 0.02 | 0.03 | 0.02, 0.02, 0.02 | 0 | 1.000 | 0.00 | 15.5% |
| `load / load_avg_seconds / legacy.snapshot.pln` | reference | 0.03 | 0.05 | 0.03, 0.05, 0.05 | 0 | 1.500 | 0.00 | 22.5% |
| `load / load_avg_seconds / legacy.snapshot.pln` | adapted | 0.04 | 0.04 | 0.03, 0.03, 0.12 | 0 | 0.800 | 0.00 | 80.3% |
| `load / load_avg_seconds / legacy.snapshot.prv` | reference | 0.02 | 0.03 | 0.02, 0.03, 0.04 | 0.01 | 1.333 | 0.00 | 29.1% |
| `load / load_avg_seconds / legacy.snapshot.prv` | adapted | 0.03 | 0.03 | 0.02, 0.02, 0.03 | 0 | 0.750 | 0.00 | 15.5% |
| `load / load_avg_seconds / pbm.pbm_claims` | reference | 0.05 | 0.07 | 0.05, 0.07, 0.08 | 0.01 | 1.333 | 0.00 | 22.5% |
| `load / load_avg_seconds / pbm.pbm_claims` | adapted | 0.07 | 0.07 | 0.05, 0.06, 0.1 | 0.01 | 0.875 | 0.00 | 35.4% |
| `load / load_avg_seconds / pbm.pbm_members` | reference | 0.03 | 0.04 | 0.03, 0.04, 0.05 | 0 | 1.250 | 0.00 | 22.5% |
| `load / load_avg_seconds / pbm.pbm_members` | adapted | 0.04 | 0.04 | 0.03, 0.04, 0.04 | 0 | 1.000 | 0.00 | 11.8% |
| `load / load_avg_seconds / pbm.pbm_pharmacies` | reference | 0.03 | 0.03 | 0.02, 0.03, 0.04 | 0.01 | 1.000 | 0.00 | 29.1% |
| `load / load_avg_seconds / pbm.pbm_pharmacies` | adapted | 0.03 | 0.04 | 0.02, 0.03, 0.1 | 0.01 | 1.000 | 0.00 | 91.5% |
| `load / load_avg_seconds / synthea.AllergyIntolerance` | reference | 0.02 | 0.03 | 0.02, 0.03, 0.04 | 0.01 | 1.333 | 0.00 | 29.1% |
| `load / load_avg_seconds / synthea.AllergyIntolerance` | adapted | 0.03 | 0.04 | 0.02, 0.03, 0.07 | 0 | 1.000 | 0.00 | 63.3% |
| `load / load_avg_seconds / synthea.CarePlan` | reference | 0.03 | 0.04 | 0.03, 0.04, 0.04 | 0 | 1.250 | 0.00 | 11.8% |
| `load / load_avg_seconds / synthea.CarePlan` | adapted | 0.05 | 0.05 | 0.03, 0.04, 0.08 | 0 | 0.833 | 0.00 | 50.0% |
| `load / load_avg_seconds / synthea.Condition` | reference | 0.06 | 0.07 | 0.05, 0.06, 0.08 | 0.01 | 1.000 | 0.00 | 22.5% |
| `load / load_avg_seconds / synthea.Condition` | adapted | 0.08 | 0.1 | 0.05, 0.07, 0.13 | 0.01 | 0.889 | 0.00 | 52.8% |
| `load / load_avg_seconds / synthea.Device` | reference | 0.02 | 0.03 | 0.02, 0.03, 0.03 | 0 | 1.333 | 0.00 | 15.5% |
| `load / load_avg_seconds / synthea.Device` | adapted | 0.04 | 0.03 | 0.02, 0.04, 0.08 | 0.01 | 1.000 | 0.00 | 73.2% |
| `load / load_avg_seconds / synthea.DiagnosticReport` | reference | 0.23 | 0.29 | 0.22, 0.28, 0.31 | 0.03 | 1.208 | 0.00 | 18.0% |
| `load / load_avg_seconds / synthea.DiagnosticReport` | adapted | 0.42 | 0.51 | 0.28, 0.37, 0.42 | 0.05 | 0.884 | 0.00 | 21.8% |
| `load / load_avg_seconds / synthea.DocumentReference` | reference | 0.19 | 0.17 | 0.18, 0.24, 0.26 | 0.02 | 1.250 | 0.00 | 19.2% |
| `load / load_avg_seconds / synthea.DocumentReference` | adapted | 0.35 | 0.39 | 0.2, 0.28, 0.33 | 0.02 | 0.806 | 0.00 | 27.2% |
| `load / load_avg_seconds / synthea.Encounter` | reference | 0.11 | 0.15 | 0.09, 0.1, 0.13 | 0.01 | 0.917 | 0.00 | 18.3% |
| `load / load_avg_seconds / synthea.Encounter` | adapted | 0.14 | 0.16 | 0.12, 0.13, 0.15 | 0.01 | 0.933 | 0.00 | 10.9% |
| `load / load_avg_seconds / synthea.ExplanationOfBenefit` | reference | 0.57 | 0.78 | 0.55, 0.81, 0.92 | 0.11 | 1.414 | 0.00 | 28.9% |
| `load / load_avg_seconds / synthea.ExplanationOfBenefit` | adapted | 1.1 | 1.21 | 0.82, 0.84, 0.99 | 0.02 | 0.766 | 0.00 | 9.8% |
| `load / load_avg_seconds / synthea.Immunization` | reference | 0.03 | 0.06 | 0.03, 0.04, 0.06 | 0.01 | 1.250 | 0.00 | 32.3% |
| `load / load_avg_seconds / synthea.Immunization` | adapted | 0.05 | 0.06 | 0.04, 0.04, 0.04 | 0 | 0.833 | 0.00 | 9.5% |
| `load / load_avg_seconds / synthea.Location` | reference | 0.03 | 0.03 | 0.02, 0.03, 0.03 | 0 | 1.000 | 0.00 | 15.5% |
| `load / load_avg_seconds / synthea.Location` | adapted | 0.04 | 0.03 | 0.02, 0.02, 0.05 | 0 | 0.600 | 0.00 | 41.4% |
| `load / load_avg_seconds / synthea.MedicationAdministration` | reference | 0.03 | 0.05 | 0.03, 0.03, 0.05 | 0 | 1.000 | 0.00 | 22.5% |
| `load / load_avg_seconds / synthea.MedicationAdministration` | adapted | 0.05 | 0.04 | 0.03, 0.03, 0.07 | 0 | 0.667 | 0.00 | 41.4% |
| `load / load_avg_seconds / synthea.Organization` | reference | 0.02 | 0.03 | 0.02, 0.03, 0.05 | 0.01 | 1.333 | 0.00 | 41.4% |
| `load / load_avg_seconds / synthea.Organization` | adapted | 0.03 | 0.03 | 0.02, 0.03, 0.23 | 0 | 1.000 | 0.00 | 182.8% |
| `load / load_avg_seconds / synthea.Patient` | reference | 0.03 | 0.03 | 0.02, 0.03, 0.04 | 0.01 | 1.000 | 0.00 | 29.1% |
| `load / load_avg_seconds / synthea.Patient` | adapted | 0.04 | 0.04 | 0.03, 0.04, 0.23 | 0.01 | 1.000 | 0.00 | 144.9% |
| `load / load_avg_seconds / synthea.Practitioner` | reference | 0.04 | 0.03 | 0.02, 0.03, 0.04 | 0 | 0.800 | 0.00 | 29.1% |
| `load / load_avg_seconds / synthea.Practitioner` | adapted | 0.04 | 0.04 | 0.02, 0.03, 0.24 | 0.01 | 0.800 | 0.00 | 188.7% |
| `load / load_avg_seconds / synthea.PractitionerRole` | reference | 0.02 | 0.03 | 0.02, 0.03, 0.03 | 0 | 1.333 | 0.00 | 15.5% |
| `load / load_avg_seconds / synthea.PractitionerRole` | adapted | 0.03 | 0.03 | 0.02, 0.03, 0.03 | 0 | 1.000 | 0.00 | 15.5% |
| `load / load_avg_seconds / synthea.Procedure` | reference | 0.11 | 0.12 | 0.09, 0.12, 0.13 | 0.01 | 1.083 | 0.00 | 18.3% |
| `load / load_avg_seconds / synthea.Procedure` | adapted | 0.16 | 0.21 | 0.13, 0.15, 0.18 | 0 | 0.941 | 0.00 | 16.5% |
| `load / load_avg_seconds / synthea.Provenance` | reference | 0.11 | 0.18 | 0.1, 0.14, 0.17 | 0.02 | 1.250 | 0.00 | 27.9% |
| `load / load_avg_seconds / synthea.Provenance` | adapted | 0.25 | 0.28 | 0.17, 0.21, 0.24 | 0.02 | 0.846 | 0.00 | 17.9% |
| `load / load_avg_seconds / synthea.SupplyDelivery` | reference | 0.02 | 0.03 | 0.02, 0.03, 0.04 | 0.01 | 1.333 | 0.00 | 29.1% |
| `load / load_avg_seconds / synthea.SupplyDelivery` | adapted | 0.04 | 0.05 | 0.03, 0.03, 0.04 | 0 | 0.800 | 0.00 | 11.8% |
| `load / load_avg_seconds / terminology.icd10cm` | reference | 0.63 | 0.69 | 0.58, 0.72, 0.81 | 0.09 | 1.141 | 0.00 | 17.9% |
| `load / load_avg_seconds / terminology.icd10cm` | adapted | 0.76 | 0.81 | 0.64, 0.65, 0.7 | 0.01 | 0.857 | 0.00 | 4.5% |
| `load / load_avg_seconds / terminology.releases` | reference | 0.07 | 0.1 | 0.07, 0.1, 0.14 | 0.02 | 1.375 | 0.00 | 36.9% |
| `load / load_avg_seconds / terminology.releases` | adapted | 0.09 | 0.1 | 0.07, 0.07, 0.09 | 0 | 0.800 | 0.00 | 11.8% |
| `scale / container_mean_cpu_pct / lakehouse-catalog:cdc_initial_load` | reference | 13.7 | 21.5 | 8.1, 19.4, 29.3 | 6.8 | 1.413 | 0.00 | 89.4% |
| `scale / container_mean_cpu_pct / lakehouse-catalog:dbt_rebuild` | reference | 11.4 | 10.1 | 9.5, 11.4, 12.4 | 0.7 | 1.000 | 0.00 | 14.1% |
| `scale / container_mean_cpu_pct / lakehouse-catalog:fhir_terminology_load` | reference | 8.4 | 5.9 | 0.7, 8.4, 10 | 1.6 | 1.000 | 0.00 | 255.3% |
| `scale / container_mean_cpu_pct / legacy-db:cdc_initial_load` | reference | 4.3 | 0.1 | 0.1, 0.3, 13 | 0.2 | 0.091 | 0.00 | 709.3% |
| `scale / container_mean_cpu_pct / legacy-db:dbt_build` | reference | 5.2 | 7 | 0.7, 1.5, 6.4 | 0.3 | 0.302 | 0.00 | 185.0% |
| `scale / container_mean_cpu_pct / legacy-db:dbt_incremental` | reference | 0.1 | 3.1 | 0.1, 0.2, 2.6 | 0.1 | 1.500 | 0.00 | 267.4% |
| `scale / container_mean_cpu_pct / legacy-db:dbt_rebuild` | reference | 1.6 | 1.2 | 0.6, 2.2, 2.3 | 0.1 | 1.353 | 0.00 | 85.2% |
| `scale / container_mean_cpu_pct / legacy-db:fhir_terminology_load` | reference | 0.1 | 0.1 | 0.1, 3.3, 3.8 | 0.5 | 17.000 | 0.00 | 341.6% |
| `scale / container_peak_mem_mb / lakehouse-catalog` | reference | 52.1 | 52.4 | 51.5, 52.8, 55.9 | 1.2 | 1.013 | 0.00 | 4.2% |
| `scale / container_peak_mem_mb / lakehouse-catalog:dbt_incremental` | reference | 46.2 | 38 | 31.4, 47, 47.1 | 0.1 | 1.017 | 0.00 | 22.4% |
| `scale / container_peak_mem_mb / lakehouse-catalog:dbt_rebuild` | reference | 52.1 | 52.4 | 51.5, 52.5, 55.9 | 1 | 1.008 | 0.00 | 4.2% |
| `scale / container_peak_mem_mb / lakehouse-catalog:fhir_terminology_load` | reference | 27.4 | 31.7 | 27.3, 27.8, 32.3 | 0.5 | 1.015 | 0.00 | 8.7% |
| `scale / container_peak_mem_mb / legacy-db` | reference | 49.1 | 50.4 | 47.8, 49.8, 53.2 | 1.9 | 1.014 | 0.00 | 5.5% |
| `scale / container_peak_mem_mb / legacy-db:cdc_initial_load` | reference | 45.4 | 45.9 | 45.2, 45.6, 51.1 | 0.2 | 1.004 | 0.00 | 6.3% |
| `scale / container_peak_mem_mb / legacy-db:dbt_build` | reference | 47.4 | 50.4 | 47.3, 47.3, 47.7 | 0 | 0.998 | 0.00 | 0.4% |
| `scale / container_peak_mem_mb / legacy-db:dbt_rebuild` | reference | 48 | 47.8 | 47.7, 47.9, 53.2 | 0.2 | 0.998 | 0.00 | 5.6% |
| `scale / container_peak_mem_mb / legacy-db:fhir_terminology_load` | reference | 45.4 | 45.5 | 45.2, 45.4, 45.7 | 0.2 | 1.000 | 0.00 | 0.6% |
| `scale / disk_mb / lakehouse_parquet` | reference | 269.5 | 269.3 | 269.4, 269.5, 270 | 0.1 | 1.000 | 0.00 | 0.1% |
| `scale / splink_model_seconds / identity_matches_splink` | reference | 3.23 | 4.26 | 3.22, 4.43, 5.44 | 1.01 | 1.370 | 0.00 | 29.9% |
| `scale / splink_model_seconds / identity_matches_splink` | adapted | 4.36 | 4.42 | 3.09, 3.22, 3.82 | 0.13 | 0.739 | 0.00 | 11.2% |
| `scale / splink_model_seconds / identity_pbm_duplicates_splink` | reference | 3.83 | 4.61 | 3.53, 5.23, 5.61 | 0.38 | 1.365 | 0.00 | 26.0% |
| `scale / splink_model_seconds / identity_pbm_duplicates_splink` | adapted | 4.94 | 4.95 | 3.55, 3.72, 4.22 | 0.17 | 0.754 | 0.00 | 9.0% |
| `scale / step_min_available_mb / cdc_reconcile` | reference | 13964 | 13862 | 13823, 13960, 14083 | 107.8 | 1.000 | 0.00 | 0.9% |
| `scale / step_min_available_mb / cdc_reconcile` | adapted | 13709 | 13824 | 13283, 13427, 13711 | 144 | 0.979 | 0.00 | 1.6% |
| `scale / step_min_available_mb / dbt_rebuild` | reference | 12579 | 12289 | 11995, 12506, 12631 | 124.1 | 0.994 | 0.00 | 2.6% |
| `scale / step_min_available_mb / dbt_rebuild` | adapted | 11888 | 11645 | 11654, 12037, 12052 | 15.7 | 1.012 | 0.00 | 1.7% |
| `scale / step_min_available_mb / seed` | reference | 14406 | 14669 | 14386, 14662, 14690 | 21 | 1.018 | 0.00 | 1.0% |
| `scale / step_min_available_mb / seed` | adapted | 14364 | 14210 | 14008, 14305, 14393 | 88.6 | 0.996 | 0.00 | 1.4% |
| `scale / step_peak_rss_mb / blocking_analysis` | reference | 252.1 | 253.7 | 252.1, 254.1, 254.4 | 0.3 | 1.008 | 0.00 | 0.5% |
| `scale / step_peak_rss_mb / blocking_analysis` | adapted | 290.3 | 292.4 | 290.2, 291.5, 293.2 | 1.3 | 1.004 | 0.00 | 0.5% |
| `scale / step_peak_rss_mb / cdc_incremental_sync` | reference | 188.4 | 186.2 | 185.5, 187.6, 189 | 0.6 | 0.996 | 0.00 | 0.9% |
| `scale / step_peak_rss_mb / cdc_incremental_sync` | adapted | 226.1 | 226.3 | 223.9, 226.3, 227.5 | 1.1 | 1.001 | 0.00 | 0.8% |
| `scale / step_peak_rss_mb / fhir_terminology_load` | reference | 1395 | 1493 | 1372, 1435, 1465 | 29.9 | 1.029 | 0.00 | 3.3% |
| `scale / step_peak_rss_mb / fhir_terminology_load` | adapted | 1449 | 1578 | 1355, 1467, 1560 | 35.2 | 1.013 | 0.00 | 7.3% |
| `scale / step_peak_rss_mb / pbm` | reference | 51 | 51.2 | 50.9, 51.1, 51.2 | 0.1 | 1.002 | 0.00 | 0.3% |
| `scale / step_peak_rss_mb / pbm` | adapted | 50.8 | 50.8 | 50.6, 50.7, 50.9 | 0.1 | 0.998 | 0.00 | 0.3% |
| `scale / step_seconds / fhir_terminology_load` | reference | 5.29 | 7.04 | 5.25, 7.03, 7.61 | 0.58 | 1.328 | 0.00 | 20.4% |
| `scale / step_seconds / fhir_terminology_load` | adapted | 8.39 | 8.96 | 6.16, 6.81, 8.73 | 0.13 | 0.812 | 0.00 | 19.0% |
| `scale / step_seconds / seed` | reference | 1.16 | 1.88 | 1.14, 1.73, 1.86 | 0.13 | 1.487 | 0.00 | 27.5% |
| `scale / step_seconds / seed` | adapted | 1.61 | 1.7 | 1.14, 1.15, 2.45 | 0.01 | 0.716 | 0.00 | 46.3% |
