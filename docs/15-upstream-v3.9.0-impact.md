# Upstream v3.9.0 impact assessment (from v3.7.0, v3.8.0 included)

Status: **proposal for the owner's decision** (D-67: one assessment from the v3.7.0 pin straight to
v3.9.0, no per-release pin or regression). Read-only: `upstream.lock` stays at v3.7.0 until
approved; nothing deployed, AWS spend USD 0.00. Figures are labelled measured (here), upstream's
(measured by upstream, as published) or estimate/hypothesis.

## 1. What was read

- Upstream v3.8.0 (`82f880e`, released 2026-12-08T21:56:49Z, "Phase 10: security and conformance")
  and v3.9.0 (`7920c4d`, released 2026-12-09T04:01:40Z, "Phase 11: findings", marked Latest, not a
  draft or prerelease; `main` points at the tag), read at the tags in a read-only clone outside the
  repository; `main` not consumed. Their release notes, `docs/results.md` and the diff from v3.7.0:
  14 + 19 commits, 43 files, +4,242 / -195 lines (measured).
- Upstream describes v3.8.0 as closing the evolution phase planned after v3.5.0 and v3.9.0 as the
  findings of Phases 9 and 10 with no new scope.
- This repository at v0.6.0 (`b010cb1`): adapters, docker shim, patches, equivalence and regression
  harnesses, Terraform modules, cost model.

## 2. Release notes review (upstream's items, as released)

| Item | Release | What upstream released | Measured by upstream |
|---|---|---|---|
| 10.1 | v3.8.0 | Authorization server compared with Keycloak 26.8.2 and kept (upstream ADR 0012), hardened: keys, clients, grants and issued tokens in the legacy database (schema `smart_auth`, `LEGACY_PG_DSN`); key rotation (`--rotate-key`, old key published a day); `POST /revoke`, `POST /introspect`, `GET /revocations`; gateways registered as resource-server clients with their own keys (`data/fhir_auth/gateway/`); tokens must carry `jti` | Keycloak: 28-31 s start, about 1 GB; the project's server 0.2 s, 38 MB |
| 10.2 | v3.8.0 | Negative token tests; every request audited in the legacy database (schema `access_audit`, the token's `jti`, never the token); no token in any container's log; `REVOCATION_MODE` `list` (default, 5 s) or `introspect` | List: p50 88 against 87 ms; introspection +19 ms, -16% throughput |
| 10.3, 10.4 | v3.8.0 | Inferno kits (manual workflow, not in CI) and twelve seeded defects | See upstream's notes; kits for other IG versions inconclusive |
| 10.5 | v3.8.0 | Traceability matrix, `make traceability` in CI after `fhir-validate-all` | 51 of 51 requirements passed |
| 11.2 | v3.9.0 | HAPI on PostgreSQL by default: new service `fhir-db` (PostgreSQL 16 by digest, databases `hapi_patient`, `hapi_provider`, `fhir_publish`); incremental publish (state in `fhir_publish`, `FHIR_PUBLISH_DSN`); `make fhir-publish-check` in CI (rebuild gold, publish only changes, second publish sends nothing, both HAPI restarted keep their totals); H2 kept as `docker-compose.hapi-h2.yml` for `scale-api` | 1x on PostgreSQL: 0.74 GB on disk, servers' peak 1,764 MB (item 9.0); CI: 191 and 198 of about 42,600 resources re-sent, 13 deleted, 5-7 s; first publish 122 s against 207 s on H2 |
| 11.1 | v3.9.0 | Provider Access cache of attribution lists and opt-outs (conditional reads, opt-out applies to the next request) | p50 about 890 ms to 55-93 ms; still 2.5-4.4x Patient Access (target 2x, missed) |
| 11.3 | v3.9.0 | Inferno validator restarted before each kit (killed for memory, heap up to 13 GB); `oauth-uris` removed from the Provider Access CapabilityStatement | 19 validations ran |
| 11.4 | v3.9.0 | `ducklake_max_retry_count: 100` in dbt's profile; DuckLake stress workflow (manual); legacy database image pinned (`postgres:16` by digest, wal2json `2.7-2.pgdg13+1`) | Conflict 3 of 100 runs with 10 retries, 0 of 40 with 100 |

Operational notes from upstream: `fhir-auth` and the Patient Access gateway now depend on
`legacy-db`; register the clients again (`make fhir-clients`); `make fhir-reset` empties the HAPI
servers and the publish state; H2 only through the overlay.

## 3. Impact on what exists (measured here unless stated)

- **Data pipeline: unchanged.** No change under `ingestion/`, `dbt/models`, `dbt/macros`,
  `dbt/seeds`, `dbt/tests` or `requirements.txt` from v3.7.0 to v3.9.0. The identity lineage is
  untouched, so class E of the regression is empty again, and the pipeline's outputs should be
  equal between v3.7.0 and v3.9.0 (hypothesis, the regression shows it).
- **Patches.** `0001` (`ingestion/lakehouse.py`) applies unchanged to v3.9.0; **`0002`
  (`dbt/profiles.yml`) does not apply**: upstream added a `settings` block to the `local` target.
  Rebased, the `s3` and `s3_emulator` targets would still lack `ducklake_max_retry_count: 100`, so
  the adapted pipeline would keep DuckLake's default of 10 retries, the configuration upstream
  measured failing (A-56).
- **HAPI's database (11.2).** A new PostgreSQL service with three databases. On AWS it is a
  database decision: the RDS module allows exactly two instances, `legacy` (CDC source, logical
  replication) and `catalog` (DuckLake). HAPI's JDBC URL, user and password and
  `FHIR_PUBLISH_DSN` are settings, so no upstream change is needed; `rds.force_ssl=1` means each DSN
  needs TLS (hypothesis: the HAPI image's PostgreSQL driver and psycopg accept `sslmode=require`;
  to verify locally with a TLS-only stand-in). A-55.
- **H2 concern of A-49 relieved.** Since HAPI keeps its data in PostgreSQL, restarting it (or
  replacing the API task) no longer empties it; the republish-before-recovery condition of A-49
  is no longer needed for the default store.
- **Legacy database, new schemas.** `smart_auth` (keys, including the private signing key, clients,
  grants, tokens) and `access_audit` (one row per request), both created with
  `CREATE SCHEMA IF NOT EXISTS` at start: the same `CREATE` privilege on the database as
  `bulk_export` (measured in v0.6.0: the application role owns the database), so no new
  privilege. `snapshot.py` must leave both out of the dataset digests (state, not data), and no
  evidence may copy `smart_auth` (private keys). A-60.
- **Docker shim (AWS mode).** New calls in steps of upstream's CI, read in the source:
  - `fhir/publish_check.py`: `docker restart payer-fhir-server payer-fhir-server-provider`
    (supported: services backend);
  - `fhir/security_check.py`: `docker restart payer-fhir-auth` (supported);
    `docker exec payer-fhir-auth python -I /opt/auth/server.py --rotate-key` (supported locally by
    the services backend; on AWS no `exec`); `docker ps --format {{.Names}} --filter name=payer-`
    and `docker logs NAME` for every listed container: **refused**, so the adapted
    `fhir-security-check` would fail.
  - `--rotate-key` only touches the database (`AuthStore.rotate_key`, then exit; the server reads
    its keys again every 5 s): it can run as a one-off task of the same image with the same DSN.
  - Not steps (not in upstream's CI): `scripts/scale_api.py` (`docker compose config`,
    `docker volume rm`), `perf/revocation_bench.py` (`docker compose up --force-recreate`), the
    Inferno, Keycloak and DuckLake spikes. A-57.
- **ECS restart semantics.** ECS cannot restart one container of a running task: on AWS
  `docker restart payer-fhir-auth` or of the HAPI containers can only be a task replacement (all
  containers of the API family), which tests more than upstream's check (the gateways' caches and
  connections are lost too). With HAPI and the authorization server on RDS, the checks' assertions
  (same totals, earlier tokens still accepted, refresh still works) should still hold (hypothesis).
- **Shared files.** The gateways read their resource-server keys from `data/fhir_auth/gateway/`,
  written by the `fhir-clients` step: a third directory shared between a batch task and the API
  task, on top of the two left undesigned in v0.3.0 (docs/11 §5). A-58.
- **Equivalence harness.** Upstream's CI adds `traceability` after `fhir-validate-all`, and
  `dbt` then `fhir-publish-check` after `cdc-check` (measured in `ci.yml` at v3.9.0). The
  traceability report links to upstream's repository with the run ID given (cosmetic).
  `compose.adapted.yml` needs the `fhir-db` stand-in, the new environment variables and the
  gateway key mount.
- **Images.** The legacy database Dockerfile now names the same `postgres:16` digest this
  repository already pins (the named-context substitution becomes a no-op) and pins wal2json
  `2.7-2.pgdg13+1`: the build fails once the PostgreSQL apt repository stops serving that version
  (upstream's intent). `fhir-db` uses the pinned `postgres:16` digest. No new image.
- **Networking.** HAPI to its database and the authorization server to the legacy database:
  the ECS security group already reaches the RDS group on PostgreSQL (measured in v0.6.0 for the
  gateways). No new egress (the Inferno spike's internet access is not adopted).
- **Release plan.** `release-gates.json` ties v0.7.0 to v1.0.0 to upstream v3.8.0 ("Upstream
  v3.8.0 integration and final execution plan"); the release plan expected the authorization
  server decision from upstream's ADR: it is ADR 0012, the project's own server kept (no Keycloak,
  no Cognito here). A-54.

## 4. Compatibility matrix (to update on adoption)

New rows: HAPI database (`fhir-db`, three databases), authorization server state and audit in the
legacy database, gateway resource-server keys, traceability, incremental publish. Changed: SMART
authorization server (no longer in memory: limitation removed), HAPI FHIR (PostgreSQL default),
DuckLake (retry setting), legacy image (wal2json pinned). Spikes (Inferno, Keycloak, DuckLake
stress) listed as not adopted.

## 5. Sizing (estimate)

- Pipeline task: unchanged (no pipeline change; the retry setting changes conflicts, not memory).
- API task: HAPI on PostgreSQL peaked lower than on H2 at 1x (1,764 against 2,151 MB, upstream's);
  the gateway cache adds attribution lists and opt-outs in memory (small at 1x, not measured here).
- Databases: under A-55 A no new instance; HAPI at 1x adds about 0.74 GB (upstream's) to the
  catalog instance's 20 GB. Under A-55 B a third RDS instance in every campaign that runs the APIs
  (smoke and C3), priced only if chosen. 10x and 30x APIs remain out of the plan (21.9 GB at 30x,
  upstream's).
- Secrets: under A-58 A, a few more Secrets Manager secrets prorated over the campaign windows
  (estimate: cents; priced in v0.7.0 with the new pricing snapshot, L-01).

## 6. Local regression and 1x comparison

- Regression v3.7.0 to v3.9.0 on the pinned harness, classes E, T, Q, R (D-48, D-52 to D-58):
  lineage rebuilt from `dbt ls` on v3.9.0 (expected: no identity change), explanations only for
  differences read with their cause (the publish reports change shape: `sent`, `deletions`, the
  state per server). A v3.8.0 run only to isolate an unexplained difference (D-67).
- 1x equivalence on v3.9.0, both architectures, with the new steps; the failure checks and the
  outage proxy proof of v0.6.0 kept.

## 7. Not verifiable without AWS

As in v0.6.0 (R-01 to R-03, RDS stop and start timing, IAM), plus: wal2json on RDS against
upstream's pinned 2.7 (the RDS engine ships its own version; to record in the smoke test); HAPI on
RDS with TLS forced; the API task's replacement as the AWS form of `docker restart`; the key
rotation as a one-off task; the log check against CloudWatch Logs; the gateways reading their keys
from the chosen store.

## 8. Decisions requested

| ID | Question | Alternatives | Recommendation |
|---|---|---|---|
| A-54 | Target and gates | A: pin v3.9.0 directly; v0.7.0 and later gates re-targeted from v3.8.0 to v3.9.0 (`7920c4d`); v0.7.0 retitled "Upstream v3.9.0 integration and final execution plan" and authorized for its local part only (AWS spend USD 0.00, no deploy), the execution plan still submitted for approval; B: pin v3.8.0 first, then v3.9.0 (two passes); C: a v0.6.1 for the integration, v0.7.0 kept for the plan | **A** (D-67): upstream's work is finished and v3.9.0 adds no scope; one pass, a v3.8.0 run only to isolate a difference |
| A-55 | HAPI's database on AWS | A: databases `hapi_patient`, `hapi_provider` and `fhir_publish` on the existing `catalog` RDS instance, own role with an RDS-managed or Secrets Manager password, TLS in every DSN; locally on the catalog stand-in; B: a third RDS instance `fhir`; C: on the `legacy` instance; D: keep H2 through upstream's overlay; E: PostgreSQL as a container in the API task | **A**: no new instance, managed and private like the rest, upstream's own layout (a separate server holding three databases) kept in kind. C puts HAPI's writes in the WAL the CDC slot holds; D fails upstream's restart check and departs from its default; E loses the data with the task and an unmanaged database contradicts architecture B. B if C3 shows contention on the catalog instance |
| A-56 | Patch 0002 on v3.9.0 | A: rebase; `s3` and `s3_emulator` carry the same `settings` as `local` (`ducklake_max_retry_count: 100`), with a test that every target's settings equal `local`'s; B: rebase without the setting | **A**: B would keep the configuration upstream measured failing; the test catches the next upstream change to `local` |
| A-57 | New docker calls of `fhir-security-check` and `fhir-publish-check` | A: locally, the shim accepts exactly upstream's forms (`ps --format {{.Names}} --filter name=payer-`, `logs NAME`) through the services backend, names as upstream's; on AWS, `logs` read from the API task's CloudWatch log streams by a logs adapter, `ps` lists the API family's containers, `exec ... --rotate-key` becomes a one-off task of the API image, `restart` a task replacement; AWS forms tested against the fake cloud only, IAM deferred to the smoke test (protected scope); B: A locally, AWS forms left for the smoke test; C: those checks declared an environment failure on the adapted side | **A**: the log check is a security check (no token in any log) whose AWS form is exactly where tokens could leak (CloudWatch); designed and tested like the failure adapters of v0.6.0. The task replacement is broader than upstream's restart: recorded as such |
| A-58 | Gateway resource-server keys (and the two shared directories of docs/11 §5) | A: Secrets Manager, one secret per key, written by the `fhir-clients` task, read by an entrypoint of this repository's API image onto a tmpfs file (mode 0600); B: an S3 prefix with SSE-S3 only those roles reach; C: EFS shared by the batch and API tasks | **A** for the private keys (credentials belong in the secrets store, not in a bucket that also holds evidence); a design note before code, tested against the fake cloud; the non-secret files (endpoints, clients without keys) in the same note |
| A-59 | Legacy image pins (wal2json `2.7-2.pgdg13+1`, PostgreSQL 16.16) | A: follow upstream; a build failure when apt drops the version is a pin to renew through an assessment, not worked around; record the RDS engine version and its wal2json version in the smoke evidence (R-01 extended); B: drop the wal2json pin in this repository's build | **A**: B departs from upstream's reproducibility fix |
| A-60 | State schemas and private keys in evidence | A: `snapshot.py` leaves `smart_auth` and `access_audit` out of the dataset digests (as `bulk_export`); no evidence copies `smart_auth`; a PEM private key pattern added to `check_repo.py` and `sanitize.py` | **A** |
| A-61 | Upstream spikes and benchmarks | A: none becomes a step (Inferno, Keycloak, DuckLake stress, revocation bench; k6 stays C3); the DuckLake stress run once in free CI on the adapted path (catalog in PostgreSQL, data on the S3 emulator) as a measurement, not a gate, since S3 latency may change the conflict rate; B: none run here | **A**: the retry setting was measured on local disk only; one measurement on the object-storage path is cheap and tells whether 100 retries hold there (hypothesis to test) |
| A-62 | Equivalence and regression for v3.9.0 | A: sequence `... fhir-validate-all, traceability, cdc-check, dbt, fhir-publish-check, dq-...` as upstream's CI; regression pair v3.7.0 to v3.9.0, lineage from `dbt ls`, explanations per D-48; a v3.8.0 run only to isolate | **A** |

## 9. Implementation log (v0.7.0 local, D-68)

- **Pin (A-54).** `upstream.lock` at v3.9.0, full SHA `7920c4dc87def9495260f6d7a12c0d84548b59f4`
  (release 2026-12-09T04:01:40Z, Latest, not a draft or prerelease; lightweight tag; `main` at the
  tag); v3.7.0 first under `previous_pins`, marked as the comparison reference (AWS v0.6.0).
  `release-gates.json`: v0.7.0 to v1.0.0 require v3.9.0 at that commit; v0.7.0 `in_progress`,
  retitled, with `comparison_reference` and the D-68 scope. 58 staged inputs verify against the
  v3.9.0 sources with 0 mismatches (measured). Lineage: `git diff v3.7.0 v3.9.0 -- dbt/` changes
  only `dbt/profiles.yml`, so class E stays empty (`lineage.py --check`: 0 models).
- **Patch 0002 (A-56).** Rebuilt on v3.9.0: `s3` and `s3_emulator` carry the `local` target's
  `settings`. `tests/test_patches.py` (standard library) checks every target's settings equal
  upstream's `local`; `tests/integration/test_dbt_settings.py` opens each target with dbt-duckdb
  (catalog in PostgreSQL 16, moto for S3) and reads `current_setting('ducklake_max_retry_count')`.
  **Measured locally 2026-12-09:** 100 on `local`, `s3` and `s3_emulator`; the control without the
  settings block reads 10, so a silent fall back is detected. `prepare.sh`: both patches apply.
- **HAPI on the catalog instance (A-55).** `bootstrap.sh`: `hapi_patient`, `hapi_provider` and
  `fhir_publish` on the catalog stand-in, one role each, `CONNECT` revoked from `PUBLIC`; TLS only
  for those databases (`hostssl`, `hostnossl ... reject`), a CA per run, every client with
  `verify-full`. **Measured locally 2026-12-09:** `verify-full` connects (TLSv1.3); without TLS
  refused by `pg_hba`; another database's role refused (no `CONNECT`); a host name outside the
  certificate refused; HAPI v8.12.0-2 connects over TLS as `pdr_hapi_patient` (seen in
  `pg_stat_ssl`); a resource written before `docker restart` is read back after it (30 s), the
  total unchanged. **Contention, explicit:** the catalog instance now serves DuckLake's catalog and
  both HAPI servers; in the CI sequence they are busy at different times except `fhir-publish-check`
  after `dbt`, which run in sequence; C3 (load) would load HAPI alone. Measured on RDS only in an
  authorized campaign (CPU, connections, I/O per database); the trigger for A-55 B (a third
  instance) is contention seen there. **A-49 stays open** until the equivalence shows upstream's
  `fhir-publish-check` restart group passing on the adapted side.
- **Docker shim (A-57).** Exact forms only: `ps --format {{.Names}} --filter name=payer-`,
  `logs <payer-...>`, `restart` of API containers, `exec payer-fhir-auth python -I
  /opt/auth/server.py --rotate-key`; locally to the engine, on ECS through `api_task.py` (moto:
  calls and parameters; the service scheduler simulated). Still needs a real test: the time a
  service takes to replace a stopped task and pass its health checks within upstream's waits;
  the delivery delay of awslogs (the log check could read before the last lines arrive); IAM.
- **State schemas and keys (A-60).** `smart_auth` and `access_audit` out of the dataset digests;
  `state_checks()` records facts per side (keys rotated, one active, private keys PEM, refresh
  tokens stored as digests, tokens with a jti; audit rows written, no token in any row, identified
  requests with their jti), compared as a report; integration test on upstream's DDL. PEM private
  keys (PKCS#8, PKCS#1, EC, encrypted, OpenSSH) refused by `check_repo.py` and removed whole by
  `sanitize.py`, tested with keys made as upstream and the bootstrap make them.
- **DuckLake stress (A-61).** Workflow `ducklake-stress`: upstream's spike unchanged on the adapted
  path (catalog in PostgreSQL, Parquet on moto, target `s3_emulator` checked at 100 retries first).
  A measurement, not a gate; real S3 pending a separate authorization.
- **Wal2json (A-59).** Followed where this project installs it (the legacy stand-in is upstream's
  image); the smoke test's duty recorded under R-01.
- **Sequence (A-62).** `run.py` follows upstream v3.9.0's CI order (traceability; `dbt` and
  `fhir-publish-check` after `cdc-check`); a step run twice is compared per run (`dbt#2`).
  `traceability` and `fhir-publish-check` are steps; `fhir-reset`, `fhir-auth-rotate`,
  `fhir-revocation-bench` and the spikes are not.

## 10. Design note: the SMART keys and shared files on AWS (A-58, D-68)

Status: **for the owner's review; no code until approved** (D-68). Secrets Manager is the approved
store. Local and fake cloud only; nothing on AWS.

**What upstream writes and who reads it** (read in `fhir/auth/clients.py`, `fhir/auth/server.py`,
`fhir/gateway/smart.py`, `gateway.py` and `prior_auth.py` at v3.9.0):

| File (under `data/fhir_auth/`) | Secret? | Written by | Read by | When read |
|---|---|---|---|---|
| `keys/<client>.pem` (ES384, PKCS#8): providers, payers, the two admin clients | yes | `fhir-clients` (batch) | the batch steps acting as those clients: `fhir-publish`, the API checks, `fhir-publish-check` | at each assertion |
| `gateway/gateway-patient-access.pem` | yes | `fhir-clients` | the Patient Access gateway | at each assertion (introspection, revocation list) |
| `gateway/gateway-provider-access.pem` | yes | `fhir-clients` | the Provider Access gateway and the expiry gateway | same |
| `clients.json` (registrations, public JWKs) | no | `fhir-clients` | `fhir-auth` | whenever its mtime changes (imported into `smart_auth.client`) |
| `endpoints/notification_endpoints.json` | no | `fhir-clients` | the Provider Access gateway (PAS) | per notification |

Two facts shape the design: the files appear **after** the API task started (upstream's order:
`fhir-up`, then `dbt`, then `fhir-clients` inside `fhir-publish`), and every reader reads them
lazily, so they must reach the running task without restarting it (upstream does not restart it).

**Proposal.**

1. **Writer.** After upstream's `clients.py`, the `fhir-clients` step (pdr-step post-step, this
   repository's code) stores each private key it created as its own secret,
   `<prefix>/smart/<client>` (tags of ADR 0007, the AWS managed key `aws/secretsmanager`), and the
   two non-secret files under the run's prefix of the evidence bucket. Keys already stored are
   never overwritten (upstream keeps existing keys too). Nothing is logged but secret names.
2. **Batch readers.** A pdr-step pre-step places the client keys a step needs, fetched by name,
   in the task's scratch storage (mode 0600), as `inputs.py` places inputs; deleted when the step
   ends. Only `fhir-clients` may create secrets: it runs in the utility family, whose role alone
   has `secretsmanager:CreateSecret`/`PutSecretValue` on `<prefix>/smart/*`; the pipeline role has
   `GetSecretValue` on `<prefix>/smart/*` minus the gateway keys.
3. **API task readers.** A non-essential sidecar of this repository's API image (`pdr-sync`)
   polls every 5 s (the auth server's own reload period) and writes: the Patient Access key into
   a task volume mounted read-only only into `fhir-gateway-patient`; the Provider Access key into
   another, mounted only into `fhir-gateway` and `fhir-gateway-expiry`; `clients.json` into the
   volume of `fhir-auth`; the endpoints file into `fhir-gateway`'s. Files are replaced atomically
   (write, then rename), mode 0400, owned by the reading container's user. The gateways run
   upstream's command unchanged with `GATEWAY_KEY_FILE` pointing into their volume.
4. **How a key reaches the process.** Secrets Manager → the sidecar (task role) → a file on a
   task volume → upstream's `read_bytes()` at each assertion. Not through ECS `secrets`: they
   become environment variables fixed at container start, and the keys do not exist yet then.

**Limits, stated.** Fargate has no tmpfs: the files sit on the task's ephemeral storage, which
Fargate encrypts (AES-256, AWS managed; to confirm in the smoke test). The task role is shared by
every container of a task, so any container could call Secrets Manager with it: the per-gateway
separation is by volume mounts, not by IAM. The pipeline role can read client keys it does not
need in a given step (per-step IAM would need one task family per step).

**Rotation, and how it is validated.**

- *Signing keys of the authorization server:* in `smart_auth` (upstream), rotated by the one-off
  task of A-57; upstream's own `fhir-security-check` asserts both keys published and tokens of
  both accepted. Locally that check runs in the equivalence; on AWS in the smoke test.
- *Gateway and client keys:* upstream never rotates them. Proposed validation, beyond upstream, in
  a local test with moto (Secrets Manager) and the adapted API containers: a new secret version
  and an updated `clients.json` are picked up by the sidecar; the gateway's next introspection
  call succeeds with the new key; once the registration drops the old key, an assertion signed by
  it is refused (401). The sidecar's lag (at most one poll) is measured and reported.
- *Smoke test (separate authorization):* the same sequence against real Secrets Manager; the IAM
  actions above verified by CloudTrail.

**Questions for the owner.** (a) The sidecar (above) against EFS shared by the batch and API tasks
(simpler file semantics, a mount target per subnet, a network and cost item). (b) Whether the
pipeline role may read every client key (proposed) or one task family per key-using step.
