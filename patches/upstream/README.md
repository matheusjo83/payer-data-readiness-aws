# Build-time patches to the pinned upstream (D-27, D-33)

The upstream repository is never modified. Its pinned release is copied into the build context and
these patches are applied to the copy by `tools/upstream/prepare.sh`, which refuses a patch that
does not apply cleanly. Target: zero patches. Each one is listed here and in the release notes,
and re-reviewed at every upstream upgrade.

| Patch | Files | What it changes | Why | Removed when |
|---|---|---|---|---|
| [0001](0001-lakehouse-object-storage-data-path.patch) | `ingestion/lakehouse.py` | A `LAKEHOUSE_DATA_PATH` with a URI scheme stays a string (no `resolve()`, no `mkdir`); loads `httpfs` and `aws`; creates a DuckDB S3 secret from the credential chain, or from explicit keys and `LAKEHOUSE_S3_ENDPOINT` for an emulator | Unpatched, an `s3://` path silently becomes a local directory named `s3:` and nothing reaches S3 (verified 2026-12-07) | Upstream releases an object-storage data path ([proposal](../../docs/upstream-proposals/object-storage-data-path.md)) |
| [0002](0002-dbt-profile-object-storage-targets.patch) | `dbt/profiles.yml` | Target chosen by `DBT_TARGET` (default `local`, unchanged); adds `s3` (credential chain) and `s3_emulator` targets with `httpfs`/`aws` and a secret, each with the same `settings` as upstream's `local` (v3.9.0: `ducklake_max_retry_count: 100`; A-56, D-68; checked by `tests/test_patches.py` and, as the value DuckDB runs with, `tests/integration/test_dbt_settings.py`) | dbt loads only `ducklake` and `postgres` and has no storage credentials | Same |

Patch `0001` was rebuilt for v3.10.0 (D-110): upstream added optional DuckDB connection limits
(`PDR_DUCKDB_*`) beside the patched lines. The lines the patch adds are the same as before; upstream's limits
stay. `previous/v3.9.0/` keeps the earlier form unchanged: the cross-version regression applies it to the
v3.9.0 pipeline (`tools/regression/overlay.py`). `prepare.sh` reads only this directory's own patches.

Local paths behave exactly as upstream: verified by running the patched files on a local path
(same tables, files under the local directory) alongside the S3 emulator.
