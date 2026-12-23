# Upstream v3.10.0 impact assessment (from v3.9.0)

Status: **adopted offline on 2026-12-23** (D-74, D-110), in one draft pull request. Results are in [section 7](#7-implementation-log-and-differences-d-110).
Sections 1 to 6 are the read-only assessment of 2026-12-11, kept as written. AWS spend: USD 0.00.

Figures are labelled by source:
- **measured:** measured here;
- **upstream's:** measured by upstream, as published;
- **estimate** or **hypothesis.**

## 1. What was read

- **The release.** Upstream v3.10.0, "Phase 12: FHIR referential integrity", was read at the tag in
  a read-only clone outside this repository. `main` was not consumed.
  - Commit `659ffa0de138ac3d9293a1387317a6646c96acaa`, published 2026-12-11T02:09:41Z.
  - Marked Latest; not a draft or prerelease.
- **Upstream sources read:** its release notes, `docs/results.md`,
  `docs/fhir-reference-integrity.md`, and the diff from v3.9.0. The diff has 14 commits and
  35 files, +2,993 / -124 lines (measured).
- **This repository:** the patches, the docker shim and the equivalence harness, at `dbfc777`
  (`main`, after PR #1). Also read: the
  [Phase 12 audit proposal](collaboration/PHASE_12_AUDIT_DESIGN.md) and the
  [execution plan](16-execution-plan.md).

## 2. Release contents (upstream's)

- **Reference contract** (item 12.1, `dbt/macros/fhir_reference_contract.sql`).
  - It is versioned.
  - Every publisher stops before writing if a destination's models fail the contract: full,
    incremental, CLI and scale.
  - The reports are `data/fhir_reference_integrity_<destination>.json`.
  - Profile-to-dbt traceability is checked against the pinned HL7 packages
    (`make fhir-reference-profiles`).
- **Independent HAPI audit** (item 12.2, `fhir/reference_audit.py`).
  - It reads what each HAPI serves through the SMART gateways (`FHIR_BASE_URL`,
    `FHIR_GATEWAY_URL`).
  - It compares the served resources with gold and resolves every reference.
- **Incremental integrity and controlled defects** (item 12.3). Two server-side defects were
  each detected and restored. This campaign runs locally only, not in CI.
- **Scale** (item 12.4, `scripts/fhir_scale.py`, `docker-compose.fhir-scale.yml`).
  - All twelve audits passed at 1×, 10× and 30×.
  - At 30×, initial publication took 6,696 s and the final audit 2,624 s (upstream's: one local
    run per factor).
  - The first 30× attempt ran out of DuckDB memory in dbt. The retry used one dbt thread and a
    50% buffer limit.
- **CI and history** (item 12.5).
  - Two new blocking CI steps: "FHIR reference audit, initial publish" and "after the incremental
    publish and HAPI restart".
  - New offline test targets, and `fhir-reference-profiles` after `fhir-validate-all`.
  - New quality-history metrics.
  - The CI job takes 35m07s, against 31m59s on v3.9.0 (upstream's).
- **Unchanged.** No Dockerfile, base image or `requirements.txt` changed. Splink thresholds and
  identity quality gates are unchanged. The identity gates still fail at 10× and 30×, as before
  (upstream's).

## 3. Impact on what exists (measured here unless stated)

| Area | Finding | Effort |
|---|---|---|
| Patch `0001` (object-storage data path, `ingestion/lakehouse.py`) | **Does not apply cleanly.** `git apply --check` fails. v3.10.0 added optional DuckDB connection limits (`PDR_DUCKDB_MEMORY_LIMIT`, `_THREADS`, `_TEMP_DIRECTORY`) in the same docstring and in `connect()`. `patch` applies it with fuzz 3 (hunk 1) and fuzz 2 (hunk 4), which is not acceptable as is. The patch must be rebuilt to keep both behaviours and retested (as A-56 did for v3.9.0) | S |
| Patch `0002` (dbt profiles) | Applies unchanged (measured) | — |
| Docker shim | `scale_benchmark.py` now calls `docker stats --no-stream` without container names. The shim already returns no samples for `stats`, but the case needs a test | S |
| New Python imports | `jinja2` (expected through the pinned `dbt-core==1.12.5`, hypothesis), `pyarrow` (pinned), `smart_client` (existing). The pipeline image must be rebuilt and scanned | S |
| Reference audit on AWS | The audit is an HTTP client of both gateways, using SMART backend credentials. It fits the [Phase 12 audit proposal](collaboration/PHASE_12_AUDIT_DESIGN.md): a short-lived ECS task with read-only scopes and its own evidence prefix | M |
| Equivalence harness | `tools/equivalence/run.py` mirrors upstream CI's step sequence. The two audit steps and `fhir-reference-profiles` join the suites, and the D-70 matrix is rerun on both architectures | M |
| Regression and lineage | `dbt/tests/assert_fhir_references_resolve.sql` was rewritten on the new macro. Rerun `lineage.py --check` and the cross-version regression (classes E, T, Q, R) | S |
| A-62 follow-up 0.8-09 | **Not addressed.** v3.10.0 does not change the `fhir-validate-pdex` or `fhir-validate-provider` steps. Adopting it does not resolve the matched x86_64 NOT SHOWN EQUIVALENT on the v0.7.0 tag | — |

## 4. Cost and sizing (estimate)

- **C1:** unchanged. C1 stays on v3.9.0 at USD 2.26 of USD 3.
- **C2:** unchanged if FHIR publication at scale stays out of the benchmark. If it is added,
  upstream's 30× timings imply roughly 2.6 hours more per 30× run. That needs a new estimate
  within the USD 12 allocation before C2. The 30× dbt memory finding also bears on the benchmark
  task size (hypothesis).
- **CI:** about 3 more minutes per upstream-sequence run on GitHub-hosted runners (upstream's
  figure; free for public repositories).

## 5. Recommendation

1. **Do not adopt before C1.** C1 is approved and estimated on v3.9.0 (D-72). A new pin now would
   reopen the v0.7.0 equivalence evidence and gate in the middle of C1 preparation.
2. **Decide before C2.** The audit is what the Phase 12 proposal waited for, and a benchmark on a
   superseded pin has less value. On approval, the adoption plan is:
   - an assessment and implementation item set;
   - the patch `0001` rebuild;
   - shim and harness updates;
   - the D-70 matrix and the regression rerun;
   - a revised C2 estimate.
3. **Keep 0.8-09 independent** of this upgrade.

## 6. Decision requested

D-74 in the [approvals log](05-approvals.md): whether to adopt upstream v3.10.0 after C1 and
before C2, under the plan in section 5. Until then, no pin, patch, harness or image changes.

## 7. Implementation log and differences (D-110)

Baseline: upstream v3.9.0 and candidate v0.8.0-rc.7, unchanged. Its patch is kept byte for byte in `patches/upstream/previous/v3.9.0/`.

### 7.1 What v3.10.0 changes

| Kind | Difference from v3.9.0 | Source |
|---|---|---|
| **Functional** | A versioned contract of FHIR references. The publisher checks **every** destination before it writes to any. Reading and publishing work in batches. A new independent audit reads the servers through the SMART gateways. The dbt test of FHIR references was rewritten. No dbt model, seed, Splink setting, threshold or authorization rule changed | diff read here |
| **Volumes** | No generator, seed or base volume changed, and the 10 external inputs are the same files. The regression below measures the outputs | diff read here; measured |
| **Dependencies** | None: requirements, Dockerfiles and base images are identical. `jinja2`, newly imported, already came with dbt | measured in the image |
| **Security** | The audit uses read-only `system/*.rs` scopes, follows no redirect and limits a page to 128 MiB. Our image scans: no blocking finding on either architecture, each read from its own report (7.5) | diff read here; measured |
| **Performance** | Optional DuckDB limits by environment variable. Upstream's CI job takes 35 min 07 s, against 31 min 59 s, because of the audits (66 s and 70 s) | upstream's |
| **Scale** | Upstream's FHIR publication at 30×: 6,696 s for 2.53 million resources, final audit 2,624 s, on one local machine. One 30× attempt ran out of DuckDB memory | upstream's |

Hosted-runner times are not comparable between runs, so no performance change is claimed from ours.

### 7.2 What changed here

| Item | Change |
|---|---|
| Patch `0001` | rebuilt for v3.10.0 without fuzz. The added lines are the same, and upstream's new DuckDB limits are kept. `0002` applies unchanged |
| Steps | six new `pdr-step` steps for the reference fixtures, audit and profiles |
| Equivalence | the two audits, the profiles and the four offline fixtures join the suites, in upstream's CI order. Their reports are compared |
| Regression | each side uses the patch of its own pin |
| Images | upstream's four offline fixtures run inside the pipeline image |
| Expected C1 values | `tools/contract/compare_runs.py` compares two runs of the C1 workload value by value |

### 7.3 A defect of ours, found by the matrix (0.8-98)

Since 2026-12-12 the adapted side of the equivalence matrix could not run, so rc.1 to rc.7 have no equivalence evidence. It is not caused by v3.10.0. Cause,
effect on earlier conclusions, correction and its tests: [record](evidence/v0.8.0/equivalence-gap-0.8-98.md).

### 7.4 The dbt rules version changes, legitimately

The regression at `69320d8` stopped on one item, on both sides: `rules_version`, upstream's SHA-256 over the dbt project's definitions. Everything that carries data was
equal. The comparator was right to stop, because no explanation had been recorded for that column.

| Check | Result |
|---|---|
| Files under `dbt/` that differ between the two tags | two: `macros/fhir_reference_contract.sql` (new) and `tests/assert_fhir_references_resolve.sql` (rewritten) |
| v3.10.0 with only these two undone | gives exactly the v3.9.0 hash: nothing else contributes |
| Hash computed from each checkout, before the run | equal to the value each side then reported |
| Models, seeds, project file | unchanged |

The rule added accepts **only** these two hashes, one on each side. Any other value is a regression, which is stricter than "unexplained". No tolerance, exclusion or
threshold changed.

### 7.5 Results

Each result belongs to the commit named. Later commits are listed with what they change.

| Validation | Commit | Run | Result |
|---|---|---|---|
| CI, seven required checks | `d1363e8` | 51337730345 | passed |
| Regression, v3.9.0 to v3.10.0 | `69320d8` | 51335167445 | **failed** on `rules_version` only (7.4) |
| Regression, v3.9.0 to v3.10.0 | `d1363e8` | 51337723295 | **NO REGRESSION** on both sides: 0 regressions, 0 pending. Upstream publishes no identity figures for these two versions, so they are compared with each other only |
| Images, amd64 and arm64 | `d1363e8` | 51337727993 | built; 27 of 27 smoke checks on each |
| DuckLake stress | `d1363e8` | 51337733227 | passed |
| Equivalence | `69320d8` | 51335162343 | **failed**: 4 of 6 cases passed ([record](evidence/v0.8.0/equivalence-51335162343.md)) |
| Equivalence | `d1363e8` | 51337719009 | **failed**: 1 case, one input file of the generator differs ([record](evidence/v0.8.0/equivalence-51337719009.md)) |
| CI, seven required checks | `89660c4` | 51345449220 | passed |
| Equivalence | `89660c4` | 51345476082 | **failed**: 1 case, order of equal messages ([record, and the three runs together](evidence/v0.8.0/equivalence-51345476082.md)) |
| CI, seven required checks | `776a493` | 51391540054 | passed |
| Equivalence, method 2 | `776a493` | 51392927533 | **passed**: 6 of 6 cases EQUIVALENT ([record](evidence/v0.8.0/final-validation-776a493.md)) |
| Regression, v3.9.0 to v3.10.0 | `776a493` | 51392932321 | **failed**: 0 regressions, 1 pending, the size of the Parquet files ([record](evidence/v0.8.0/final-validation-776a493.md#2-regression)) |
| CI, seven required checks | `947f6bf` | 51409619751 | passed |
| Regression, v3.9.0 to v3.10.0, method 2 | `947f6bf` | 51410989139 | **passed**: no regression of data, counts, quality or behaviour; higher memory of dbt accepted for C1 (D-114); 79 measurements inconclusive ([record](evidence/v0.8.0/regression-51410989139.md)) |
| CI, seven required checks | `af30e64` | 51413002183 | passed |
| Images, amd64 and arm64; C1 workload twice on amd64 (simulated) | `af30e64` | 51414317898 | **passed**: both runs complete, exact values equal; one difference from rc.7, explained; baseline approved, D-116 ([record](evidence/v0.8.0/c1-local-51414317898.md)) |

After `d1363e8`: `tools/contract` (the paired C1 run), `tools/equivalence/snapshot.py` (diagnostic logs), their tests, and documents. The matrix is run again on that code.

Image scans at `d1363e8`. The counts are the same on both architectures:

| Image | Critical | High | High with a fix | Blocking |
|---|---:|---:|---:|---:|
| `api` | 0 | 94 | 33 | 0 |
| `pipeline` | 0 | 112 | 33 | 0 |
| `dashboard` | 12, all under a waiver until 2027-03-08 | 160 | 99 | 0 |
| `legacy-db` | 4, all under a waiver until 2027-01-31 | 168 | 72 | 0 |

High findings do not block under the current policy.
