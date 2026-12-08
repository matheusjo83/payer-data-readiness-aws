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

## Open: architecture review (needed to close v0.1.0)

None. Items A-02 to A-12 were approved as recommended on 2026-12-07 and are now D-09 to D-19.

## Open: AWS v0.2.0 design

None. Items A-13 to A-18 ([10-iac-design.md](10-iac-design.md)) were approved as recommended on 2026-12-07 and are now D-20 to D-25.

## Open: AWS v0.3.0 design

None. Items A-19 to A-25 ([11-runtime-adapters-design.md](11-runtime-adapters-design.md)) were approved as recommended on 2026-12-07 and are now D-26 to D-32; A-26 is D-33; A-27 and the equivalence criterion were approved on 2026-12-08 and are D-34 and D-35.

## Open: AWS v0.4.0 design

Items A-28 to A-36 ([12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md)) were approved as recommended on 2026-12-08 and are now D-36 to D-44. The repository settings of its §5 are the owner's to set. Found while building it (§7), for the owner:

| ID | Question | Recommendation | Needed by |
|---|---|---|---|
| A-37 | The watchdog's registry has no storage and the v0.2.0 watchdog role can neither read a registry nor delete load balancers (ADR 0008 lists them) | Registry as one JSON object in the guardrails state bucket under its own prefix; add `s3:GetObject` on that key and `elasticloadbalancing:DeleteLoadBalancer` (tag-conditioned like the role's other deletions) to the watchdog role; then enable the schedule in dry-run | before v0.8.0 |
| A-38 | Renew the base image digests (`python:3.12-slim`, `postgres:16` in upstream.lock): clears 27 fixable High findings per image and the waived Go findings, but changes the basis of the v0.3.0 equivalence | A separate change: new digests, image scan, equivalence rerun on both architectures, evidence | v0.5.0 at the latest |
| A-39 | Publish the v0.3.0 equivalence correction ([releases/v0.3.0.md](releases/v0.3.0.md#correction-2026-12-08)) on the GitHub release page too | Edit the v0.3.0 release text to add the correction section; no new tag | owner's choice |

## Open: AWS v0.5.0 impact assessment (upstream v3.6.0)

Proposed 2026-12-08 in [13-upstream-v3.6.0-impact.md](13-upstream-v3.6.0-impact.md). Until they are approved, `upstream.lock`, `release-gates.json` and the release gate check stay as they are.

| ID | Proposal | Recommendation |
|---|---|---|
| A-40 | Adopt upstream v3.6.0 (`0f8e3d0`) as the v0.5.0 baseline; move the pin and the v0.5.0 gate's required commit only when its items start (§9) | Accept |
| A-41 | Local regression and 1x equivalence on one fingerprinted synthetic dataset; differences classified in advance (identity expected, unchanged output, quality metadata, everything else a regression); identity accepted only if the adapted side equals upstream and upstream's published 1x figures hold; variation catalogue per upstream version (§6) | Accept |
| A-42 | Sizing (applied at the owner's direction): 4 vCPU / 16 GB kept, variable processing from v3.6.0's times, RDS window unchanged; 20 GB on the stated trigger (§5, R-22) | Accept |
| A-43 | AWS evidence as an outer package in upstream's format with upstream's packages nested unchanged, replacing the v0.4.0 sidecar (§7) | Accept |
| A-44 | The public-names scenario stays out of the campaign plan (§2) | Accept |

## Open: later decisions (not needed for v0.1.0)

| ID | Decision | Needed by |
|---|---|---|
| L-01 | Re-pricing of the benchmark from the released upstream evidence, and approval of any difference above USD 12 | v0.7.0 |
| L-02 | Explicit authorization of each cloud campaign (amount, window, account) | v0.8.0 |
| L-03 | DuckDB memory/thread variants and optional 100x scale (both outside the USD 50 plan) | v0.9.0 |
| L-04 | Athena publication of gold tables (ADR 0005, optional) | v0.9.0 |
| L-05 | High-availability experiment (alternative D) | v0.9.0 |
