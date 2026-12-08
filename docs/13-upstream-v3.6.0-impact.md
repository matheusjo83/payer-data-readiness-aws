# AWS v0.5.0 impact assessment: upstream v3.6.0

Status: **approved** 2026-12-08 with conditions (D-46 to D-51 in [05-approvals.md](05-approvals.md));
**integration in progress** (§11). The text of §1 to §10 is the assessment as proposed; where the
build differs from it, §11 says so. AWS spend USD 0.00: no deployment, no AWS call, no account.
USD 29.32 (§5) is a revised estimate, not a measured cost.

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

## 11. As built (integration, local and free CI only)

Order of execution as approved: base images, then v3.5.0's equivalence, then v3.6.0.

- **Base images (D-46).** No newer `python:3.12-slim` or `postgres:16` was published after the
  pinned digests; old and new digests are recorded as identical
  ([evidence](evidence/v0.5.0/base-images.md)). The v3.5.0 equivalence with those images is the
  v0.4.0 run, so the condition "stop if v3.5.0 does not pass" was met without a change.
- **Pin (0.5-01, D-47).** `upstream.lock` at v3.6.0 `0f8e3d0`; both build-time patches apply
  unchanged; the v0.5.0 gate requires that commit.
- **Equivalence (0.5-03, 0.5-04, D-48).** The scale suite's fingerprint has an `exact` section:
  the initial dataset's fingerprint from upstream's evidence package, the change batch's
  parameters (seed, as-of date, clock, events) and every legacy table after the batch, digested.
  A difference there is never accepted as run-to-run variation, and a control run that differs
  there breaks the basis. The `ci` suite runs upstream's unseeded `make changes`: kept as a CI
  test, and its report says it is not evidence of exact equivalence. The variation catalogue is
  per upstream version (`tools/equivalence/upstream_variation/<version>.json`).
- **Regression (0.5-05, D-48).** Workflow `regression`, kept apart from `equivalence`:
  upstream's scale benchmark at 1x for the v3.5.0 pipeline on the v3.6.0 harness (upstream's own
  `pipeline_ref` method, `tools/regression/overlay.py`), for v3.6.0, and for a control run of
  v3.6.0, on the reference and the adapted side (x86_64). `tools/regression/classify.py` first
  requires the same data, exactly, on every run, then sorts each difference into E, T, Q, R (§6).
  Condition (c) compares every run with upstream's published 1x figures
  (`tools/regression/published.json`); a divergence is reported for investigation, and no
  threshold is read or changed. Explanations of Q differences go in `explained.json`, written
  only after reading a difference and its upstream cause.
- **Memory (0.5-07, D-49).** `adapters/pdr_adapters/memory.py` keeps three numbers apart: the
  process peak (upstream's `peak_rss_mb`, from `ru_maxrss`), the container's effective limit
  (cgroup v2 or v1, the ECS task metadata endpoint when ECS sets it, and the memory the operating
  system reports) and DuckDB's `memory_limit`. Measured with DuckDB 1.5.6: `MB` is 10^6 bytes,
  so upstream's `10991MB` on a 16 GB runner is 10.2 GiB. Upstream derives the limit as 70% of the
  memory the operating system reports, not of the container's limit, so on a 16 GB task it is
  below 11 GB by construction: the R-22 check reports "check DuckDB's configuration first", and
  enlarging the task is considered only if the process peak itself passes the trigger. `pdr-step`
  writes the facts after the `scale` step, inside the task; the equivalence's scale suite writes
  them as `memory.json`.
- **Evidence (0.5-06, D-50).** `tools/lifecycle/evidence.py` writes an outer package of upstream's
  format (kind `aws-campaign`), with upstream's packages nested as `upstream-<name>/`, unchanged:
  each is verified first and refused, not rewritten, if the sanitizer would change it; the
  manifest records the SHA-256 of each nested manifest and sums, and `verify` checks them.
  Deviation from §7: the format is implemented in this repository rather than imported from
  upstream's `scripts/evidence.py`, because the export runs where upstream's tree is not present;
  a unit test asserts the constants are upstream's and that upstream's `verify` accepts the outer
  package with an upstream-written package nested, and the lifecycle workflow runs upstream's
  `verify` on the exported package. `aws-facts.json` is retired: its consumers were checked
  first, and nothing read it but the sums check; its facts are the manifest's `aws.*` facts.
- **Found by the first 1x run on v3.6.0 (negative results, kept).** (1) The assessment said the
  Docker surface was unchanged; it was not. `scripts/evidence.py` adds `docker exec ... psql -v
  ON_ERROR_STOP=1` (the legacy table digests), which the shim refused, so the adapted `scale` step
  failed on both architectures. The shim now accepts exactly that variable (it always set it) and
  refuses any other. It also adds `docker version` and `docker inspect`; on AWS the shim refuses
  them, upstream's `run()` returns nothing and the facts `versions.docker` and
  `versions.containers` are empty, which is true of a Fargate task; image digests are in the outer
  package. (2) Upstream's `scale-check` requires the fact `cache.terminology` in CI, which its
  workflow sets from its own cache step; this repository's workflows had not set it, so the
  check failed on the reference side as well. Both workflows now set it from the staged-inputs
  cache, restored with `fail-on-cache-miss`, hence always a hit.
- **Same data, measured on the first run (equivalence run 48076553126, scale suite, reference and
  control).** Within an architecture every exact item is identical: upstream's initial dataset
  fingerprint, the change batch's parameters (seed 42, as-of 2026-09-28, fixed clock, 330 events)
  and the nine legacy tables after the batch was applied. Across architectures the legacy tables
  after the batch are identical, but upstream's dataset fingerprint is not: of the 25 input files,
  only Synthea's `Patient.ndjson` differs between x86_64 and arm64 with the same seed. Hypothesis,
  not verified: decimal values Synthea computes with Java's `Math` functions, whose intrinsics may
  differ by CPU. Every exact comparison is within one architecture, and the regression runs on
  x86_64, the architecture of upstream's published figures.
- **Memory facts, measured at 1x on GitHub-hosted runners (not a task limit).** Process peak
  2.33 to 2.47 GiB; no cgroup limit, so the effective limit is the memory the runner reports
  (15.33 GiB x86_64, 15.57 GiB arm64); DuckDB's limit as written by upstream, 10991MB (10.24 GiB)
  on x86_64 and 11159MB (10.39 GiB) on arm64. The R-22 configuration check fires on x86_64 and
  not on arm64 only because the runners report different memory: the trigger compares a derived
  value, which is why it asks for a configuration check first.
- **First regression run (run 48079452121, x86_64), measured; result: not shown free of
  regression, pending a criterion decision.** Every run had the same data, exactly, and every run
  reproduced upstream's published 1x identity figures (v3.5.0: 96.29% / 0 / 122 / 67.02% / 100%;
  v3.6.0: 97.33% / 0 / 93 / 96.81% / 100%). The 1x equivalence on v3.6.0 passed on both
  architectures (run 48079459885). Classes T, Q and R, identical on both sides, were not clean:
  - The lineage of §6 was incomplete (negative result). `dbt ls` on v3.6.0 gives 22 descendants
    of the seven changed identity models; §6 lists 17. Missing: `fhir_explanation_of_benefit`,
    `fhir_explanation_of_benefit_basis`, `vd_legacy__eob_items`, `vd_legacy__eob_summary` and
    `terminology_code_check` (PBM pharmacy claims are exported only when identity links the
    cardholder, through a macro that hides the reference from a reading of the model files).
  - EOB: 73 PBM pharmacy EOBs only in v3.6.0, 30 only in v3.5.0; every EOB present in both is
    identical. `vd_legacy__eob_*`: every differing row belongs to one of those 103 EOBs; rows of
    unchanged EOBs are identical. `terminology_code_check` differs only in its counts
    (`resources`, `occurrences`).
  - The classifier judged T as "identical across pipelines", but the approved T test is upstream's
    `make terminology-equivalence BASE=v3.5.0`, which runs both versions of the model on the same
    tables; not yet wired (its base comes from git, absent in the copies). Implementation error.
  - Also listed and not yet explained: a model new in v3.6.0 (`silver.first_name_nicknames_public`,
    public-names scenario, built though the scenario is out of this cycle), Splink candidate pairs
    in the benchmark summary, and 117 quality-metadata items (scale check and quality history).

- **Regression criterion refined, stricter (D-52), and implemented.** A difference must be shown to
  come from identity, not only to sit downstream of it:
  - Lineage: `tools/regression/lineage.json` is `dbt ls --select <changed>+` on the pinned tag
    (22 models, dbt-core 1.12.5), with its command; `tools/regression/lineage.py --check` runs in
    CI (job `adapters`) and fails when dbt and the file disagree. Class E reads it.
  - `terminology_code_check`: the `regression` workflow runs upstream's
    `scripts/terminology_equivalence.py` after the benchmark on every run, as upstream's scale
    workflow does: head and control check v3.5.0's model on the v3.6.0 build, base checks
    v3.6.0's model on the v3.5.0 build (the script reads the other version from git, so it is
    given the clone of the run's own release with the other tag fetched). Equal on base and head,
    on both sides, plus the identity link of its input EOBs; otherwise a regression.
  - EOB relations (`fhir_explanation_of_benefit`, its basis, `vd_legacy__eob_*`): rows of
    unchanged EOBs exactly equal; each other EOB recorded by key and linked only if it is a PBM
    claim with unchanged source columns in both versions, its cardholder's `member_xref` row
    changed, and the EOB exists in each version exactly when that version's `fct_pbm_claims`
    marks the claim linked and within eligibility (upstream's export rule). Any other EOB is a
    regression. Identity descendants of class T without a same-input check
    (`vd_legacy__patient_demographics`) must be identical.
  - Quality metadata compared item by item: metric by metric (`gold.quality_history`), column by
    column (`gold.quality_runs`), check by check by name (upstream's scale check; its list grows,
    so positions are no longer compared: most of the 117 items were index shifts). Each item needs
    an entry in `tools/regression/explained.json` with its upstream cause; counts are verified
    (metric rows move by the metrics added minus removed, EOB volumes and terminology code counts
    by the linked EOBs' net, check totals by the checks added minus removed). A duration or
    resource reading is accepted as run-to-run variation only if the control run varies in the
    same metric. Unexplained items stay pending and fail the report.
- **The refined classifier on run 48079452121's reference artifacts (measured; no terminology
  report yet, so not a result):** EOB identity link passed: 103 EOBs differ (73 only in v3.6.0,
  30 only in v3.5.0, none changed in content), all 103 linked, 0 rows of unchanged EOBs differ in
  any of the four EOB relations. The new seed `silver.first_name_nicknames_public` (item 8.5) is
  read by `identity_people` only when the dbt var `name_scenario` is `public`; the run uses
  original names. dbt ls counts 68 models and 289 tests at v3.5.0, 70 and 304 at v3.6.0, none
  removed, matching `dbt_models` and `dbt_tests pass` (+15). Still pending: `parquet_files`
  134 to 140 and the catalog size 12.7 to 13.0 MB (hypothesis: the new relations; not shown),
  and the terminology equivalence, which needs the rerun.
- **Second regression run (run 48107033204, x86_64), measured; result: not shown free of
  regression, 0 regressions, 2 items pending per side.** The classify job itself failed first
  (implementation error, negative result): reading `quality_runs.run_at`, a timestamp with time
  zone, made DuckDB import `pytz`, which the job does not install; fixed by reading the columns
  as text in SQL, and the reports were produced from the run's artifacts with only the job's
  `duckdb`. A regular expression of `explained.json` (`^eval_[a-z_]+$`) also missed the seven
  `*_f1` evaluation metrics; corrected to allow digits. On both sides: same data exactly; every
  run reproduces the published identity figures; upstream's terminology-equivalence equal on all
  five runs (head and control: v3.5.0's model on the v3.6.0 build, 189,840 rows each way, 64
  aggregate rows; base: v3.6.0's model on the v3.5.0 build, 189,754 rows; 0 rows differ, no
  null codes); 103 EOBs differ (73 only in v3.6.0, 30 only in v3.5.0), all 103 linked to a
  `member_xref` change, 0 rows of unchanged EOBs differ; no R regression. Pending, not explained:
  reference side `parquet_files` (134 to 140) and the catalog size (12.8 to 13.0 MB), both
  identical in head and control; adapted side the catalog size (12.7 to 13.0 MB) and
  `cdc / slot_max_pending_mb` (0.21 to 0.40 MB; the reference side reads 0.65 on all three runs;
  the adapted side has no control run of its own, so variation cannot be shown).
- **Storage items investigated (run 48111549901, measured).** `snapshot.py export` now records
  DuckLake's own metadata per table (`lakehouse_storage.json`). Upstream's benchmark counts every
  `.parquet` under `data/lakehouse` and runs `dbt_build` then `dbt_rebuild` with no snapshot
  cleanup, so a table built twice keeps two files. The +6 files are the three new relations of
  v3.6.0 (`identity_eval_metrics`, `identity_pr_curve`, the seed `first_name_nicknames_public`),
  two files each; every table present in both versions has the same files. The three counts
  agree: benchmark 134 to 140, disk at export 135 to 141, metadata without dbt's `__dbt_backup`
  copies 139 to 145 (their metadata rows outnumber the files on disk). Catalog size: the only
  table present in both versions that stores differently is `bronze._quality_metrics` (+21
  inlined rows, the metrics v3.6.0 adds); the rest is the new relations' metadata (231 to 235
  catalog relations). The catalog's bytes also differ between head and control (16 KB, page
  granular). Both items are now verified per run (`storage_files`, `storage_catalog` in
  `explained.json`): the benchmark's file delta must equal the metadata's, and every table that
  stores differently must be new in head, an identity relation, or quality metadata moving by
  exactly the metrics added. With that rule, the run's reports: 0 regressions, 0 pending, on both
  sides.
- **`cdc / slot_max_pending_mb` on the adapted side varies between runs of the same pipeline
  (measured, negative result for single-run judgement).** v3.5.0: 0.21, 3.09, 0.21 MB; v3.6.0:
  0.40, 0.40, 0.21 MB (runs 48107033204, 48110763711, 48111549901); the reference side reads
  0.65 MB on all nine runs. It was absent from run 48111549901's report only because the two
  readings coincided. A single regression run cannot show this on the adapted side, which has no
  control run of its own; the item is not closed by that run's result.
- **Adapted control run (D-53), implemented.** The `regression` workflow adds `run (adapted,
  control)`: a fresh GitHub-hosted runner, same architecture (ubuntu-24.04 x86_64), commit, lock,
  images, dataset and seeded change batch as `run (adapted, head)`; its data must match exactly
  like every other run's. It measures the adapted side's variation and is reported only: the
  control that accepts run-to-run variation stays the reference one. `snapshot.py export` now
  writes every raw slot observation (`cdc_slot_status.json`, one per CDC sync, as upstream's
  loader records it). `explained.json` section `open` declares
  `cdc / slot_max_pending_mb` open on the adapted side: pending on every run whatever the run
  shows, with each run's peak and its raw observations side by side, none dropped, until there is
  evidence for an objective criterion.
- **First run with the adapted control (run 48118217967, x86_64), measured.** Same data, exactly,
  on all six runs. Reference report: no regression, 0 pending. Adapted report: 0 regressions,
  1 pending, the open slot item. Its readings, every raw observation kept (one per CDC sync, two
  syncs per run: initial load and incremental; the peak is the second):

  | Run | Side | Version | Observations: pending bytes | Peak (MB) |
  |---|---|---|---|---|
  | base | adapted | v3.5.0 | 64; 3,059,504 | 2.92 |
  | head | adapted | v3.6.0 | 82,144; 218,448 | 0.21 |
  | adapted control | adapted | v3.6.0 | 64; 423,592 | 0.40 |
  | control | reference | v3.6.0 | 0; 683,752 | 0.65 |
  | head (other side) | reference | v3.6.0 | 0; 683,760 | 0.65 |

  The two adapted runs of the same pipeline differ (0.21 and 0.40 MB): the metric is not
  deterministic on the adapted side; the reference side differs by 8 bytes. Across the four
  regression runs the adapted side has read, for v3.5.0, 0.21, 3.09, 0.21, 2.92 MB and, for
  v3.6.0, 0.40, 0.40, 0.21, 0.21, 0.40 MB. Fact from upstream's code: the reading is
  `pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn)`, and the current WAL position is
  server-wide, so any WAL the legacy server writes between the two syncs counts, not only the
  change batch. Which server activity differs on the adapted side is not shown (hypothesis, for
  example checkpoints and their full-page images). The item stays open: two readings per run and
  a handful of runs are not enough for a tolerance.
- **WAL instrumentation and five adapted controls (D-54), implemented.** `tools/regression/wal_probe.py`
  polls the legacy server every 0.5 s during the benchmark, read only (no forced checkpoint): local
  and server time, `pg_current_wal_lsn()`, each slot's `confirmed_flush_lsn` and `restart_lsn`, raw
  `pg_stat_wal` and `pg_stat_bgwriter`; failed samples (the benchmark recreates the server) are
  kept. `tools/regression/wal_report.py` places the same points in every run from the loader's own
  observations (A before sync 1, B sync 1 confirmed, C before sync 2, D sync 2 confirmed) and
  reports, between B and C, the WAL advanced against the slot confirmed, with the counter deltas;
  associations with full-page images and checkpoints are listed as associations only. The
  workflow runs five adapted controls of v3.6.0 (`reg-adapted-control-1` to `-5`, control 1 being
  the adapted report's side control) and publishes the report for every run, extremes included,
  without a verdict.
- **Slot backlog investigation, first instrumented run (run 48128149366), measured; evidence in
  [evidence/v0.5.0/slot-backlog.md](evidence/v0.5.0/slot-backlog.md).** Ten runs, five of them
  adapted controls of v3.6.0. Implementation error first (negative result): the report's first
  version expected sync 1 to confirm the slot; sync 1 creates it, so its points were wrong
  (negative intervals); corrected to backlog = WAL position at sync 2 - slot start. The probe's
  backlog equals the loader's on all ten runs. Adapted side: the slot starts at the same LSN on
  six of seven runs and about 205 KB later on one (a burst written before the slot existed); the
  WAL position at sync 2 is the same on five and 22.6 KB lower on two. No checkpoint in the
  interval on any run. Hypothesis: background activity on the legacy server whose timing against
  the syncs varies. The earlier 2.92 and 3.09 MB readings are not reproduced here. The item
  stays open.
- **Autovacuum and autoanalyze counters in the probe (D-55), implemented.** The probe also reads,
  read only, each table's `autovacuum_count`, `autoanalyze_count` and last times
  (`pg_stat_user_tables`); the report places every increase against the slot's creation and
  sync 2, with the WAL the server wrote between the two samples (all writers). Association only.
- **Second instrumented run, with autovacuum counters (run 48131785450), measured; evidence in
  [evidence/v0.5.0/slot-backlog.md](evidence/v0.5.0/slot-backlog.md).** On all ten runs the
  autovacuum and autoanalyze of the seven legacy tables fall between slot creation and sync 2,
  in two probe intervals whose WAL sums to about 205 KB (adapted) and 219 KB (reference): the
  size of the burst that fell before the slot on the 218,512-byte reading. Association, not a
  proven cause. Unexplained: a 22.6 KB write on two runs, the earlier 2.92 and 3.09 MB readings.
  The reference report's one pending item is `quality_runs.run_at`: head and control snapshot in
  the same second, so the measurement rule did not accept it; rule unchanged. The slot item
  stays open.
- **Clock columns in the measurement rule (D-56), implemented.** For `quality_runs.run_at` and
  `duration_seconds` only (`"control_differs_from": "base or head"` in `explained.json`), a
  difference counts as run-to-run variation when the control differs from base or from head.
  Re-run locally on run 48131785450's reference artifacts: `run_at` becomes run-to-run variation
  and the reference report NO REGRESSION, 0 pending. Other measurements unchanged.
- **PAS Subscription failure, cause found (local experiment, measured; evidence in
  [evidence/v0.5.0/pas-subscription.md](evidence/v0.5.0/pas-subscription.md)).** The published
  `subscriptions-backport.r4#1.1.0` tarball ships an index listing 0 of its 23 resources; the
  staged installation keeps it and the validator then loads none of the extensions. With the
  validator's own installation, or with that index removed, the Subscription validates with 0
  errors. Fix proposed as A-46; criterion for `slot_max_pending_mb` proposed as A-45.
- **D-57 and D-58, implemented (pending validation in CI).** D-57: `pdr_adapters/inputs.py` drops
  a staged FHIR package's shipped `package/.index.json` in the installed copy, after the
  tarball's SHA-256 check; the `fhir-validate-all` exclusion is removed from
  `tools/equivalence/volatile.json`. D-58: `snapshot.py` exports `cdc_capture.json` (the
  loader's watermark, `bronze._cdc_state.last_commit_lsn`, and per change table the row count and
  an order-independent digest of the captured content without `_lsn` and load metadata);
  `wal_report.slot_gate` judges, per run, the loader's and the probe's backlog at the same point
  (the loader's implied WAL position within the probe's samples around its observation) and the
  slot's confirmation after sync 2 against the consumed position; `classify.py` replaces the open
  item by the slot gate (CDC content identical on every run of the report, both conditions on
  each run; missing evidence fails), `slot_max_pending_mb` reported as a diagnostic.
- **D-57 and D-58 validated on branch `a45-a46-slot-gate-pas-index` (measured).** Equivalence run
  48144038453: `fhir-validate-all` exits 0 with 0 errors on the PAS Subscription on all six CI
  runs (reference, adapted and control; x86_64 and arm64; packages installed on fresh runners).
  Three of four reports EQUIVALENT; `ci-arm64` NOT SHOWN EQUIVALENT on one report value,
  `fhir_prior_auth.json notifications.y_retry_gaps[4]` (reference 33, adapted 32, control 33 s):
  upstream's notification retry gaps, wall-clock seconds rounded, which upstream's own check
  accepts within -1 to +3 s; independent of the package index; left as found (no exclusion added
  without approval). Regression run 48144044905: NO REGRESSION on both sides, 0 pending; slot
  gate met on every run (captured CDC content identical across all runs of both sides; loader and
  probe backlog equal; `confirmed_flush_lsn` after sync 2 equal to the consumed position). CI run
  48144111074 green.
- **Retry gaps declared as timing (D-59).** `fhir_prior_auth.json notifications.[xy]_retry_gaps`
  are wall-clock seconds rounded to whole seconds; declared in `tools/equivalence/volatile.json`
  with the reason. The backoff stays compared through upstream's check `provider Y: retries after
  2, 4, 8, 16, 32 and 64 s (backoff)`, which must pass on both sides.
- **Equivalence after D-57 and D-59, on `main` (run 48151684690, commit f518b35, measured).** All
  four reports EQUIVALENT (ci and scale, x86_64 and arm64), step outcomes the same on both
  sides; `fhir-validate-all` exits 0 with 0 PAS Subscription errors on all six ci runs
  (reference, adapted, control; both architectures). The only step failing on both sides is the
  declared `dq-check` (upstream's history checks need upstream's own repository).
- **v0.5.0 package prepared for the owner's decision (2026-12-08).** Regression run 48157774099
  (commit ed6726c): NO REGRESSION on both sides, 0 pending, slot gate met. Evidence copied and
  sanitized into `docs/evidence/v0.5.0/` (four equivalence reports of run 48151684690, both
  regression reports); compatibility matrix header moved to the v3.6.0 pin; draft release notes in
  [releases/v0.5.0.md](releases/v0.5.0.md), not released.
