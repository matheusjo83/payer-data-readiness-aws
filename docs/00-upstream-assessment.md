# Phase 0 — Upstream assessment and dependency mapping

Status: **draft for review** · Assessed on 2026-12-07 · No AWS resource was provisioned for this
assessment, and the upstream repository was only read (cloned into a temporary directory).

## 1. What was assessed

| Item | Value |
|---|---|
| Repository | https://github.com/matheusjo83/payer-data-readiness (public, MIT) |
| Latest stable release | **v3.5.0**, commit `fb4d00535af4422fb8297bc9f24aa3a24bcc0dd8`, published 2026-11-16 |
| Head of `main` at assessment | `ada45e014694b725cc4ce59df18a9d497a9af881` (2026-12-07), **43 commits after v3.5.0** |
| Work after v3.5.0 | Upstream Phase 8 (v3.6.0, unreleased): items 8.0–8.7 and 8.11 merged or in progress; 8.8–8.10 not started |
| Files read | README, `docs/architecture.md`, `docs/backlog.md`, `docs/results.md`, ADRs 0001–0003, `docker-compose.yml`, `Makefile`, the three workflows, `requirements.txt`, the Dockerfiles, the ingestion, CDC, gateway, authorization and benchmark sources, the evidence README |

The pin is recorded in [`upstream.lock`](../upstream.lock): **v3.5.0**, as the version-gated plan
requires. The 43 commits on `main` after it were read for this assessment but are not consumed;
they matter because they change the benchmark materially (the repeatable change batch, the
evidence packages, the terminology join fix that makes the full build 73–88% faster). Each
statement below says whether it was confirmed in **v3.5.0**, seen **on main** (unreleased) or is
**planned** upstream. The per-area view is in the [compatibility matrix](compatibility-matrix.md).

Upstream versions verified against the official releases on 2026-12-07: v3.5.0 is the latest
release; v3.6.0, v3.7.0 and v3.8.0 exist only as plans in `docs/backlog.md` (Phases 8, 9 and 10).

## 2. Component inventory

Sizes count tracked `.py`, `.sql`, `.sh` and `.yml` files.

| # | Component | Where | Size | Runtime | State it keeps |
|---|---|---|---|---|---|
| 1 | Legacy payer source | `legacy_db/` (schema, generator, change simulator) | 5 files, 926 lines | Postgres 16 + wal2json; Python generators | 9 tables (`pln`, `mbr_mstr`, `elig_span`, `prv`, `clm_hdr`, `clm_ln`, `pa_req`, `pa_doc`, `mbr_cnsnt`), logical replication slot, `pas_notify` outbox schema |
| 2 | Synthetic FHIR source | `scripts/generate_synthea.sh` | — | Java 17, Synthea v4.0.0 (SHA-256 pinned) | NDJSON files |
| 3 | PBM feed | `scripts/generate_pbm_feed.py` | — | Python | Pipe-delimited files and ground truth |
| 4 | CDC loader | `ingestion/cdc_legacy.py` | part of 873 lines | Python, psycopg 3 | `bronze._cdc_state` (LSN watermark), `bronze._cdc_slot_status` |
| 5 | Bronze loaders | `ingestion/load_{fhir,pbm,terminology}.py` | (above) | Python, DuckDB | Load log; code system downloads (CMS, FDA) |
| 6 | Lakehouse | `ingestion/lakehouse.py`, `dbt/profiles.yml` | — | DuckDB 1.5.6 + DuckLake; catalog in Postgres 16; Parquet on a local path | Catalog DB + Parquet files |
| 7 | Transformations | `dbt/` (87 model files, 17 macros, 13 singular tests, seeds) | ~6,000 lines | dbt-core 1.12.5, dbt-duckdb 1.11.0 | Silver/gold tables |
| 8 | Identity resolution | `dbt/models/marts/identity/*.py` | — | Splink 5.0.0 on in-memory DuckDB (1 thread, sorted input) | Model outputs, review seed |
| 9 | SQL on FHIR compiler | `fhir/sof_duckdb/`, `fhir/build_views.py` | 581 lines | Python → DuckDB SQL | Generated dbt macros (committed) |
| 10 | FHIR servers | `docker-compose.yml` (`fhir-server`, `fhir-server-provider`) | — | `hapiproject/hapi:v8.12.0-2` (amd64 and arm64 published), embedded H2 | In-container H2 (empty on each start) |
| 11 | SMART authorization server | `fhir/auth/` | 549 lines | Python stdlib + pyjwt/cryptography | **In memory** (signing key, codes, refresh tokens); clients file |
| 12 | Gateways (Patient Access, Provider Access/P2P, expiry instance) | `fhir/gateway/` | 2,442 lines | Python stdlib, psycopg | Export jobs **in memory** and on local disk; PAS outbox in Postgres |
| 13 | API, security, prior-auth checks; provider EHR simulator | `fhir/*_check.py`, `fhir/provider_ehr.py` | (in 7,261 lines of `fhir/`) | Python; uses `docker exec/stop/start/restart` | Reports under `data/` |
| 14 | HL7 validation | `fhir/validate.py` | — | Java, HL7 validator 6.10.4; **tx.fhir.org** at run time | Reports |
| 15 | Orchestration | `airflow/dags/payer_lakehouse.py` | 92 lines | Airflow 3.3.2 (LocalExecutor) | Airflow metadata DB |
| 16 | Quality history and archive | `scripts/quality_*.py` | (in 5,201 lines of `scripts/`) | Python; GitHub API; orphan branch `quality-history` | Archive branch |
| 17 | Dashboard | `dashboard/` | 358 lines | Streamlit, read-only DuckLake attach | None |
| 18 | Scale benchmark and evidence | `scripts/scale_benchmark.py`, `scale_check.py`, `evidence.py` | — | Python; **`docker compose`, `docker volume rm`, `docker stats`, `docker exec psql`** | `data/scale/`, evidence packages |
| 19 | CI | `.github/workflows/{ci,scale,quality-history}.yml` | — | GitHub-hosted `ubuntu-24.04` (4 CPU, ~16 GB) | Artifacts, archive branch |

## 3. External dependencies at run time

These matter on AWS because each one needs outbound internet access (or pre-staging) and each one
is a reproducibility risk.

| Dependency | Used by | Pinned? | AWS consequence |
|---|---|---|---|
| Synthea jar (GitHub release) | `generate_synthea.sh` | version + SHA-256 | Pre-stage in the input bucket, verified by SHA-256 |
| HL7 validator jar (GitHub release) | `fhir/validate.py` | version | Pre-stage; add SHA-256 |
| FHIR IG packages (packages.fhir.org) | validator | by IG version | Pre-stage the package cache (`~/.fhir/packages`) |
| **tx.fhir.org** terminology server | validator | no (a live service; its answers changed on 2026-12-07) | Needs egress during validation; results can change without a code change (upstream already handles one such change) |
| CMS ICD-10-CM zips | `load_terminology.py` | SHA-256 | Pre-stage, verified |
| FDA NDC directory | `load_terminology.py` | **no** (weekly file; date + SHA-256 recorded) | Pre-stage one snapshot per campaign, so every run of a campaign reads the same file (the upstream `terminology_week` cache does the same) |
| sql-on-fhir.js test suite (GitHub) | `fhir/conformance.py` | commit `0821b67` | Pre-stage |
| DuckDB extensions (`ducklake`, `postgres`, and `httpfs`/`aws` for S3) | every DuckDB process | follow DuckDB 1.5.6 | Install at image build, not at run time |
| Docker Hub images (`postgres:16`, `hapiproject/hapi`, `python:3.12-slim`, `apache/airflow`) | Compose | HAPI by tag; `postgres:16` **moving tag** | Mirror into ECR by digest; record digests |
| `apt-get install postgresql-16-wal2json` | legacy image | **unpinned** (upstream "found along the way") | Not needed with RDS (wal2json is an RDS-supported plugin, to verify); pin it for the sidecar control |
| GitHub API (artifacts, archive branch) | quality history | — | Stays in GitHub Actions; not moved to AWS |

## 4. Benchmarks reviewed

### 4.1 Method (to be reused unchanged)

`make scale` runs, per factor and from an empty legacy database and lakehouse: generation, CDC
initial load, PBM/FHIR/terminology loads, full dbt build, Splink blocking analysis, a repeatable
change batch (~1% of rows, seeded, fixed clock), incremental CDC sync, incremental current state,
full rebuild, and reconciliation with Postgres. Each step's time and peak RSS (`wait4`) are
recorded; a watchdog stops the run below 8% available memory; DuckDB gets 70% of memory, 4
threads and a spill directory. Each factor writes an evidence package (45 facts with provenance,
SHA-256 sums, sanitized logs). Seed 42 is the calibration dataset; other seeds are evaluation
datasets. The quality gates are not relaxed at scale: their failures are results.

### 4.2 Published figures (GitHub `ubuntu-24.04`, 4 CPU, 15.3–15.6 GB)

Historical v3.5.0 run (43761757360, n = 1) and the item 8.2 campaign (medians of 3 runs). Rows
marked *main* describe unreleased code: the v3.5.0 rows are the baseline this port pins.

| Measure | 1x | 10x | 30x |
|---|---:|---:|---:|
| Members / claims | 5,000 / 25,000 | 50,000 / 250,000 | 150,000 / 750,000 |
| Full dbt build, v3.5.0 rerun baseline (s) | 144.1 | 949.2 | 2,814.1 |
| Full dbt build after the join fix (s), *main* | 38.4 | 120.1 | 328.6 |
| Whole benchmark after the join fix (s), *main* | 96.4 | 283.6 | 736.6 |
| Incremental current state (s), v3.5.0 | 7.5 | 8.0 | 13.1 |
| Peak memory, full dbt build (MB), v3.5.0 | 2,822 | 5,388 | 8,786 |
| Lakehouse Parquet (MB) | 270 | 822 | 2,038 |
| Legacy DB / WAL (MB) | 22.5 / 32 | 151 / 192 | 437 / 512 |
| Splink candidate pairs, v3.5.0 → after item 8.6 (*main*) | 75,031 | 7.5 M → 204,000 | 67.4 M → 1.66 M |
| Linkage recall (seed 42), *main* (v3.5.0: 96.3% / 91.9% / 80.0%) | 97.33% | 91.76% | 79.99% |
| Identity gates | pass | linkage fails | linkage and dedupe fail |

Run-to-run spread on GitHub runners is large: five CPU models were observed in 18 jobs, and the
slowest rerun took 1.6× the median at 30x. That spread is the reason the upstream reports medians
and why this port must record the CPU model of every Fargate task.

### 4.3 Bottlenecks and memory requirements

- **Terminology check** was 95% of the 30x build until item 8.2 (blockwise nested loop join);
  after it, still 59% of the 30x build, now mostly JSON extraction (item 8.3 reduced it further at
  1x; 10x/30x figures pending upstream item 8.8).
- **Memory** is the binding constraint at 30x: 8.8 GB peak with a 10.7 GB DuckDB limit on a 16 GB
  machine; DuckDB's default 80% limit took the machine down; ExplanationOfBenefit had to be built
  in hash batches. **Sizing consequence: 16 GB is the minimum for 30x; 4 vCPU / 16 GB matches the
  upstream runner and keeps the results comparable.**
- **Threads vs memory:** each DuckDB thread writing Parquet holds a row group; 20 threads ran out
  of memory where 4 peaked at 5 GB. More vCPUs are therefore not automatically faster.
- **Splink** grows with the square of the volume before item 8.6's blocking change; 98.6 s at 30x
  in v3.5.0.
- **DuckLake commit conflicts**: one of four local 1x runs failed with a catalog primary-key
  conflict after 10 retries (cause not established upstream). Network latency to an RDS catalog
  could make this more frequent: a specific risk (R-07).

## 5. Pending upstream items and their bearing on the port

| Upstream item | Status (2026-12-07) | Bearing on this project |
|---|---|---|
| 8.8 Consolidated benchmark | not started | The AWS Phase 7 benchmark should compare against it; until then the comparison is against the 8.2 campaign figures |
| 8.9 Write-up, 8.10 ADRs, CHANGELOG, CITATION | not started | Documentation only |
| 8.11 Birth date guard | in progress, measurement pending | Changes identity results: pin a ref after it, or before it, not mixed |
| 9.0 HAPI at 10x/30x (H2 vs PostgreSQL) | not started | The API stack is run at 1x only until it lands |
| 9.1 Persistent Bulk Export jobs | not started | Export jobs live in memory: a Fargate task restart loses them (a known upstream gap, not an AWS defect) |
| 9.3 k6 API benchmark | not started | p50/p95/p99 latency on AWS has no upstream baseline yet |
| 9.4 Failure matrix, 9.5 PA state machine | not started | AWS failure drills (Spot interruption) extend these |
| 10.1 Authorization server ADR | not started | Signing key in memory; on AWS a persistent key would use Secrets Manager or KMS |
| Found along the way: `postgres:16` moving tag, unpinned wal2json | open | Avoided with RDS; mirrored by digest for the sidecar control |

## 6. Reuse classification

**R** — reused without modification. **C** — reused, configuration only (environment variables,
profile values). **A** — needs an AWS adapter (a small, isolated module or wrapper; the business
logic is untouched). **X** — replaced by an AWS-native equivalent with the same semantics.

| Component | Class | What changes on AWS |
|---|---|---|
| dbt models, macros, tests, seeds | **R** | Nothing. Equivalence is proven by the same tests and EXCEPT ALL comparisons |
| Splink models | **R** | Nothing (in-memory DuckDB inside the dbt process) |
| SQL on FHIR compiler and ViewDefinitions | **R** | Nothing |
| Legacy generator, PBM generator, change simulator | **C** | `LEGACY_PG_DSN` from Secrets Manager |
| Legacy schema | **C** | Applied by a migration task instead of `docker-entrypoint-initdb.d` |
| CDC loader | **C** | DSN; RDS parameter group: `rds.logical_replication=1`, `max_slot_wal_keep_size=1GB`; replication role grant. wal2json support on RDS PostgreSQL 16 **to be verified in the Phase 4 smoke test** |
| Bronze loaders | **C/A** | Code system files read from the pre-staged input bucket instead of downloaded at run time (adapter: a fetch-from-S3-with-SHA-256 step before the loader) |
| `ingestion/lakehouse.py`, `dbt/profiles.yml` | **C/A** | `LAKEHOUSE_DATA_PATH=s3://…/` plus a DuckDB `CREATE SECRET (TYPE s3, PROVIDER credential_chain)`; extensions pre-installed in the image. Whether the credential chain reads the Fargate task role is **to be verified** |
| Slot drill | **A** | `pg_switch_wal()` and `CHECKPOINT` need superuser locally; RDS has no true superuser. Verify the `rds_superuser` privileges for PostgreSQL 16; fall back to generating WAL with bulk writes (same alert, loss and recovery semantics) |
| Scale benchmark harness | **A** | `docker volume rm` → drop/recreate databases (and drop the slot); `docker stats` → cgroup v2 sampling inside the task plus RDS CloudWatch metrics; `docker exec psql` → psql over TLS; Parquet size from S3 listing |
| Evidence packages | **A** | Add AWS facts (task ARN digest, CPU model, Fargate platform version, RDS engine version, image digests); remove `docker inspect`; secrets redaction extended to AWS key shapes and ARNs with account IDs |
| Airflow DAGs | **X** | Step Functions state machines + EventBridge Scheduler with the same tasks, order, retries (2) and single-writer rule for `dbt_build` (ADR 0003) |
| HAPI FHIR servers | **R/C** | Same image (mirrored by digest), containers in one ECS task; H2 kept for parity with upstream (PostgreSQL is upstream item 9.0's decision) |
| SMART authorization server, gateways | **R/C** | Same code; URLs and the internal names (`fhir-server:8080` becomes `localhost:<port>` inside one task) via the existing environment variables |
| API / security / prior-auth checks | **A** | They call `docker exec/stop/start/restart` to restart the gateway and read container files: adapter that maps these to ECS (`StopTask`/`RunTask`, ECS Exec) or runs the checks inside the API task's network namespace |
| HL7 validation | **C** | Java in the pipeline image; package cache pre-staged; tx.fhir.org reached over egress |
| Quality history, archive, dashboard | **R** (in GitHub) | Stay in GitHub Actions; AWS runs produce snapshots and evidence packages in the same format, which the existing collector can read |
| CI | **R** + new workflows | Upstream CI untouched; this repository adds its own lifecycle workflows |

## 7. Architecture decision matrix (summary)

Weighted scoring of the four alternatives in
[01-architecture-alternatives.md](01-architecture-alternatives.md). Scores 1 (worst) to 5 (best).
The cost and semantic-preservation columns carry the most weight because the budget is a hard
constraint and the scientific value depends on equivalence with upstream.

| Criterion | Weight | A. EC2 baseline | B. Serverless hybrid | C. Extended managed | D. HA profile |
|---|---:|---:|---:|---:|---:|
| Preserves upstream semantics and evidence | 25% | 5 | 4 | 2 | 4 |
| Campaign cost within budget | 20% | 5 | 4 | 2 | 1 |
| Ephemerality and clean teardown | 15% | 3 | 5 | 3 | 3 |
| Security posture (least privilege, private data plane) | 10% | 3 | 4 | 4 | 5 |
| Cloud-native demonstration value | 10% | 1 | 4 | 5 | 5 |
| Portability to Azure and GCP | 10% | 5 | 4 | 1 | 3 |
| Operational complexity (lower is better) | 10% | 3 | 4 | 2 | 1 |
| **Weighted score** | | **3.90** | **4.15** | **2.55** | **3.05** |

The scores are judgments from the assessment, not measurements; the reasoning for each is in the
alternatives document. The cost row is the exception: it follows the priced benchmark campaign
(USD 3.65 on A, 10.48 on B, 16.40 on C, 22.68 on D, contingency included; see
[02-cost-estimate.md](02-cost-estimate.md)). A is the cheapest and the most faithful to upstream;
B wins on ephemerality, the managed private database and the cloud-native demonstration the
project exists for. **Recommendation: B**, with A's single-host topology kept as a 1x control
(the sidecar control runs in campaign C2) so the effect of moving Postgres to RDS can be measured instead of
assumed.
