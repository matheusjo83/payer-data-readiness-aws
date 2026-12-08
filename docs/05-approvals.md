# Assumptions and decisions requiring approval

Status: AWS v0.1.0 decisions closed, 2026-12-07. Each item is either **decided** (by the
version-gated plan or another explicit instruction, with its source) or **open** (a proposal waiting for a decision).
Nothing open is acted on.

## Decided

| ID | Decision | Source |
|---|---|---|
| D-01 | Upstream baseline **v3.5.0** (`fb4d005`); upstream `main` never consumed | Version-gated plan §1 |
| D-02 | Authorized now: AWS v0.1.0–v0.4.0 only; **USD 0.00** AWS spend; no `terraform apply`, no AWS resources, no paid API calls | Plan §2 |
| D-03 | Releases v0.5.0–v1.0.0 blocked by their upstream releases and approvals | Plan §7–12 |
| D-04 | Planning allocations for the first cycle: smoke 3, benchmark 12, optimization 10, reliability and load 10, contingency 15 (USD 50) | Plan §13 |
| D-05 | Region us-east-1; campaign cap USD 50; infrastructure lifetime ≤ 24 hours; budget alerts at 5/10/20/35; suspend optional work at 20; preventive shutdown at an estimated 35 | First brief §4 |
| D-06 | No promotional credits assumed; free tier never assumed | Both briefs |
| D-07 | Upstream repository not modified | Both briefs |
| D-08 | **Primary architecture B** (serverless hybrid: ECS Fargate, RDS PostgreSQL, S3, Step Functions), ADR 0001 accepted | Approved by Matheus Julio de Oliveira, 2026-12-07 (former A-01) |
| D-09 | ADRs **0002–0008 accepted** as written (former A-02) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-10 | A **dedicated AWS account** for experiments, holding no unrelated resources (former A-03, R-09) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-11 | Benchmark database class **db.m7g.large** (non-burstable), not t4g (former A-04, R-20) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-12 | Lakehouse data path on **S3**, with a 1x task-storage comparison (former A-05, ADR 0005) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-13 | Experiment networking **without NAT**: tasks in a public subnet with no inbound rule (former A-06, ADR 0004, R-16) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-14 | **SSE-S3** and AWS managed keys in experiments; CMKs only in production-like projections (former A-07, ADR 0006) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-15 | Authorization amounts are **gross USD before taxes**; the account owner confirms the billing currency and tax treatment before v0.8.0 (former A-08, R-21) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-16 | Upstream quality history, archive and dashboard **stay in GitHub**; AWS runs emit snapshots and evidence in the same format (former A-09) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-17 | Repository **public, MIT license**, conditional on D-18 (former A-10, R-14) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-18 | Evidence publication policy accepted: no account IDs, ARNs with account IDs, endpoints or credentials; reviewed before any publication (former A-11, 08-security-requirements.md) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-19 | The GitHub repository `payer-data-readiness-aws` will be created **under the upstream owner**, with GitHub-hosted runners for CI; the creation itself is done only on a separate explicit instruction (former A-12); **created 2026-12-07** on that instruction | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-20 | Own thin Terraform modules; no community registry modules (former A-13) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-21 | Offline policy tests as `terraform test` assertions with mocks, Python for JSON artifacts; conftest on mocked plan JSON dropped; **ADR 0009 accepted** (former A-14) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-22 | TFLint (AWS ruleset) and Checkov; findings fixed or waived with a reason (former A-15) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-23 | Deployment profiles as `.tfvars.json`, cross-checked against the cost model (former A-16) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-24 | Toolchain pinned: Terraform 1.17.3, AWS provider 6.75, TFLint 0.66.0, Checkov 3.4.14; local tools in git-ignored `.tools/` with checksum verification (former A-17) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-25 | Deployment guards in the repository checks: no plan or apply outside tests, no OIDC token, no AWS credential action, partial backend, placeholder account IDs only (former A-18) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-26 | Upstream enters the images through a SHA-verified fetch script and a Docker named build context (former A-19) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-27 | `pdr-step` entry point and a `docker` shim on PATH; upstream code unmodified, patches only if unavoidable and listed (former A-20) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-28 | Slot drill adapter without `pg_switch_wal`: WAL by writes, checkpoint if permitted or wait for `checkpoint_timeout`; compared with the upstream drill locally (former A-21) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-29 | moto server as the S3 emulator, plus local disk (former A-22) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-30 | Own interpreter for the ASL subset used, enforced by `check_repo.py` (former A-23) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-31 | One pipeline image for batch steps; API family as a multi-container task; `ecs` module extended (former A-24) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-32 | 1x equivalence on GitHub-hosted x86 and arm64 runners, manual and on release tags (former A-25) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-33 | Upstream v3.5.0 cannot use an S3 data path unmodified: a small, listed build-time patch of `ingestion/lakehouse.py` and `dbt/profiles.yml` (path handling only) keeps the S3 data path of ADR 0005; object-storage support proposed to upstream as a draft ([upstream-proposals/object-storage-data-path.md](upstream-proposals/object-storage-data-path.md)), filed only with the owner's approval (former A-26) | Approved by Matheus Julio de Oliveira, 2026-12-07 |
| D-34 | The in-VPC slot check Lambda reaches the legacy database with RDS IAM database authentication, as a dedicated LOGIN role with no other privilege; no Secrets Manager endpoint (former A-27, [§5d](11-runtime-adapters-design.md#5d-state-machines-and-the-local-harness-03-07-2026-12-07)); implemented before `cdc-slot-monitor` is deployed | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-35 | Equivalence criterion of v0.3.0: upstream runs twice (reference and control); a difference counts against the adapted run only if it never occurred between two unmodified upstream runs (this run's controls, pooled, or the committed catalogue of earlier runs); judged per relation; exclusions only in `tools/equivalence/volatile.json` with reasons ([§5e](11-runtime-adapters-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-36 | Ruff, ShellCheck, actionlint and zizmor, pinned, in CI (3.1) (former A-28, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-37 | OSV-Scanner on pinned requirements, Grype on the image SBOMs, one waiver file with reason, owner and expiry; Dependabot only for this repository's pins and Actions (3.2) (former A-29, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-38 | OIDC deploy workflow kept as a non-runnable template outside `.github/workflows/`; the lifecycle's deploy backend is `fake` while the release gate forbids cloud deployment (3.3) (former A-30, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-39 | Lifecycle stages in Python behind a backend interface, moto as the fake cloud, `lifecycle.yml` exercising GitHub's real failure, cancellation and timeout semantics (3.4) (former A-31, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-40 | Release gate check in CI on tag push and before every release (3.5) (former A-32, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-41 | AWS facts added to upstream's evidence package, no new format; reconciliation record as a JSON Schema (3.6) (former A-33, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-42 | Watchdog dry-run by default; destroy wrapper and residual audit tested with moto and a fake `terraform` (3.7) (former A-34, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-43 | Cost meter: `restricted` at an estimated USD 20, `shutdown` at USD 35, from the price snapshot (3.8) (former A-35, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-44 | Pattern sanitizer sharing `check_repo.py`'s patterns, stable placeholders, replacement counts in the evidence (3.9) (former A-36, [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-45 | Release v0.4.0 (DevSecOps, FinOps and lifecycle controls) as drafted in [releases/v0.4.0.md](releases/v0.4.0.md), AWS spend USD 0.00 | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-46 | Renew the base image digests `python:3.12-slim` and `postgres:16` in upstream.lock, recorded as its own change with the old and new digests; executed first: new images, then the v3.5.0 equivalence rerun, then the v3.6.0 integration; if v3.5.0 does not pass with the new images, stop before changing the upstream pin (former A-38) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-47 | Adopt upstream v3.6.0 (`0f8e3d0`) as the v0.5.0 baseline, after D-46 (former A-40) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-48 | Equivalence and regression kept separate (13-upstream-v3.6.0-impact.md §6). In the benchmark, the fingerprint of the CDC change batch actually applied is checked as well as the initial dataset. The unseeded `make changes` stays a CI test, not evidence of exact equivalence. A divergence from upstream's published identity figures calls for an investigation; thresholds are never relaxed (former A-41) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-49 | Sizing: 4 vCPU / 16 GB kept with the R-22 triggers for evaluating 20 GB. The process peak, the container's effective limit and DuckDB's `memory_limit` are recorded separately; if only DuckDB's limit is below 11 GB, its configuration is checked before concluding that a larger task helps (the limit does not cover the whole process). USD 29.32 is a revised estimate, not a measured cost (former A-42) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-50 | AWS evidence as an outer package in upstream's format with upstream's packages nested unchanged and their hashes validated; `aws-facts.json` is retired only after checking that its current consumers read the new format (former A-43) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-51 | The public-names scenario stays out of this cycle (former A-44) | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-52 | Regression criterion refined, stricter (13-upstream-v3.6.0-impact.md §11): a difference must be shown to come from identity, not only to sit downstream of it in dbt. The identity lineage is `dbt ls` output, committed (`tools/regression/lineage.json`) and checked in CI. `terminology_code_check`: upstream's terminology-equivalence on each version over the same input tables; a direct comparison of different pipelines is not evidence for class T. `vd_legacy__eob_*`: rows of unchanged EOBs exactly equal; every other EOB recorded by key with the identity change that explains it, otherwise a regression. `first_name_nicknames_public`, the Splink candidate pairs and the quality-metadata items listed explicitly; what stays unexplained stays pending, the PasSubscription failure included. Adapted-versus-upstream equivalence stays exact within each architecture. Approval of the criterion, not of the release | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-53 | A control run on the adapted side in the regression workflow, local or free CI, AWS spend USD 0.00: a fresh runner, the same architecture, version, images, dataset and CDC change batch as the adapted run it repeats, the same sampling (one slot observation per sync, upstream's loader). Raw readings and the peak published side by side, no outlier dropped. One repetition showing variation proves the metric is not deterministic here but does not define a tolerance: `slot_max_pending_mb` stays open until there is evidence for an objective criterion. This does not reopen the two storage items nor close the PasSubscription item | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-54 | Instrument the legacy server's WAL in the regression workflow and run five adapted v3.6.0 controls, local or free CI, no deploy, AWS spend USD 0.00: same architecture, images, dataset and CDC change batch; `pg_stat_wal`, `pg_stat_bgwriter`, the current LSN and `confirmed_flush_lsn` at the same points of every run, with timestamps, raw counters and byte deltas; no forced checkpoint. The aim is to tell how far the WAL advanced from how far the slot confirmed; an association of the peak with full-page images or checkpoints is recorded, not taken as a proven cause. All five runs published, extremes included; they serve to investigate, not to define a tolerance nor to close the gate automatically. PasSubscription stays separate | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-55 | Add to the WAL probe, read only, each table's autovacuum and autoanalyze counters (`pg_stat_user_tables`), nothing else, and run the regression again; local or free CI, AWS spend USD 0.00. Coincidence with the WAL bursts is recorded as association, not cause | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-56 | Measurement rule of the regression classifier, clock columns only (`gold.quality_runs.run_at` and `duration_seconds`): the difference is accepted as run-to-run variation when the control run differs from base or from head, not only from head (two runners can stamp the same second). Every other measurement keeps the head-only rule. Run the regression again; local or free CI, AWS spend USD 0.00 | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-57 | A-46 approved: drop a staged FHIR package's shipped `package/.index.json` in the installed copy only, after the tarball's SHA-256 is checked, so the HL7 validator rebuilds it; remove the `fhir-validate-all` exclusion in the same change, merged only if the validation passes on the reference and adapted sides, x86_64 and arm64, with clean caches; local and CI, no deploy, AWS spend USD 0.00 | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-58 | A-45 approved: `slot_max_pending_mb` kept in the report as a diagnostic, no numeric tolerance. The gate requires the CDC data exact, the probe's and the loader's backlog compared at the same logical point, and the slot's confirmation right after sync 2 judged against the position sync 2 actually consumed (the loader's watermark), not the server's current LSN; the slot's start and its `confirmed_flush_lsn` before and after recorded separately; missing evidence for any condition fails the gate. The earlier peaks stay documented as unexplained. CI of the proposal commit does not replace the tests after implementation | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-59 | Declare upstream's notification retry gaps (`fhir_prior_auth.json notifications.x_retry_gaps` and `y_retry_gaps`) as wall-clock timing values in `tools/equivalence/volatile.json`, with the reason; the backoff stays compared through upstream's own check, which must pass on both sides; rerun the equivalence. Local and free CI, AWS spend USD 0.00 | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-60 | Release v0.5.0 (Upstream v3.6.0 integration) as drafted in [releases/v0.5.0.md](releases/v0.5.0.md), AWS spend USD 0.00 | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-61 | A-39 done: the v0.3.0 GitHub release text now carries the correction section of releases/v0.3.0.md and the summary's link to it, links made absolute (to tag v0.5.0); no new tag, the v0.3.0 tag unchanged | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-62 | A-37 in a narrower form, validated offline only (no plan, no apply): the watchdog reads its registry (`s3:GetObject` on the registry key of the guardrails state bucket), reads load balancers and deletes them under the tag and region conditions, inventories only the services of its actions (EC2, ELB, RDS, ECS), and loses the unused destructive `DestroyByName` statement (S3, ECR, Logs, Step Functions, Scheduler), which also allowed deleting the state bucket | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-63 | Start the impact assessment of upstream v3.7.0 (`d276999`): read the tag without moving the pin; alternatives and a recommendation for the owner's decision; no deploy, AWS spend USD 0.00 | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-64 | A-47 to A-51 approved, for v0.6.0 on a branch, local and free CI only, no deploy, AWS spend USD 0.00 ([14](14-upstream-v3.7.0-impact.md) §8, §9). Prerequisite checked first: v0.5.0 published (tag at `91633b5`) and recorded `released` in the public gate; D-57 and D-58 (A-46, A-45) traceable at that tag; the gate file and `gate.py` unchanged. **A-47, A-51:** pin v3.7.0 at the full SHA `d2769990b8111a81a1b0d5be6f34f877a3569c25`; CLAUDE.md updated without widening the scope to deploy; regression v3.6.0 to v3.7.0 and equivalence adapted against upstream at v3.7.0; lineage and explanations regenerated for the pair, `mbr_p2p_rvk` in the CDC check. **A-48:** the shim extended only for the failure check's operations in the isolated environment; the check must show the failure during the outage and the recovery after it; the AWS adapter's logic validated against the fake cloud, real behaviour left to the authorized smoke test; test whether provisioning the new schemas beforehand spares the application role `CREATE` on the database. **A-49:** H2 at 1x only; a scenario that restarts HAPI validates the republish before declaring recovery; no extrapolation to 10x or 30x. **A-50:** the k6 image pinned and scanned, its report kept apart from the equivalence, the C3 run left for a later authorization | Approved by Matheus Julio de Oliveira, 2026-12-08 |
| D-65 | **A-52:** HAPI stays in the API task; no ECS Service Connect for this test (it would change the architecture, and a security group change may not drop tracked connections). A design note is approved for a local proxy between Provider Access and HAPI, active only in the test profile, validating success, failure and recovery without restarting or republishing HAPI; it tests the application's reaction and does not prove a network failure on AWS ([14](14-upstream-v3.7.0-impact.md) §11). **A-53:** no waiver. Upstream's k6 digest stays recorded for reproduction and its Critical finding (zlib CVE-2026-4738) visible; the k6 scan is separate from the gate of the images v0.6.0 uses; C3 stays blocked until a k6 digest with the fixed zlib is validated; an official fixed image of the same k6 version preferred, else a derived image that keeps the binary and the scripts, its difference recorded and scanned again. Local and free CI only: no network change, no deploy, no C3 run on AWS | Approved by Matheus Julio de Oliveira, 2026-12-08 |

## Open: architecture review (needed to close v0.1.0)

None. Items A-02 to A-12 were approved as recommended on 2026-12-07 and are now D-09 to D-19.

## Open: AWS v0.2.0 design

None. Items A-13 to A-18 ([10-iac-design.md](10-iac-design.md)) were approved as recommended on 2026-12-07 and are now D-20 to D-25.

## Open: AWS v0.3.0 design

None. Items A-19 to A-25 ([11-runtime-adapters-design.md](11-runtime-adapters-design.md)) were approved as recommended on 2026-12-07 and are now D-26 to D-32; A-26 is D-33; A-27 and the equivalence criterion were approved on 2026-12-08 and are D-34 and D-35.

## Open: AWS v0.4.0 design

Items A-28 to A-36 ([12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) were approved as recommended on 2026-12-08 and are now D-36 to D-44. The repository settings of its §5 are the owner's to set. Found while building it (§7), for the owner:

None open: A-37 is D-62 and A-39 is D-61 (2026-12-08).

## Open: AWS v0.5.0 impact assessment (upstream v3.6.0)

None. A-40 to A-44 and A-38 were approved on 2026-12-08 with conditions, now D-46 to D-51. The approval covers integration and local tests only: no deployment and no AWS spend. A-45 and A-46 were approved on 2026-12-08 with conditions, now D-58 and D-57.

## Open: AWS v0.6.0 impact assessment (upstream v3.7.0)

A-47 to A-51 approved (D-64); v0.6.0 in progress on a branch, pin v3.7.0. A-52 and A-53 decided (D-65); the proxy design note ([14](14-upstream-v3.7.0-impact.md) §11) awaits approval before code.

## Open: later decisions (not needed for v0.1.0)

| ID | Decision | Needed by |
|---|---|---|
| L-01 | Re-pricing of the benchmark from the released upstream evidence, and approval of any difference above USD 12 | v0.7.0 |
| L-02 | Explicit authorization of each cloud campaign (amount, window, account) | v0.8.0 |
| L-03 | DuckDB memory/thread variants and optional 100x scale (both outside the USD 50 plan) | v0.9.0 |
| L-04 | Athena publication of gold tables (ADR 0005, optional) | v0.9.0 |
| L-05 | High-availability experiment (alternative D) | v0.9.0 |
