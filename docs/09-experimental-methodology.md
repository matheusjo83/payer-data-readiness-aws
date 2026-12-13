# Experimental methodology

Status: proposed (AWS v0.1.0). It extends the upstream method (upstream `docs/backlog.md`,
"Experimental method", and its scale benchmark) to a second platform without changing it.

## Principles

- **Same workload.** Upstream's seeds, datasets, thresholds, quality gates and evaluation methods,
  at the pinned release. Seed 42 is the calibration dataset; other seeds are evaluation datasets.
- **Measure before claiming.** Every performance or cost statement is labeled *measured*,
  *estimate*, *hypothesis*, *experimental target* or *inconclusive*.
- **Correctness first.** No optimization is accepted if any dbt test, EXCEPT ALL comparison,
  dataset fingerprint or quality gate result differs from the baseline, unless the difference is
  explained and approved.
- **Nothing is deleted.** Negative and inconclusive results stay; a rerun adds to the record.
- **Limits are reported, not hidden.** If the budget does not allow the planned repetitions, the
  report says so instead of quietly running fewer.

## Stages

| Stage | What it is | Release |
|---|---|---|
| Upstream reference | Upstream's own published figures for the pinned release (not rerun here) | v0.1.0 (cited) |
| Local equivalence | The AWS images run locally at 1x against the pinned upstream; outputs must match | v0.3.0 |
| Cloud smoke | 1x on AWS; functional only | v0.8.0 |
| Cloud baseline | 1x, 10x, 30x, three runs each, x86 On-Demand, RDS, S3 data path | v0.8.0 |
| Sidecar control | 1x, three runs, Postgres in the task (upstream topology) on Fargate | v0.8.0 |
| Task-storage control | 1x, three runs, Parquet on task storage | v0.8.0 |
| Optimization | One factor changed at a time against the cloud baseline: arm64; Spot | v0.9.0 |

## Measures

Per run: full and incremental ingestion time, CDC lag, records per second, CPU and peak memory
(cgroup v2), disk and network I/O, dbt time (per model from dbt's run results), identity
resolution time, candidate pairs, precision, recall and F1, false automatic links and merges,
quality gate results, FHIR validation results; for the API campaign: throughput, p50/p95/p99
latency, error rate, Bulk Export duration, recovery time; for every campaign: cost per workload,
per million records, per GB processed and per thousand API requests.

## Analysis

Medians with minimum and maximum over the runs of a scenario (n = 3), as upstream reports; no
significance claims from three runs. Every comparison names the facts that differ between the two
sides (CPU model, platform version, image digests). Cloud figures are compared with upstream
figures only as "within or outside the upstream spread", since the hardware differs.

## Evidence

The upstream evidence package format (manifest with the provenance of each fact, results,
sanitized logs, reproduction steps, limitations, SHA-256 sums) once released upstream (v0.5.0),
plus the platform facts of the [workload contract](06-workload-contract.md), the cost estimate and
reconciliation, the Terraform version and plan, and the residual audit. Each campaign has a unique
experiment ID.

**Experimental Evidence Framework (EEF, [ADR 0012](adr/0012-eef-adoption.md)).** The EEF is the
experimental standard shared with the GCP and Azure projects. It defines:
- the contract `pdr.cec/1.0`;
- the statuses;
- 13 lifecycle checkpoints;
- cost kinds;
- manifests;
- a conformance suite.

It is a component of the project's experimental architecture. The collectors and the
architecture stay specific to each cloud:
- **The AWS collectors:** the Evidence Collector (`tools/evidence/`), run inside the campaign
  stages with their existing permissions.
- **The adapter:** `eef/providers/aws/` writes the common document into every evidence package
  (`results/eef/`).
- **The kit:** the published kit, vendored unchanged (`eef.lock`, ADR 0013).
- **Conformance:** runs in CI.

Comparability between clouds comes from definitions, conditions and method, not from equivalent
service names. See [EEF on AWS](evidence/v0.8.0/eef-aws.md).
