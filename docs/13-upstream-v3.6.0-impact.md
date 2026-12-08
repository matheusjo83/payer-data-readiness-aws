# AWS v0.5.0 impact assessment: upstream v3.6.0

Status: **proposed** (2026-12-08), for the owner's approval: decisions A-40 to A-44 (§9). Nothing
in this assessment moves the pin: `upstream.lock` stays at v3.5.0, and `release-gates.json`, the
release gate check and its requirement map are unchanged until approval. AWS spend USD 0.00: no
deployment, no AWS call, no account. The sizing assumptions were updated at the owner's direction
(§5); everything else is a proposal.

Scope: AWS release v0.5.0, "Upstream v3.6.0 integration" (`release-gates.json`): required tests
`local-regression` and `local-1x-equivalence`; required evidence: the upstream release notes
review (§2), the compatibility matrix update ([compatibility-matrix.md](compatibility-matrix.md)),
and the sizing assumptions updated from released evidence (§5).

## 1. What was read, and what already existed

- **Upstream v3.6.0**, released 2026-12-08, tag `v3.6.0` at
  `0f8e3d0330012f742c8425f855debdc04d46b993` (checked through the GitHub API). Read in a separate
  read-only clone (`.build/upstream-v3.6.0`, push URL disabled), never in `.upstream/`. Upstream
  `main` was not read for this assessment.
- **No integration branch existed.** Checked on 2026-12-08: local and remote branches (only
  `main`), pull requests (none), stashes (none), worktrees (only the main one). There was nothing
  to reuse as a branch; what is reused is the released work: the v0.3.0 adapters, build patches
  and equivalence tooling, and the v0.4.0 lifecycle, evidence export and release gate check.
- Method: the v3.5.0 and v3.6.0 trees were compared file by file; every statement below about
  v3.6.0 was read in its code at the tag unless it cites upstream's release notes or
  [results](https://github.com/matheusjo83/payer-data-readiness/blob/v3.6.0/docs/results.md).

## 2. Release notes review

| Upstream item | What changed (v3.6.0) | Impact on the AWS implementation | Action in v0.5.0 |
|---|---|---|---|
| 8.0 Quality history archive | Branch `quality-history`, written only by upstream's archive workflow; `dq-history` reads it | `dq-history` now clones that branch (GitHub egress) on both sides of a comparison | Adopt as is; check the comparison's `dq-history` step on both sides |
| 8.1 Evidence packages | `scripts/evidence.py`: facts with provenance, sanitized logs, `REPRODUCE.md`, `LIMITATIONS.md`, `SHA256SUMS`, nested packages verified in turn; one package per scale factor | Replaces the v0.4.0 sidecar fallback (D-41), which existed only because v3.5.0 had no format | §7, A-43 |
| 8.2 Terminology check join | Joins on (system, code); upstream measured identical output (`EXCEPT ALL` 0 rows both ways at every factor) | Large speedup of the full build; no model consumes `terminology_code_check` | Must be identical across versions (class T, §6) |
| 8.3 SQL on FHIR compiler | One `json_extract` per path step; same output, 133 of 133 shareable tests | Six `vd_*` view macros change text, not output | Must be identical across versions (class T) |
| 8.4, 8.6, 8.7, 8.11 Identity resolution | New `identity_eval_metrics`, `identity_pr_curve`; first-name guards, a day-month swapped birth date level, birth-year blocking, a birth date guard; review reason `birth_date_disagrees` | Identity outputs change by design; decision thresholds and gate limits do not (§3) | Expected differences, accepted only under §6's rule (class E) |
| 8.5 Public-names scenario | `NAMES=public`; derived tables committed; sources downloaded by hand only to verify them | Optional; not in upstream's reference (original names) | Not in the campaign plan (A-44) |
| 8.8 Consolidated benchmark | Six stages, three runs each, at 1x, 10x and 30x; one dataset fingerprint per factor | The released timings and memory the sizing needs | §5 |
| 8.9, 8.10 Write-up, ADRs | Documentation, eight retrospective ADRs, `CHANGELOG.md`, `CITATION.cff` | None | Cite where relevant |
| Change batch | `--seed` and `--as-of` make the scale benchmark's batch repeatable: rows in a fixed order, a synthetic clock. `make changes` and `cdc-check` are still unseeded | The source of upstream's run-to-run variation in the scale suite (the cancelled EOB count of the [v0.3.0 correction](releases/v0.3.0.md#correction-2026-12-08)) is gone there | Stricter comparison in the scale suite (§6) |
| Fixes | FHIR validation counts a code of an unresolvable system as unverified, not an error; the benchmark's pipeline of another ref no longer keeps the harness's files | Validation report counts can change between versions | Class Q (§6) |
| Known limitations | Identity gates still fail at 10x and 30x (not relaxed); 30x peak memory 9.7 GB against about 11 GB; no dbt CPU time; APIs not run at scale | Carried over ([matrix](compatibility-matrix.md#known-upstream-limitations-carried-over)) | §5 for memory |

## 3. Impact on what exists

Confirmed by reading the code at the tag:

- **Unchanged interfaces.** `requirements.txt`, `docker-compose.yml`, the legacy schema, the
  Synthea version, the terminology inputs and `ingestion/lakehouse.py` are identical to v3.5.0.
  The Makefile keeps every target the adapters call (`pdr-step`); of their recipes only `scale`
  (optional `SEED`, `NAMES`) and `dq-history` (optional `ARCHIVE_ONLY`) changed, and nine targets
  were added. The images change only by the upstream source
  they carry; `tools/inputs/inputs.lock.json` needs no new input for the original-names scenario.
- **Build patches apply unchanged.** `0001-lakehouse-object-storage-data-path.patch` and
  `0002-dbt-profile-object-storage-targets.patch` pass `patch -p1 --forward --dry-run` on v3.6.0;
  the files they touch are byte-identical. The object storage proposal to upstream was not
  adopted, so the patch stays (D-33).
- **The Docker shim's surface is unchanged.** The v3.6.0 benchmark calls the same commands as
  v3.5.0 (`docker compose`, `docker exec ... psql`, `docker stats --no-stream`, `docker volume rm`);
  `scripts/evidence.py` adds a streamed `docker exec ... psql` (the same subcommand). Expected to
  work; to be verified by running it (0.5-03), not assumed.
- **Evidence facts on the adapted path.** `evidence.py` records the pipeline commit with
  `git rev-parse` (the patched build copy is a `git archive` export with no `.git`: the adapters must set `DQ_COMMIT` and
  `EVIDENCE_PIPELINE_COMMIT` to the pinned commit), the CPU model from `/proc/cpuinfo`, and GitHub
  runner variables (absent on Fargate: recorded as not recorded, which the format allows).
- **Quality criteria unchanged.** The decision thresholds in `member_xref` and
  `pbm_duplicate_pairs`, the dbt variables, the Splink comparison levels and prediction cut-off
  (0.01), and the numeric limits of the identity gates (`assert_identity_match_quality.sql`,
  `scale_check.py`) are identical to v3.5.0. Nothing in this project changes them (CLAUDE.md).
- **Upstream work not to duplicate.** Upstream already compares the terminology check across
  versions (`make terminology-equivalence BASE=v3.5.0`) and runs a pipeline of another ref on the
  same data (`pipeline_ref`); §6 reuses both instead of rebuilding them.

## 4. Compatibility matrix

Updated in [compatibility-matrix.md](compatibility-matrix.md): a v3.6.0 column confirmed at
`0f8e3d0` (the pin still reads v3.5.0), new rows for runtime dependencies and the public-names
scenario, and the carried-over limitations as of v3.6.0. No row needs an infrastructure redesign.

## 5. Sizing assumptions (updated, estimate)

Owner's direction (2026-12-08): keep 4 vCPU / 16 GB as the reference shape; recompute the variable
processing from the new times; do not apply the same reduction to the RDS charge.

- **Task shape kept at 4 vCPU / 16 GB.** Upstream's 30x full build: 2,814.1 s → 201.4 s (−92.8%,
  medians of three runs, rerun baseline → release), peak memory 8,494 → 9,749 MB (measured
  upstream). On a 16 GB task the peak leaves about 6.5 GB of the task's memory, but only about
  1.2–1.4 GB below the DuckDB limit upstream's runners had (10,991–11,188 MB on 15.3–15.6 GB).
  The limit DuckDB derives inside a Fargate task is not known (hypothesis until a run records
  `limits.duckdb_memory_limit`, an evidence fact).
- **Variable processing recomputed** (`cost/cost-model.json`, C2, C4 and alternatives B–D): run
  hours from v3.6.0's whole benchmark medians in the release stage (83.8 s, 238.7 s, 482.5 s at
  1x, 10x, 30x) with the same 5x allowance as before, rounded up to 0.01 h: 0.12, 0.34 and 0.68 h
  (were 0.25, 0.5 and 1.0, from `main` timings of 96 s, 284 s and 737 s).
- **RDS unchanged.** `infra_hours` (11 for C2), and with it the RDS instance hours, storage and the
  prorated lines, are not reduced: the databases' hours depend on deployment, loading, resets and
  the run plan, not on the dbt build.
- **Result (gross list prices, us-east-1 snapshot of 2026-12-07, 30% contingency, estimate):**

| Campaign | Before | After | Of which compute (before contingency) |
|---|---:|---:|---|
| C2 benchmark | 10.48 | **9.77** | 1.47 → 0.95; RDS 3.70 unchanged |
| C4 ARM64 and Spot | 9.50 | **8.79** | 1.58 → 1.07 |
| Planned campaigns | 30.74 | **29.32** | against 35 allocated, USD 15 reserve untouched |
| Alternatives B / C / D (benchmark) | 10.48 / 16.40 / 22.68 | 9.77 / 15.68 / 21.96 | same run plan |

  The large drop the release reports was mostly priced already: C2 assumed `main`'s timings after
  item 8.2. Against v3.5.0's timings (the sensitivity line, USD 14.21) the benchmark is 31% cheaper.
- **Memory sensitivity:** the same C2 with 20 GB costs USD 9.86 (+0.09), with 30 GB 10.08. Proposed
  trigger to move to 4 vCPU / 20 GB (A-42): an AWS 30x run whose recorded peak exceeds 10.5 GB,
  any out-of-memory, or a recorded DuckDB limit below 11 GB.
- **Not changed:** C1 and C3 (their pipeline hours are dominated by steps other than the full build
  at 1x: deployment, Synthea, validation, APIs, drills); arm64 timings (not measured, assumed equal:
  hypothesis); the price snapshot (re-priced in v0.7.0, R-05).

## 6. Local regression and 1x comparison

Two separate questions, on the **same synthetic data**:

1. **Equivalence (`local-1x-equivalence`):** does the AWS adaptation still reproduce upstream,
   now v3.6.0? Reference (upstream v3.6.0 unmodified) against adapted (v3.6.0 through the adapters),
   with a second reference run as the control, on x86_64 and arm64, suites `ci` and `scale` at 1x;
   the v0.3.0 method (D-35) and the row exclusion of v0.4.0.
2. **Regression (`local-regression`):** does moving from v3.5.0 to v3.6.0 change only what upstream
   says it changes? The v3.5.0 pipeline and the v3.6.0 pipeline on the same dataset, each on the
   upstream side and on the adapted side.

**The same synthetic data**, defined by upstream's own fingerprint (`dataset.fingerprint` in the
evidence package: the legacy tables, the PBM feed, Synthea's output and the terminology releases):
seed 42 for the legacy generator, the PBM feed and the change batch; one `--as-of` reference date;
Synthea v4.0.0 with its pinned seeds and population; the terminology inputs of
`tools/inputs/inputs.lock.json` (one NDC snapshot); original names. The dataset is generated once
by v3.6.0's generators and both pipelines run on it, as upstream did for its own rerun baseline
(`pipeline_ref`: the v3.5.0 pipeline on the phase-8 harness's data). Every compared run must show
the same fingerprint, or the comparison stops. Synthea's unstable resource types are left out as
upstream does (`CarePlan`, `AllergyIntolerance`).

**Classes of difference, decided before any run** (from §2 and the dbt lineage at the tag):

| Class | Relations or values | Rule |
|---|---|---|
| E: expected, identity | The 7 changed identity models (`identity_matches_splink`, `identity_pbm_duplicates_splink`, `identity_people`, `member_xref`, `pbm_duplicate_pairs`, and the new `identity_eval_metrics`, `identity_pr_curve`) and the 10 that depend on them (`identity_matches_deterministic`, `identity_review_queue`, `identity_review_audit`, `identity_match_quality`, `identity_dedupe_quality`, `pbm_persons`, `fct_pbm_claims`, `fhir_patient`, `vd_legacy__patient_demographics`, `fhir_view_parity`), and report values computed from them | Accepted across versions only if all three hold: (a) the relation is in this list; (b) on v3.6.0 the adapted side equals the reference side there (question 1); (c) the identity figures equal upstream's published 1x figures for seed 42 and original names: v3.6.0 linkage recall 97.33% with 0 wrong links, review queue 93, dedupe recall 96.81% at 100% precision, no identity gate failed; v3.5.0 96.29% / 0, 122, 67.02% / 100% |
| T: expected, no output change | `terminology_code_check` (8.2), the `vd_*` SQL on FHIR views (8.3) | Must be identical across versions (`EXCEPT ALL` 0 rows both ways), checked with upstream's `make terminology-equivalence BASE=v3.5.0` for the terminology check; any difference is a regression |
| Q: expected, quality metadata | `quality_runs`, `quality_history`, the quality snapshot's metric list (new identity evaluation metrics), `rules_version`, the FHIR validation's unverified-versus-error counts | Listed and explained per item; a value outside the listed change is a regression |
| R: everything else | Every other relation, row count and report value | Must be identical across versions; any difference is a **regression** |

Run-to-run variation stays measured with the control run, but **per upstream version**: the
committed catalogue (`tools/equivalence/upstream_variation.json`) was measured on v3.5.0 and does
not carry over. In the `scale` suite the repeatable change batch should remove most of it; the
`ci` suite keeps the unseeded `make changes`. The database container-metric row exclusion of
v0.4.0 stays, with its exact count check.

Alternatives considered:

| | Regression check | Assessment |
|---|---|---|
| A | Compare v3.6.0's AWS results only with upstream's published figures | Cheap, but tables are not published row by row: a regression outside the identity figures would go unseen |
| B (recommended) | Both pipelines on one fingerprinted dataset, differences classified in advance (E, T, Q, R), identity accepted only with the three conditions | Catches regressions in every relation; reuses upstream's `pipeline_ref` and terminology equivalence; costs two more 1x runs per side |
| C | Accept a cross-version difference if it also varies between two runs (the v0.3.0 catalogue rule) | Rejected: it would accept an identity regression inside a relation that varies, the failure the v0.3.0 correction found |

Where it runs: locally and on free GitHub-hosted runners (`equivalence` workflow, a new
`regression` job), x86_64 and arm64; no AWS.

## 7. Evidence format

| | Option | Assessment |
|---|---|---|
| A | Keep the v0.4.0 sidecar (`aws-facts.json`) | Works, but a second format beside a released one |
| B | Write AWS facts into upstream's package manifests | Changes upstream's packages after the fact; their sums must be recomputed |
| C (recommended) | An outer package in upstream's format (its `write_package`, `FORMAT`, facts with provenance) holding the AWS facts, with upstream's packages nested unchanged | `make evidence-verify` and `evidence.py verify` check both levels; upstream's packages stay byte-identical; the sanitizer runs before sealing, as now |

## 8. Proposed items (v0.5.0)

| Item | What | Proof |
|---|---|---|
| 0.5-01 | Pin v3.6.0 (`upstream.lock`, `release-gates.json`'s required commit), after approval; patches re-checked by `prepare.sh` | Gate check; `prepare.sh` |
| 0.5-02 | Images rebuilt from v3.6.0 (with the base renewal of A-38 first, if approved), scanned | `images` workflow, SBOMs, scan gates |
| 0.5-03 | Adapters on v3.6.0: the `ci` sequence and the 1x benchmark with `--seed`, `--as-of`, evidence packages, `DQ_COMMIT` and `EVIDENCE_PIPELINE_COMMIT` | Integration tests; `make evidence-verify` on the adapted side |
| 0.5-04 | 1x equivalence on v3.6.0, per-version variation catalogue | `equivalence` workflow, both architectures |
| 0.5-05 | Cross-version regression (§6), classes E, T, Q, R | New `regression` job; report per class |
| 0.5-06 | AWS evidence as an outer package (§7), in the lifecycle simulation | Lifecycle workflow; `evidence.py verify` |
| 0.5-07 | Sizing re-checked against the evidence of 0.5-04 (memory facts) | Cost model; this document |

## 9. Decisions requested

| ID | Proposal | Recommendation |
|---|---|---|
| A-40 | Adopt upstream v3.6.0 (`0f8e3d0`) as the v0.5.0 baseline; move the pin and the v0.5.0 gate's required commit only when its items start | Accept |
| A-41 | Regression and equivalence as in §6: one fingerprinted dataset, classes E, T, Q, R decided in advance, identity accepted only under the three conditions, variation catalogue per upstream version | Accept |
| A-42 | Sizing as in §5 (already applied at the owner's direction): 4 vCPU / 16 GB kept, variable processing from v3.6.0's times, RDS window unchanged; move to 20 GB on the stated trigger | Accept |
| A-43 | AWS evidence as an outer package in upstream's format with upstream's packages nested (§7), replacing the v0.4.0 sidecar | Accept |
| A-44 | The public-names scenario stays out of the campaign plan (upstream's reference is the original names) | Accept |

A-38 (base image renewal) is best decided with A-40: renewed bases first, the v3.5.0 equivalence
rerun to show the renewal alone changes nothing, then v3.6.0, so a difference is never ambiguous.

## 10. Not verifiable without AWS

DuckDB's memory limit inside a Fargate task and the 30x peak there; RDS and S3 latency against the
5x allowance; arm64 timings on Graviton; everything listed in the v0.4.0 release notes.
