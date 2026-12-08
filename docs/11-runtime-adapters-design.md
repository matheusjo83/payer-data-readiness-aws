# AWS v0.3.0 — Runtime and data platform adapters: design for approval

Status: **approved** 2026-12-07 (D-26 to D-32 in [05-approvals.md](05-approvals.md)). Upstream baseline v3.5.0 (`fb4d005`). Scope:
backlog items 0.3-01 to 0.3-11 in [04-release-plan.md](04-release-plan.md), implementing the
[workload contract](06-workload-contract.md). **AWS spend USD 0.00:** everything runs locally or on
free GitHub-hosted runners; no AWS account, no AWS API call. The decisions in section 6 were
approved as recommended.

## 1. What v0.3.0 must prove

That the upstream v3.5.0 workload, **unchanged**, runs through the interfaces the AWS deployment
will use (a step entry point, a lakehouse on object storage, databases reached as a non-superuser
like RDS's master user, an orchestrator that is not Airflow, no Docker daemon next to the
workload) and produces the **same results** as the upstream local run at 1x: the same dbt test
results, the same gold tables (EXCEPT ALL both ways), the same dataset fingerprints. A difference
is a finding and is reported, not smoothed (methodology, [09](09-experimental-methodology.md)).

Constraints kept from the plan: no upstream performance or identity change re-implemented; no
Splink threshold or quality gate modified; FHIR authorization not redesigned; no new
interoperability semantics; the upstream repository is only read.

## 2. What the workload expects from its host (upstream v3.5.0, read 2026-12-07)

Upstream reaches its environment in two ways that do not exist on ECS Fargate:

| Dependency | Where (v3.5.0) | Used for |
|---|---|---|
| `docker compose` (`up`, `down`, `config --format json`, arbitrary args) | `Makefile`, `scripts/scale_benchmark.py` | Starting the stack; the benchmark's reset |
| `docker volume rm` | `scripts/scale_benchmark.py` | Benchmark reset from empty databases |
| `docker stats --no-stream --format json` | `scripts/scale_benchmark.py` | Memory and CPU samples of the databases |
| `docker exec <container> psql …` / `python -c …` | `scripts/scale_benchmark.py`, `scale_check.py`, `quality_check.py`, `fhir/provider_api_check.py` | SQL inside the database container; import checks inside the app container |
| `docker stop/start/restart <container>` | `fhir/prior_auth_check.py`, `fhir/provider_api_check.py` | Failure drills on the gateways |
| `pg_switch_wal()`, `CHECKPOINT` (superuser) | `scripts/slot_drill.py` | Forcing WAL past `max_slot_wal_keep_size` |

Every `docker` call goes through `subprocess` with `docker` as the program name, resolved on
`PATH`. The two SQL calls are not interceptable that way.

## 3. Alternatives and recommendations

### 3.1 How the upstream code enters the images (0.3-01)

| Option | For | Against |
|---|---|---|
| **A. Fetch script + Docker named build context** | `tools/upstream/fetch.sh` clones the tag into git-ignored `.upstream/`, verifies `git rev-parse HEAD` equals the SHA in `upstream.lock`, and `docker buildx build --build-context upstream=.upstream` copies it in; no network inside the Dockerfile; same source tree for the local reference run | One more script |
| B. `git clone` inside the Dockerfile | Self-contained Dockerfile | Network during build; SHA check harder to enforce and to cache |
| C. Git submodule | Familiar | Submodules drift easily and are easy to update by accident, against the "never upgrade without approval" rule |

**Recommendation: A.**

### 3.2 How the workload is adapted without modifying it (0.3-04, 0.3-06, 0.3-08, 0.3-09, 0.3-10)

| Option | For | Against |
|---|---|---|
| **A. `pdr-step` entry point + a `docker` shim on PATH** | Upstream code runs byte-identical; the shim implements exactly the subcommands of section 2, mapping each to an execution backend (`local`: passes through to the real Docker CLI, so the reference run is unaffected; `aws`: `psql` with the DSN for `exec … psql`, cgroup v2 sampling for `stats`, database drop/recreate for the benchmark reset, ECS `StopTask`/`RunTask` for stop/start/restart); unknown subcommands fail loudly with exit code 2 | The shim must reproduce the output formats upstream parses (for example `docker stats` JSON); covered by contract tests against the real CLI output |
| B. Patches applied to the upstream copy at build time | Direct | Upstream code no longer what was released; every patch must be re-reviewed at each upstream upgrade; blurs the "never modify upstream" line |
| C. Re-implement the steps | Full control | Forbidden by the plan's constraints; results would no longer be upstream's |

**Recommendation: A.** Any unavoidable patch is listed in the release notes with its reason; the
target is zero.

### 3.3 Slot drill without a superuser (0.3-05, risk R-02)

RDS gives no superuser; whether its master user can run `pg_switch_wal()` and `CHECKPOINT` is part
of R-02 and verifiable only on AWS (PostgreSQL 15+ has a `pg_checkpoint` predefined role for
`CHECKPOINT`; RDS membership is to be checked, not assumed).

| Option | For | Against |
|---|---|---|
| **A. An adapter drill step that generates WAL by writes, then checkpoints if permitted or waits for `checkpoint_timeout`** | Needs only ordinary privileges; same observable outcome as upstream (alert, slot lost, recovery path); both variants run locally against the upstream drill for comparison | Slower than `pg_switch_wal` (minutes); writes about 1 GB of throwaway WAL |
| B. Skip the drill on AWS | Simple | Loses the evidence the drill exists for |

**Recommendation: A.** Equivalence criterion: the same alert, the same slot loss, the same recovery
result as the upstream drill, locally, with the non-superuser role.

### 3.4 S3 emulator for the storage adapter (0.3-03)

| Option | For | Against |
|---|---|---|
| **A. moto server** (Python, Apache-2.0, pinned with pip like Checkov) | Light, no extra image, in-process for tests; supports path-style requests that DuckDB `httpfs` can use | Emulation fidelity for edge cases (multipart, consistency) not guaranteed |
| B. MinIO | High S3 fidelity | Separate server image; AGPL licence; distribution terms to verify |
| C. LocalStack | Broad AWS emulation | Heavy; several services behind paid tiers |

**Recommendation: A**, plus the same 1x pipeline on local disk; S3 behaviour itself stays on the
"verifiable only on AWS" list (R-03 covers DuckDB reading through the task role).

### 3.5 Local harness for the state machines (0.3-07)

| Option | For | Against |
|---|---|---|
| **A. A small interpreter for the ASL subset we use** (Task with `ecs:runTask.sync` and `lambda:invoke` mapped to the local backend, Retry, Catch, timeouts, Succeed/Fail, Choice) | Runs the exact committed definitions against Compose; no AWS; the subset is enforced by `check_repo.py`, so a definition cannot use what the harness does not implement | Not the service: semantics are ours (documented in ADR 0003 already) |
| B. AWS Step Functions Local | Closer to the service | Its support status and feature parity are to be verified; Java and Docker dependency |
| C. LocalStack | Broad | Heavy; fidelity unknown |

**Recommendation: A.** The harness also enforces the `dbt_build` advisory lock behaviour (ADR 0003).

### 3.6 Images and the API task (0.3-01, 0.3-10)

| Option | For | Against |
|---|---|---|
| **A. One pipeline image (Python 3.12, Java 17, pinned requirements, DuckDB extensions pre-installed, non-root) for every batch step; the API family as one multi-container task** (two HAPI containers from the upstream image mirrored by digest, the SMART server and the gateways from one Python image) | Matches the workload contract (image + step); matches upstream's Compose services; HAPI is not rebuilt | The `ecs` module of v0.2.0 is single-container: it gains multi-container families (a module change, tested like the rest) |
| B. One image per step | Smaller images | Many images to build, scan and pin for the same code |

**Recommendation: A.** Images for amd64 and arm64; digests and SBOMs recorded in `upstream.lock`.

### 3.7 Where the 1x equivalence runs (0.3-09, 0.3-11)

| Option | For | Against |
|---|---|---|
| **A. GitHub-hosted runners on manual dispatch and on release tags**: `ubuntu-24.04` (x86) and the arm64 hosted runner, both free for public repositories (availability to verify) | Same machine class as upstream's own CI (4 CPU, ~16 GB), reproducible, evidence attached to the run | A 1x run takes tens of minutes per architecture |
| B. The developer machine only | No CI time | Not reproducible by a reviewer; WSL2 resource limits |

**Recommendation: A**, with the same commands runnable locally. If no native arm64 runner is
available, arm64 runs under QEMU emulation and its timings are excluded from any comparison.

## 4. Equivalence report (the main evidence of v0.3.0)

Two runs at 1x from the same inputs (dataset fingerprints must match first):

1. **Reference:** upstream's own path (`make` targets, Docker Compose, superuser), unmodified.
2. **Adapted:** `pdr-step` through the shim, non-superuser roles, lakehouse on the S3 emulator,
   orchestrated by the ASL harness.

Compared: dbt test results; every gold table by EXCEPT ALL in both directions; quality snapshot
metrics other than time, memory and CPU; CDC reconciliation; slot drill outcome; API, security and
prior-authorization check results. Timings are recorded but not compared (different paths).
Repeated on arm64 (0.3-11).

## 5. Not verifiable locally (carried to the release notes and the smoke test)

wal2json on RDS PostgreSQL 16 (R-01); the RDS master user's privileges for the drill (R-02); DuckDB
reading S3 through the Fargate task role (R-03); the real Step Functions service semantics; ECS
stop/start timing in the checks; S3 behaviour beyond the emulator; any performance figure.

## 5a. Finding after approval: upstream v3.5.0 cannot use an S3 data path unmodified

Found on 2026-12-07 while implementing 0.3-03, reading the pinned tag (upstream `main` is the same):

- `ingestion/lakehouse.py` builds the data path with `Path(os.environ["LAKEHOUSE_DATA_PATH"]).resolve()`,
  so `s3://bucket/prefix` becomes a local directory named `s3:`; it also calls `mkdir` on it and
  never loads `httpfs`/`aws` or creates a DuckDB secret.
- `dbt/profiles.yml` passes the variable through, but loads only `ducklake` and `postgres`.
- The benchmark measures Parquet size by walking a local directory and resets by deleting it
  (`scripts/scale_benchmark.py`); on S3 these would report zero and leave old files behind.

ADR 0005 (D-12) and D-29 assumed the environment variable was enough. It is not, so one of the
approved assumptions changes. Options:

| Option | Upstream code | Infrastructure | For | Against |
|---|---|---|---|---|
| **1. A small, listed build-time patch** of `ingestion/lakehouse.py` (keep `s3://` URIs as strings, skip `mkdir`, load `httpfs`/`aws`, create a secret from the credential chain) and of `dbt/profiles.yml` (same extensions and secret); the adapter measures S3 size and clears the prefix on reset, recorded under `platform.aws.*` | Patched copy, path handling only; no semantics | As approved (S3, ADR 0005) | Keeps the approved architecture and cost model; DuckLake is designed for object storage; the patch is tested locally (moto against local disk) | Breaks the zero-patch target of D-27; must be re-applied and re-reviewed at every upstream upgrade; upstream's own size metric reads zero on S3 |
| 2. EFS as the shared data path | Unmodified | New EFS module, NFS rule, new cost lines (not yet priced) | Upstream runs exactly as on a Compose volume; zero patches | NFS performance unknown; new cost to price; ADR 0005's S3 data path dropped (S3 only for inputs and evidence) |
| 3. Either of the above now, and the change proposed upstream (object-storage data path) for a future release | — | — | The patch disappears once upstream releases it | A decision for the upstream repository, outside this project |

**Decided: option 1 together with option 3 (D-33, 2026-12-07).** Recommendation was: **option 1, together with option 3** (the patch is about where files live, not what
the pipeline does; it keeps the approved architecture and its estimates). Option 2 remains the
zero-patch fallback.

## 5b. Findings while implementing 0.3-04 (2026-12-07)

Measured locally against upstream v3.5.0's own functions (`tests/integration/test_shim_databases.py`):

- **Works unchanged through the shim with non-superuser roles:** the benchmark reset
  (`fresh_environment`: replication slots dropped, schemas recreated, upstream's init SQL applied,
  only the data path's S3 prefix cleared), `legacy_rows`, `sizes`, and the `docker stats` sampler
  (no samples, no error).
- **`pg_ls_waldir()` needs `pg_monitor`:** upstream's `legacy_wal_mb` fails without it. Whether
  the RDS master user holds it is verified on AWS (added to R-02).
- **WAL is not reset** on a database that is emptied instead of recreated: `legacy_wal_mb` is not
  comparable with a fresh Docker volume. Recorded with each result as a known difference.
- **No container metrics on AWS:** database memory and CPU come from platform metrics, recorded
  later under `platform.aws.*`.
- **Database names are part of the contract:** upstream SQL names `payer_legacy` and `lakehouse`;
  the v0.2.0 RDS module named them `legacy` and `catalog`. Fixed in the module, with a test; the
  shim also refuses a mismatch instead of measuring another database.
- **Service control has no AWS backend yet:** `docker stop/start/restart` and `docker exec` into
  the gateway and dashboard containers (prior-authorization, provider API, quality and scale
  checks) are refused with exit code 2 on the aws platform (R-18). The local adapted run uses a
  local engine (`PDR_SERVICES_BACKEND=docker`). An ECS backend cannot be verified at USD 0.00, so
  it is built with the smoke test (v0.8.0) rather than shipped untested; this narrows §3.2.

## 5b'. Lakehouse size on S3 (rest of 0.3-03, 2026-12-07)

Upstream's `sizes()` walks the local `data/lakehouse/` and reports 0 MB and 0 files when the data
path is on S3 (verified; kept as a test). It asks the catalog's size through
`docker exec payer-lakehouse-catalog psql ... pg_database_size(...)` in the same function, so the
shim measures the S3 prefix at that call, the moment upstream measures the local directory, and
records it as a platform fact. `pdr-step scale` pairs the measurements with the scale factors in
order (`platform_facts.<platform>.lakehouse_object_storage.<factor>x`); upstream's
`benchmark.json` is not modified, so its `lakehouse_parquet_mb` stays 0 on S3 and the comparison
uses the platform fact. A failed measurement is recorded as an error, never as 0.

## 5c. Slot drill adapter, measured locally (0.3-05, 2026-12-07)

Privileges measured on PostgreSQL 16 for a role with LOGIN and REPLICATION, not superuser:
`pg_logical_emit_message` allowed; `pg_switch_wal()` denied; `CHECKPOINT` denied, allowed with
`pg_checkpoint`. Upstream's drill as that role fails with "permission denied for function
pg_switch_wal" (kept as a test).

Same server (upstream's legacy image, `max_slot_wal_keep_size=1GB`, `max_wal_size=1GB`), same
small dataset, same upstream checks (measured; one local run each, WSL2):

| Variant | Role | Alert (round, retained) | Slot lost after | Result |
|---|---|---|---|---|
| Upstream `scripts/slot_drill.py` | superuser | 33, 517.3 MB, reserved | 72 rounds | passed |
| Adapter, `CHECKPOINT` every 8 rounds | REPLICATION + `pg_checkpoint` | 33, 525.8 MB, reserved | 72 rounds | passed |
| Adapter, server checkpoints | REPLICATION only | 33, 525.6 MB, reserved | 67 rounds (WAL-volume checkpoint) | passed |

The adapter does not need `pg_checkpoint`: past the cap, the server's own checkpoint (triggered by
`max_wal_size`) invalidates the slot. Its WAL budget is the cap plus twice `max_wal_size` plus
512 MB, then it waits up to `checkpoint_timeout` + 60 s. On RDS, `max_wal_size` and
`checkpoint_timeout` defaults differ from the container's (to read from the parameter group at the
smoke test), so the drill time and WAL written there are not predicted here. Upstream's legacy
image is built `FROM postgres:16` (a moving tag): pinned by digest with the images (0.3-01).

## 5d. State machines and the local harness (0.3-07, 2026-12-07)

The four definitions are in [infra/state-machines/](../infra/state-machines/) and run unchanged in
the harness ([tools/asl/harness.py](../tools/asl/harness.py), option A of §3.5); `check_repo.py`
refuses any state type, field, resource or intrinsic the harness does not implement. Tested
(`tests/test_asl.py`, mutation-checked): DAG order; two retries one minute apart, as Airflow;
failure after the third attempt; a task timeout (exit 124) treated as `States.Timeout`; lock busy
(exit 3) retried; one run at a time; the slot monitor's alert without retry; the benchmark's
factors reaching `make scale`.

| Upstream (Airflow) | Here | Note |
|---|---|---|
| Task retries 2, 1 minute | `Retry` MaxAttempts 2, IntervalSeconds 60, BackoffRate 1 | same |
| `slot_check` without retries | no `Retry`; a failed execution is the alert | same |
| `dbt_build` in a 1-slot pool | advisory lock taken by `pdr-step` (D-30); exit 3 when busy, then retried | ADR 0003 |
| `max_active_runs=1`: a second run is **queued** | a second execution **ends at once** (`SkippedAnotherRunActive`, `Succeed`); the next tick runs | **deviation**: Step Functions has no queue; with schedules every 30 and 5 minutes a skipped tick is recovered by the next one. Needs `states:ListExecutions` on the campaign's own state machines (IAM test) |
| task timeouts (DAG defaults) | per task `TimeoutSeconds`, execution timeout 2 h (CDC refresh), 6 h (full refresh), 12 h (benchmark), 5 min (monitor) | estimates, to be checked against the 1x and 10x durations |

Environment values (cluster, task definition, subnet, security group, function name) are
`${...}` placeholders filled by the campaign root with `templatefile`; a plan test asserts every
definition renders with none left. `LaunchType` is omitted, so tasks follow the cluster's default
capacity provider strategy (FARGATE; Spot only where the profile enables it).

**Slot check Lambda** ([infra/lambda/slot_check](../infra/lambda/slot_check/handler.py)): calls
upstream's own `cdc_legacy.check_slot` with its default threshold (512 MB) and raises when it
returns 1. Integration tests (`tests/integration/test_slot_check_lambda.py`): missing slot is an
alert, healthy slot passes, and **a LOGIN role with no privilege is enough** (it reads
`pg_replication_slots`). Packaging finding: upstream's module imports duckdb and psycopg at module
level (and `common` imports duckdb), so the package carries both: 25.3 MB zipped, 78 MB unpacked
(measured), within Lambda's 50 MB direct-upload and 250 MB unpacked limits. The duckdb 1.5.6
aarch64 wheel is `manylinux_2_28` only; the python3.12 runtime (Amazon Linux 2023, glibc 2.34)
accepts it. `tools/lambda/build_slot_check.sh` gives the same archive SHA-256 on repeated builds
(measured).

**Decided (D-34, former A-27): how the function reaches the database.** The function is in private subnets with no
route to the internet (ADR 0004), so it cannot call the Secrets Manager API that holds the RDS
password. Options:

| Option | For | Against |
|---|---|---|
| **A. RDS IAM database authentication** for a dedicated LOGIN role (`rds_iam`, no other privilege); the token is signed locally from the function's role, no API call | No endpoint, no secret, no cost; least privilege (proven above) | One more grant in the database bootstrap; `iam_database_authentication_enabled` on the instance; token signing code in the handler (not upstream's) |
| B. Secrets Manager interface endpoint | Reuses the managed secret | USD 0.01 per endpoint-hour per AZ plus USD 0.01/GB (gross list, estimate), a new resource in every profile |
| C. Run the check as a utility ECS task instead of a Lambda | Same network as the pipeline | About a minute of start-up per 5-minute check; Fargate per-minute minimum; changes ADR 0003 |

**Decision: A** (D-34, 2026-12-08). Until it is implemented, the campaign root does not deploy
`cdc-slot-monitor` or the function (variable validation), and the handler accepts only `LEGACY_PG_DSN`.

## 5e. The 1x equivalence run as built (0.3-09, 0.3-10, 0.3-11, 2026-12-07)

[.github/workflows/equivalence.yml](../.github/workflows/equivalence.yml), manual dispatch and
release tags, on `ubuntu-24.04` (x86_64) and `ubuntu-24.04-arm` (arm64), two suites:

| Suite | Sequence (upstream v3.5.0) |
|---|---|
| `ci` | its CI workflow: up, fhir-up, seed, pbm, synthea, ingest, slot-drill, dbt, conformance, fhir-publish, the four API checks, fhir-validate-all, cdc-check, dq-snapshot, dq-history, dashboard-up, dq-check |
| `scale` | its scale workflow at one factor: synthea, `scale SCALE=1`, dq-history, dashboard-up, scale-check |

| Side | How |
|---|---|
| reference | `make` in an unmodified copy of upstream; Compose; superuser roles; local data path |
| adapted | `pdr-step` on the patched build copy; the docker shim; legacy and catalog servers bootstrapped as RDS will be (admin user creates non-superuser roles: `pdr_legacy` with REPLICATION and `pg_monitor`, `pdr_lakehouse`); lakehouse on the moto S3 emulator; `make up` through the shim |

Both sides read the same staged inputs (one cache entry per input lock and ISO week, so the
unlocked NDC Directory is the same snapshot). The pipeline steps run on the runner, not inside the
pipeline image: the image's contents are checked by `images/smoke.sh`, and running the batch steps
inside it needs the services' shared files (below) on a volume, which is the next step's design.

**Services (0.3-10).** Upstream's services run unchanged with
[compose.adapted.yml](../tools/equivalence/compose.adapted.yml), the local stand-in for the API
task definition. What it had to change is what the API family on ECS must provide:

- `fhir-gateway` writes prior authorization requests to the legacy database (its own
  `LEGACY_PG_DSN`, and a Compose dependency on `legacy-db`): the API task needs the legacy
  database's endpoint and a role that may write `pa_req`.
- `quality-dashboard` reads the lakehouse (catalog and data path; upstream mounts
  `data/lakehouse` read-only): on AWS it needs the catalog endpoint, the S3 data path and read
  access to the lakehouse bucket.
- `fhir-auth` reads the SMART clients that the `fhir-clients` step writes to `data/fhir_auth/`,
  and the gateway reads `data/fhir_auth/endpoints/`: a batch task and the API task share files.
  On ECS this needs a shared store (for example the evidence bucket, or EFS), not designed yet.
- The checks stop, start and restart the gateway containers and `docker exec` into the dashboard
  (R-18): locally through the shim's services backend; on ECS deferred to the smoke test.

**Comparison** ([compare.py](../tools/equivalence/compare.py)): dataset fingerprint first (Synthea
and PBM files by SHA-256, every legacy table by an order-independent digest); then step outcomes,
dbt results per node, every gold relation by EXCEPT ALL both ways (differing columns named), row
counts of every relation, and every value of upstream's reports except timings, resources and run
identity. Exclusions are explicit ([volatile.json](../tools/equivalence/volatile.json)), each with
its reason and evidence.

**Results (measured, 2026-12-08).** The first runs showed that upstream itself differs from run
to run after `make changes` (unseeded), in prior authorization (wall-clock run ids), in timings
and in Synthea's write order (NDJSON lines, its `parameters.json` manifest; once also content of
`AllergyIntolerance`). A single reference run cannot separate that from the adapters, so the
workflow runs upstream twice (reference and control) and a difference counts only if it never
occurred between two upstream runs, pooled over the run's four control pairs and the committed
catalogue of earlier runs ([upstream_variation/v3.5.0.json](../tools/equivalence/upstream_variation/v3.5.0.json), measured on upstream v3.5.0).
Run 47989698432: equivalent for both suites on both architectures; same step outcomes; dbt
results identical (360 nodes); 35 of 43 gold relations (`ci`) and 24 of 43 (`scale`) identical
row for row; the others differ also between upstream runs. Limit: the judgement is per relation,
so a change inside a relation that upstream varies anyway is not detected. Reports:
[evidence/v0.3.0](evidence/v0.3.0/equivalence-ci-x86_64.md).

## 6. Decisions requested

| ID | Proposal | Recommendation |
|---|---|---|
| A-19 | Upstream enters the images through a SHA-verified fetch script and a Docker named build context (3.1) | Accept |
| A-20 | `pdr-step` entry point and a `docker` shim on PATH; upstream code unmodified, patches only if unavoidable and listed (3.2) | Accept |
| A-21 | Slot drill adapter: WAL by writes, checkpoint if permitted or wait for `checkpoint_timeout`; compared with the upstream drill locally (3.3) | Accept |
| A-22 | moto server as the S3 emulator, plus local disk (3.4) | Accept |
| A-23 | Own interpreter for the ASL subset used, enforced by `check_repo.py` (3.5) | Accept |
| A-24 | One pipeline image for batch steps; API family as a multi-container task; `ecs` module extended for it (3.6) | Accept |
| A-25 | 1x equivalence on GitHub-hosted x86 and arm64 runners, manual and on release tags (3.7) | Accept |
| A-27 | Slot check Lambda reaches RDS with IAM database authentication and a LOGIN role without other privilege (§5d) | Accept |
