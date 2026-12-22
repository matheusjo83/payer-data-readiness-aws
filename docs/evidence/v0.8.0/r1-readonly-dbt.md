# R-1: the C1 workload under a read-only root, locally

> **Superseded 2026-12-22** by the [contract run](c1-contract-review.md): this run was given its inputs and `PDR_INPUTS` by hand,
> which the deployed task never had, and it did not run the SMART key writer.

Recorded 2026-12-22. Authorized by the owner on 2026-12-21. Local only: an internal Docker network with no route out,
no AWS endpoint and no credential. The figures are **measured** on one workstation (x86_64, 20 CPUs). Equivalence stays
**NOT SHOWN EQUIVALENT**.

## Setup: the ECS task contract (`infra/terraform/modules/ecs`, `roots/campaign`)

| Contract | R-1 |
|---|---|
| Image | `pdr-pipeline:local` built by `images/build.sh` from this branch (the perl-free image of [0.8-81](perl-0.8-81-resolution.md)); image ID `sha256:8272b036…eb495` |
| Root filesystem read-only, user 10001, not privileged | `--read-only --user 10001 --security-opt no-new-privileges` |
| `/scratch`, the only writable volume, `TMPDIR=/scratch` | the image's declared volume, owned by 10001, mode 0700, a fresh one per step |
| One task per step | one new container per step, in the order of `prepare` and `lakehouse-full-refresh` |
| `PDR_PLATFORM=aws`, DSNs from their parts | the same; the docker shim's `psql` path against PostgreSQL |
| Legacy RDS (logical decoding), catalog RDS | the perl-free `pdr-legacy-db` image with upstream's settings and init SQL; `postgres:16` by digest |
| S3: `PDR_ARTIFACTS`, `LAKEHOUSE_DATA_PATH` | a dedicated volume `/lake` standing in for the bucket. `PDR_PLATFORM=aws` refuses any S3 emulator (plain HTTP, by design), and both settings accept a local path |
| `DBT_TARGET=s3` (credential chain) | the same target. DuckDB validates the secret by finding credentials, which the task role gives on ECS; placeholders here, and nothing can be reached |
| Task size 4 vCPU, 16 GB | 4 CPUs, 12 GB (the workstation has 15.6 GB) |
| Inputs (`PDR_INPUTS`, S3 on AWS) | the staged inputs, mounted read-only |

Differences from ECS: the `/lake` volume instead of S3, TLS off between the local databases, 12 GB instead of 16 GB.
S3 access itself was proven in AWS by rc.4 and D-101.

## Results

| Step | Exit | Seconds (step) | Peak memory MB |
|---|---|---|---|
| seed | 0 | 1.3 | 70 |
| pbm | 0 | 0.5 | 49 |
| synthea | 0 | 52.3 | 3,406 |
| cdc-sync | 0 | 2.1 | 163 |
| load-fhir | 0 | 4.2 | 1,268 |
| load-pbm | 0 | 0.7 | 123 |
| load-terminology | 0 | 2.6 | 820 |
| views-check | 0 | 0.2 | 29 |
| **dbt-build** | **0** | 30.9 | 2,652 |
| dbt-coverage | 0 | 8.2 | 291 |

- Whole run: 00:22:17 to 00:24:23 UTC (2 min 6 s with container start-up).
- **Writes**
  - Every file written is under `/scratch` (the working copy, `dbt/target`, `dbt/logs`, results) or `/lake`
    (artifacts 1.2 GB, lakehouse bronze, silver and gold).
  - `docker diff` of every step lists only `A /inputs` and `A /lake`, the mount points the engine creates for the
    two mounts. The steps changed nothing in the root filesystem.
- **Probe** in the same configuration: writing is refused in `/`, `/opt/upstream`, `/opt/upstream/dbt`,
  `/opt/adapters`, `/home/pdr`, `/tmp`, `/var/tmp`, `/usr/local/lib` and `/inputs`. `/scratch` is writable
  (owner `pdr`, mode 700).

## Defect found and fixed: DSNs from parts broke upstream's SQL (blocking for C1)

| | |
|---|---|
| Symptom | first run: `cdc-sync` failed with `Parser Error: syntax error` |
| Cause | `environment.build_dsns` quoted every value (`host='…'`). Upstream embeds both DSNs in DuckDB SQL string literals (`ATTACH 'ducklake:postgres:{CATALOG}'`, `ATTACH '{PG_DSN}'`, the dbt profile's attach path), and the first quote ends the literal. On ECS the DSNs are built from parts the same way, so C1's `lakehouse-full-refresh` would have failed. rc.3 and rc.4 stopped before it |
| Fix | values without quotes, a backslash escaped for libpq. A value that only a quoted form can carry (whitespace, a single quote) is refused as a configuration error without showing it. RDS master passwords allow neither |
| Tests | `DsnTest.test_r1_dsn_fits_in_upstreams_sql_literal` (DuckDB parses the built ATTACH; the old form fails to parse) and `test_r1_values_the_sql_literal_cannot_carry_are_refused_unshown`; required in `tools/checks/required/c1-run-budget.json` |

Earlier runs are kept as negative results:
- run 1: the DSN failure;
- run 2: the dbt secret without placeholder credentials, a local-only cause;
- two set-up attempts that never started a step (an S3 emulator on the gateway, then on a container: refused by
  `PDR_PLATFORM=aws`, correctly).

## Evidence

The owner-only folder `~/.pdr/evidence/v0.8.0-rc.5/r1/` holds:
- `package/`: sanitized (0 replacements needed), 47 files;
- `SHA256SUMS` (SHA-256 `a380a5f1eb47cf98650ed71f28c0d1dc7336615928071b728da236553d1209d8`);
- per step: the log, `docker diff`, the files written and the result record;
- the probe and the run log;
- the failed runs, kept beside the package.
