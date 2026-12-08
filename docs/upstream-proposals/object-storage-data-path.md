# Proposal to upstream: object-storage data path for the lakehouse

Status: **draft for the upstream owner** (D-33). Not filed: nothing in the upstream repository is
changed from this project without explicit approval.

## Problem

In v3.5.0 the lakehouse data path can only be a local directory:

- `ingestion/lakehouse.py` resolves `LAKEHOUSE_DATA_PATH` with `Path(...).resolve()` (an `s3://`
  URI becomes a local directory named `s3:`), creates it with `mkdir`, and loads only the
  `ducklake` and `postgres` extensions;
- `dbt/profiles.yml` loads the same two extensions and has no storage credentials;
- `scripts/scale_benchmark.py` measures Parquet size and resets the lakehouse on the local file
  system.

DuckLake itself supports object storage, so the lakehouse could run on S3, Azure Blob or GCS
without any change to the models, the CDC loader or the quality gates.

## Proposed change

1. Treat a `LAKEHOUSE_DATA_PATH` with a URI scheme (`s3://`, `az://`, `gs://`) as a string, skip
   `mkdir`, load `httpfs` (and `aws`/`azure` as needed) and create a DuckDB secret from the
   provider's default credential chain.
2. The same in `dbt/profiles.yml` (extensions and a secret), selected by an environment variable so
   the local target stays the default.
3. In the scale benchmark, measure size and reset through DuckDB's `glob`/file functions (or skip
   the size metric with a recorded reason) when the path is remote.

Behaviour on a local path stays exactly as today.

## Why upstream

The AWS reference implementation applies items 1 and 2 as a listed build-time patch
(`patches/upstream/`), which must be re-reviewed at every upstream upgrade. If upstream releases
this, the patch is dropped and the AWS, Azure and GCP implementations of the workload contract can
all use the same code.
