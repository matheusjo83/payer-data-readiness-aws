# ADR 0005 — DuckLake catalog on RDS; data path measured; Athena publication separate and later

Status: **accepted** (approved 2026-12-07, D-09 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.1.0 (designed), v0.3.0 (adapter)

## Context

Upstream v3.5.0 keeps the DuckLake catalog in its own Postgres 16 database, separate from the
legacy source on purpose, and its Parquet files on a local path. Every process attaches with
`LAKEHOUSE_CATALOG` and `LAKEHOUSE_DATA_PATH`. DuckLake metadata lives in its own catalog schema:
Athena, Glue and other engines cannot read DuckLake tables through it.

## Decision

- **Catalog:** a second RDS PostgreSQL 16 instance, not a second database on the legacy instance:
  WAL is per instance, so catalog writes would count against the replication slot's retained WAL
  and change the slot metrics and the slot drill.
- **Data path:** S3 (`s3://<lakehouse bucket>/<run id>/`) through DuckDB's httpfs/aws extensions with
  the task role (credential chain), extensions installed in the image. The benchmark also runs at 1x
  with the data path on task storage, so the cost of S3 I/O is measured, not assumed.
- **Interface unchanged:** the same two environment variables plus a DuckDB secret created at
  attach time (adapter in `ingestion/lakehouse.py`'s caller, not in the upstream file).
- **Athena:** not in the core design. If approved later, an explicit export step publishes
  selected gold tables as plain Parquet with a Glue table definition, independent of the DuckLake
  catalog and labelled as a derived copy.

## Consequences

Catalog commits cross the network (risk R-07: more commit conflicts or latency). Whether the DuckDB
credential chain reads the Fargate task role is verified in v0.3.0 against an emulator only as far
as an emulator can; on AWS in the smoke test (risk R-03).
