# Compatibility matrix

How each upstream area maps to this project, per upstream version. **Confirmed** means read in the
v3.5.0 source or documentation. **On main** means merged upstream after v3.5.0 and not released:
it is never consumed, only noted. **Planned** means listed in the upstream backlog and not merged.
Nothing planned is assumed to arrive as planned.

Pinned upstream: **v3.5.0** (`fb4d005`), see [`upstream.lock`](../upstream.lock).

| Area | v3.5.0 (pinned, confirmed) | After v3.5.0 | AWS component | AWS release that integrates it | Infrastructure redesign if it changes? |
|---|---|---|---|---|---|
| Legacy source and CDC | Postgres 16 + wal2json; slot with `max_slot_wal_keep_size=1GB`; peek/advance with LSN watermark | Repeatable change batch (`--seed`, `--as-of`): on main | RDS PostgreSQL 16 parameter group; DSN from Secrets Manager | v0.3.0 (adapter), v0.5.0 (change batch) | No: the batch is a workload input |
| Slot drill | `pg_switch_wal()` + `CHECKPOINT` as superuser | — | Adapter drill: `pg_logical_emit_message`, `CHECKPOINT` only if permitted (R-02; verified locally) | v0.3.0 | No |
| DuckLake lakehouse | Postgres catalog, Parquet on local path | — | Catalog on RDS; Parquet on S3 or task storage (ADR 0005) | v0.3.0 | No: `LAKEHOUSE_DATA_PATH` is the interface |
| dbt models and tests | v3.5.0 rules version | Terminology join fix (8.2), compiler extraction (8.3), identity evaluation (8.4), names scenario (8.5), linkage and dedupe tuning (8.6, 8.7), birth date guard (8.11): on main | Unchanged workload in the pipeline image | v0.5.0 | No: the image changes, not the infrastructure |
| Splink thresholds and quality gates | As in v3.5.0 | Tuned on main | Never modified here | v0.5.0 | No |
| Terminology inputs | CMS ICD-10-CM (SHA-256 pinned), FDA NDC (weekly, unpinned) | — | Pre-staged in the input bucket, one NDC snapshot per campaign | v0.3.0 | No |
| Synthea | v4.0.0, base population | — | Pre-staged jar; generation task | v0.3.0 | No |
| Scale benchmark harness | `docker compose` reset, `docker stats`, `wait4`, `pg_ls_waldir()`; SQL names the databases `payer_legacy` and `lakehouse` | Evidence packages (8.1), stages and `pipeline_ref`: on main | Benchmark execution framework with AWS adapters | v0.3.0 (framework), v0.5.0 (evidence format) | No: the framework records facts; the format is versioned |
| Evidence package format | Not in v3.5.0 (historical packages built later) | ADR 0002 on main | AWS packages follow the released format, plus AWS facts | v0.5.0 | No |
| Quality history | Snapshots and CI artifacts | Archive branch (8.0): on main | Stays in GitHub; AWS runs emit snapshots | v0.5.0 | No |
| HAPI FHIR | v8.12.0-2, embedded H2, republished in full | HAPI at scale and H2 vs PostgreSQL (9.0): planned | One ECS task, H2 kept | v0.6.0 | Possibly: a HAPI database would add an RDS instance (a module input, not a redesign) |
| Bulk Export jobs | In memory, deleted on restart | Persistent jobs (9.1): planned | Task-local; documented as lost on task stop | v0.6.0 | Possibly: persistence may need storage the task mounts |
| Consent and revocation | Group-level revocation | Individual revocation (9.2): planned | No AWS-specific behavior | v0.6.0 | No |
| API load testing | None | k6 benchmark (9.3): planned | Load task inside the VPC | v0.6.0 (method), v0.8.0 (run) | No |
| PAS notifications | Outbox in the legacy DB, backoff | State machine (9.5): planned | Outbox on RDS | v0.6.0 | No |
| SMART authorization server | Project server; key and tokens in memory; no TLS | Comparative ADR and changes (10.1): planned | Not redesigned here; follows the upstream ADR | v0.7.0 | Possibly: a persistent key (Secrets Manager or KMS) or a separate identity service |
| Conformance suites | HL7 validator + tx.fhir.org | Inferno spike (10.3): planned | Egress to tx.fhir.org | v0.7.0 | No |
| Orchestration | Airflow 3 DAGs (30-minute refresh, manual full refresh, 5-minute slot monitor) | — | Step Functions + EventBridge Scheduler, same tasks and retries (ADR 0003) | v0.3.0 | No |
| CI | GitHub Actions `ubuntu-24.04` | Scale workflow inputs on main | This repository's own workflows | v0.4.0 | No |

## Known upstream limitations carried over

These are upstream properties, documented upstream, that the AWS port inherits and does not fix
(fixing them would duplicate upstream work or change semantics):

- The SMART server keeps its signing key, codes and refresh tokens in memory, has no revocation,
  introspection or TLS; the member login is simulated.
- Bulk Export jobs live in memory; a gateway restart loses running and finished jobs.
- HAPI runs on embedded H2 and is republished in full on every publish.
- The identity quality gates fail at 10x and 30x in v3.5.0 (by design, recorded as results).
- The NDC directory is not pinned upstream; tx.fhir.org can change its answers without a code change.
- The legacy image uses the moving `postgres:16` tag and an unpinned wal2json package.
- `$bulk-member-match` answers synchronously; no X12 278; one service per PAS request.
- One DuckLake catalog commit conflict was observed upstream in four local 1x runs (cause not established).
