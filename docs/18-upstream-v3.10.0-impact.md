# Upstream v3.10.0 impact assessment (from v3.9.0)

Status: **D-74 approved by the owner on 2026-12-11**: C1 stays on v3.9.0, and adoption follows after C1 and before C2, under its own implementation approval. This assessment is read-only:
`upstream.lock` stays at v3.9.0, nothing is deployed and AWS spend is USD 0.00.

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
