# Multicloud workload contract

Status: proposed (AWS v0.1.0); implemented by the adapters in v0.3.0. The contract is what an
AWS, Azure or GCP implementation must provide so the **same** images, datasets, workload
definitions, functional tests, quality gates and benchmark method run unchanged. No Azure or GCP
infrastructure is built in this project.

## 1. Workload units

A workload is a container image plus a step name. Steps mirror the upstream `make` targets of the
pinned release (`seed`, `pbm`, `synthea`, `ingest`, `slot-drill`, `dbt`, `cdc-check`,
`conformance`, `fhir-publish`, the API checks, `fhir-validate-all`, `scale`, …).

- **Invocation:** `pdr-step <step> [args]` (entry point in the image). Exit code 0 success,
  1 failure, 2 configuration error, 3 precondition not met, 124 timeout.
- **Result:** `results/<step>.json` with start and end time, exit code, peak memory, CPU model,
  and the step's own outputs, written to the evidence location.
- **Filesystem (0.8-76, 0.8-83):** the image is read-only at run time. Upstream writes into its own
  tree, so each step runs in a fresh working copy (`PDR_WORK_DIR`, `/scratch/upstream` on AWS)
  and writes its result under `/scratch/results`. Writable paths are declared volumes owned by the
  step user. Mounted key directories are linked into the copy, never copied. `HOME` stays read-only,
  so the HL7 validator steps need a fix before they run on AWS.
- **Idempotence:** each step either is idempotent upstream (publish by PUT, CDC peek/advance,
  incremental models) or declares that it must start from empty (the scale benchmark), in which
  case the orchestrator resets the environment first.

## 2. Interfaces

| Interface | Contract | AWS (this project) | Azure (future) | GCP (future) |
|---|---|---|---|---|
| Object storage | `LAKEHOUSE_DATA_PATH` URI (`file://`, `s3://`, `az://`, `gs://`) readable and writable by DuckDB; input and evidence locations as URIs | S3 + task role | Blob/ADLS Gen2 + managed identity | GCS + service account |
| Container execution | Run an image with a step, CPU, memory, ephemeral storage, timeout, environment; report exit code | ECS Fargate RunTask | Container Apps Jobs | Cloud Run Jobs |
| Orchestration | Ordered steps, retries per step, timeouts, a mutual exclusion for `dbt_build`, schedules (30 min, 5 min) | Step Functions + EventBridge Scheduler | Logic Apps or Durable Functions | Workflows + Cloud Scheduler |
| Database connectivity | Two PostgreSQL 16 endpoints: legacy (logical decoding with wal2json, `max_slot_wal_keep_size`), catalog; TLS; libpq DSNs in `LEGACY_PG_DSN`, `LAKEHOUSE_CATALOG` | RDS PostgreSQL | Azure Database for PostgreSQL Flexible Server | Cloud SQL for PostgreSQL |
| Secrets | Named secrets resolved into environment variables at start; never written to logs | Secrets Manager | Key Vault | Secret Manager |
| Observability | JSON logs on stdout; resource samples from cgroup v2; metrics in the result files | CloudWatch Logs | Azure Monitor | Cloud Logging |
| Benchmark collection | The upstream scale benchmark's steps and metrics, unchanged; platform facts added under `platform.*` | `platform.aws.*` | `platform.azure.*` | `platform.gcp.*` |
| Cost measurement | Price snapshot per provider and date; cost model lines; reconciliation by a campaign tag/label | Price List API, Cost Explorer | Retail Prices API, Cost Management | Cloud Billing Catalog, billing export |
| Infrastructure lifecycle | Preflight, deploy, run, export, destroy, audit, reconcile; resources labeled with project, experiment, deployment, expiry | Terraform + tags | Terraform + tags | Terraform + labels |

Whether each provider supports wal2json on its managed PostgreSQL is a property to verify for that
provider, not assumed from AWS.

## 3. Data contracts

- **Inputs:** the generators' seeds and reference date; Synthea's settings; code system files by
  SHA-256 (NDC by snapshot); all recorded in the evidence manifest.
- **Dataset identity:** the upstream fingerprints (per legacy table, per PBM file, per Synthea NDJSON
  file, per code system release). Two platforms ran the same data only if the fingerprints match.
- **Outputs compared across platforms:** dbt test results; gold tables by EXCEPT ALL both ways;
  quality snapshot metrics other than time, memory and CPU; FHIR validation summaries; API check
  results. A difference is a finding, never smoothed.
- **Lakehouse:** DuckLake (catalog in PostgreSQL, Parquet data) as in upstream; no other table
  format is part of the contract.

## 4. Platform facts recorded per run

Provider, region, availability zone, compute service and platform version, CPU model and count,
memory, architecture, Spot or On-Demand, database engine version and class, storage type, image
digests, infrastructure release and commit, upstream release and commit, and the price snapshot used.
