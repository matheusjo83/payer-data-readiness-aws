# Compatibility matrix

How each upstream area maps to this project, per upstream version. **Confirmed** means read in the
source or documentation of a released tag. **Planned** means listed in the upstream backlog and not
released: nothing planned is assumed to arrive as planned. Upstream `main` is never consumed.

Pinned upstream: **v3.7.0** (`d276999`), see [`upstream.lock`](../upstream.lock), since the AWS
v0.6.0 [impact assessment](14-upstream-v3.7.0-impact.md) was approved (D-64, 2026-12-08). AWS
releases v0.1.0 to v0.4.0 were built on v3.5.0 (`fb4d005`), v0.5.0 on v3.6.0 (`0f8e3d0`); the
cross-version regression of v0.6.0 compares v3.6.0's pipeline with v3.7.0's on the same harness.
The first table records v3.5.0 and v3.6.0 as of v0.5.0; the second, what v3.7.0 changed.

| Area | v3.5.0 (previous pin, confirmed) | v3.6.0 (pinned, confirmed at `0f8e3d0`) | After v3.6.0 (planned) | AWS component | AWS release that integrates it | Infrastructure redesign if it changes? |
|---|---|---|---|---|---|---|
| Runtime dependencies | `requirements.txt`, `docker-compose.yml` | Both unchanged (byte-identical) | — | Pipeline, API, dashboard and legacy-db images | v0.5.0 (rebuilt from the new source only) | No |
| Legacy source and CDC | Postgres 16 + wal2json; slot with `max_slot_wal_keep_size=1GB`; peek/advance with LSN watermark; change batch picks rows with Postgres `random()` | No schema change (no `make reset`). The scale benchmark's change batch is repeatable: `--seed` and `--as-of`, rows taken in a fixed order, a synthetic clock (`make change-batch-test`). `make changes` and `cdc-check` still use the wall clock and are unseeded | — | RDS PostgreSQL 16 parameter group; DSN from Secrets Manager | v0.3.0 (adapter), v0.5.0 (repeatable batch in the comparison) | No: the batch is a workload input |
| Slot drill | `pg_switch_wal()` + `CHECKPOINT` as superuser | Unchanged | — | Adapter drill: `pg_logical_emit_message`, `CHECKPOINT` only if permitted (R-02; verified locally) | v0.3.0 | No |
| DuckLake lakehouse | Postgres catalog, Parquet on a local path | `ingestion/lakehouse.py` and `dbt/profiles.yml` unchanged: the two build-time patches (D-33) apply unchanged (checked with `patch --dry-run`); the object storage proposal is not adopted | — | Catalog on RDS; Parquet on S3 or task storage (ADR 0005) | v0.3.0 | No: `LAKEHOUSE_DATA_PATH` is the interface |
| dbt models and tests | v3.5.0 rules version | Terminology check joins on (system, code) (8.2); SQL on FHIR compiler, one `json_extract` per path step, same output (8.3); identity evaluation tables `identity_eval_metrics`, `identity_pr_curve` (8.4); first-name guard, day-month swapped birth date level, birth-year blocking (8.6), dedupe first-name guard (8.7), birth date guard and review reason `birth_date_disagrees` (8.11); seed `first_name_nicknames_public.csv` | — | Unchanged workload in the pipeline image | v0.5.0 | No: the image changes, not the infrastructure |
| Splink thresholds and quality gates | As in v3.5.0 | Decision thresholds (`member_xref`, `pbm_duplicate_pairs`), dbt variables and the numeric limits of the identity gates (`assert_identity_match_quality.sql`, `scale_check.py`) identical to v3.5.0; the models' comparisons and blocking changed (row above). Identity gates still fail at 10x and 30x, by design | — | Never modified here | v0.5.0 | No |
| Public-names scenario | — | New, optional (8.5, upstream ADR 0003): `NAMES=public`; derived tables committed; the SSA and Census sources are downloaded by hand only to verify them (SHA-256 pinned) | — | Not in the campaign plan (original names, as upstream's reference); its inputs would be staged only if adopted | Not planned | No |
| Terminology inputs | CMS ICD-10-CM (SHA-256 pinned), FDA NDC (weekly, unpinned) | Unchanged inputs; the benchmark records the ISO week of the code system releases (`terminology_week`); FHIR validation counts a code of a system tx.fhir.org cannot resolve as unverified, not as an error | — | Pre-staged in the input bucket, one NDC snapshot per campaign | v0.3.0 | No |
| Synthea | v4.0.0, base population | Unchanged; the generator writes `data/synthea/settings.json` for the evidence packages | — | Pre-staged jar; generation task | v0.3.0 | No |
| Scale benchmark harness | `docker compose` reset, `docker stats`, `wait4`, `pg_ls_waldir()`; SQL names the databases `payer_legacy` and `lakehouse` | Same Docker calls (`compose`, `exec ... psql`, `stats`, `volume rm`) plus three in `scripts/evidence.py`, found by the 1x run, not by the assessment: `psql -v ON_ERROR_STOP=1` (accepted by the shim since v0.5.0), `docker version` and `docker inspect` (refused on AWS, where no Docker exists; upstream records those facts as empty); new `--seed`, `--names`, `--stage`; one evidence package per factor; the `pipeline_ref` input (a pipeline of another ref on the same data) in the workflow | — | Benchmark execution framework with AWS adapters (shim: one psql variable accepted in v0.5.0) | v0.3.0 (framework), v0.5.0 (options, packages) | No: the framework records facts; the format is versioned |
| Evidence package format | Not in v3.5.0 | Released (8.1, upstream ADR 0002, `scripts/evidence.py`): facts with provenance, logs sanitized, `REPRODUCE.md`, `LIMITATIONS.md`, `SHA256SUMS`, nested packages verified in turn; `make evidence-verify` | — | AWS facts in an outer package with upstream's packages nested unchanged, replacing the v0.4.0 sidecar (D-41) | v0.5.0 | No |
| Quality history | Snapshots and CI artifacts | Archive branch `quality-history` (8.0, upstream ADR 0001); `dq-history` reads it | — | Stays in GitHub; AWS runs emit snapshots | v0.5.0 | No |
| HAPI FHIR | v8.12.0-2, embedded H2, republished in full | Unchanged | HAPI at scale and H2 vs PostgreSQL (9.0) | One ECS task, H2 kept | v0.6.0 | Possibly: a HAPI database would add an RDS instance (a module input, not a redesign) |
| Bulk Export jobs | In memory, deleted on restart | Unchanged | Persistent jobs (9.1) | Task-local; documented as lost on task stop | v0.6.0 | Possibly: persistence may need storage the task mounts |
| Consent and revocation | Group-level revocation | Unchanged | Individual revocation (9.2) | No AWS-specific behavior | v0.6.0 | No |
| API load testing | None | None | k6 benchmark (9.3) | Load task inside the VPC | v0.6.0 (method), v0.8.0 (run) | No |
| PAS notifications | Outbox in the legacy DB, backoff | Unchanged | State machine (9.5) | Outbox on RDS | v0.6.0 | No |
| SMART authorization server | Project server; key and tokens in memory; no TLS | Unchanged | Comparative ADR and changes (10.1) | Not redesigned here; follows the upstream ADR | v0.7.0 | Possibly: a persistent key (Secrets Manager or KMS) or a separate identity service |
| Conformance suites | HL7 validator + tx.fhir.org | Unchanged (validation counting fix above) | Inferno spike (10.3) | Egress to tx.fhir.org | v0.7.0 | No |
| Orchestration | Airflow 3 DAGs (30-minute refresh, manual full refresh, 5-minute slot monitor) | Unchanged | — | Step Functions + EventBridge Scheduler, same tasks and retries (ADR 0003) | v0.3.0 | No |
| CI | GitHub Actions `ubuntu-24.04` | Scale workflow inputs `stage`, `pipeline_ref`, `terminology_week`, `seed`, `names`, `terminology_equivalence_ref`; `Quality history archive` workflow | — | This repository's own workflows | v0.4.0, v0.5.0 (seed and as-of in the equivalence suites) | No |

## Upstream v3.7.0 (pinned, confirmed at `d276999`)

Only the areas v3.7.0 changed; every other row of the table above holds for v3.7.0 (measured in
the diff, [14](14-upstream-v3.7.0-impact.md) §2 and §3).

| Area | v3.7.0 (confirmed) | AWS component | AWS release | Infrastructure redesign? |
|---|---|---|---|---|
| Legacy source and CDC | New table `mbr_p2p_rvk`, captured by CDC (9.2); `make reset` needed | RDS PostgreSQL 16; the slot gate's CDC condition requires every table of the loader's list | v0.6.0 | No |
| dbt models and tests | 70 to 73 models, 304 to 319 tests, all for item 9.2; no identity model changed | Unchanged workload in the pipeline image | v0.6.0 | No |
| Bulk Export jobs | Persisted in the legacy database, schema `bulk_export` (9.1); survive a gateway restart | Schema on the legacy RDS instance; the application role already owns the database (measured: `CREATE` on the database is needed even if the schema exists) | v0.6.0 | No |
| Consent and revocation | One member's Payer-to-Payer consent, schema `p2p_consent` (9.2) | Legacy RDS instance; Provider Access gateways take `LEGACY_PG_DSN` (same security group path) | v0.6.0 | No |
| PAS notifications | Prior authorization state machine in the gateway (9.5) | Outbox on RDS, unchanged | v0.6.0 | No |
| HAPI FHIR | H2 kept as default; PostgreSQL variant measured at 10x and 30x (9.0, `make scale-api`, not a step here) | One ECS task, H2, 1x only (A-49) | v0.6.0 | Not at 1x; a HAPI database would add an RDS instance (a module input) |
| Failure checks | `make fhir-failure-check` (9.4): legacy database stopped and started, Provider Access FHIR server off the network and back, gateway killed during an export (9.1) | Shim maps `stop`, `start`, `kill`, `inspect` and `network` to the services backend; RDS stop and start through `failures.py` (fake cloud only); FHIR outage through a proxy in the test profile only (D-65, D-66) | v0.6.0 | No: the API task keeps one task (D-65) |
| API load testing | k6 benchmark (9.3, `grafana/k6:2.4.0` by digest), a report, not a gate | Load task inside the VPC; derived k6 image with zlib upgraded (D-65), C3 blocked until a validated digest | v0.6.0 (method), v0.8.0 (run) | No |

## Known upstream limitations carried over

These are upstream properties, documented upstream, that the AWS port inherits and does not fix
(fixing them would duplicate upstream work or change semantics). As of v3.6.0, with v3.7.0's changes noted:

- The SMART server keeps its signing key, codes and refresh tokens in memory, has no revocation,
  introspection or TLS; the member login is simulated.
- Bulk Export jobs live in memory; a gateway restart loses running and finished jobs (fixed in
  v3.7.0: persisted in the legacy database).
- HAPI runs on embedded H2 and is republished in full on every publish; the FHIR APIs are not run
  at scale (v3.7.0: H2 fails at 10x and 30x, PostgreSQL holds 30x; H2 still the default).
- The identity quality gates fail at 10x and 30x (v3.6.0: linkage recall 91.8% and 80.0% in the
  original scenario; with public names the linkage gate fails at 10x and 30x on 2 and 9 wrong
  links). By design, recorded as results, not relaxed.
- The full build's peak memory at 30x is 9.7 GB (v3.6.0, from 8.5 GB in v3.5.0), against a DuckDB
  limit of about 11 GB on a 16 GB runner.
- The benchmark records the containers' CPU, not the dbt process's.
- The NDC directory is not pinned upstream; tx.fhir.org can change its answers without a code change.
- The legacy image uses the moving `postgres:16` tag and an unpinned wal2json package (this
  repository pins the base by digest).
- `$bulk-member-match` answers synchronously; no X12 278; one service per PAS request.
- One DuckLake catalog commit conflict was observed upstream in four local 1x runs (cause not established).

Not verifiable before an authorized campaign (stated in the release notes): real IAM permissions,
OIDC federation, resource creation and destruction, billing data, the watchdog against real APIs.
