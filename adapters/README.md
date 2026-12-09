# Adapters (AWS v0.3.0)

Run the pinned upstream workload through the [workload contract](../docs/06-workload-contract.md)
without modifying it (D-27). Standard library only; `boto3` only to clear an `s3://` data path.

| Program | What it does |
|---|---|
| `bin/pdr-step <step> [NAME=value]` | Runs one upstream `make` target in `PDR_UPSTREAM_DIR` with the shim first on PATH; writes `results/<step>.json` (times, exit codes, peak RSS, cgroup peak, CPU model, upstream commit and patches); exit codes 0, 1, 2, 3, 124 |
| `bin/docker` | Stands in for the Docker CLI. `PDR_PLATFORM=local`: passes every call to the real CLI (reference run). `PDR_PLATFORM=aws`: implements only the calls upstream v3.5.0 makes (see the module docstring); anything else exits 2 |

`pdr-step` also runs the tasks of upstream's Airflow DAGs that are not make targets (`cdc-sync`,
`load-fhir`, `load-pbm`, `load-terminology`, `views-check`, `dbt-build`, `dbt-coverage`) with the
DAG's own commands; takes a PostgreSQL advisory lock on the catalog for every step that runs
`dbt build` (ADR 0003; exit 3 if another holds it past `PDR_LOCK_WAIT_SECONDS`, `lock.py`); builds
`LEGACY_PG_DSN` and `LAKEHOUSE_CATALOG` from separate values with TLS when they are not given
(the RDS-managed secret injected by ECS, `environment.py`); writes JSON log lines with
`PDR_LOG_FORMAT=json`; samples memory and CPU from cgroup v2 under upstream's names
(`peak_mem_mb`, `mean_cpu_pct`, `sampling.py`); records platform facts without any AWS API call
(the ECS task metadata endpoint, never ARNs).

Every shim call is logged to `PDR_DOCKER_LOG` (JSON lines, no passwords): `pdr-step` sets it to
`results/<step>.docker-calls.jsonl`, so each result shows how the step reached its host.

Environment on the aws platform: `LEGACY_PG_DSN`, `LAKEHOUSE_CATALOG` (databases named
`payer_legacy` and `lakehouse`, as upstream's SQL expects), `LAKEHOUSE_DATA_PATH`, optional
`LAKEHOUSE_S3_ENDPOINT` (emulator), `PDR_SERVICES_BACKEND=docker` to control service containers
through a local engine (no ECS backend before the smoke test, R-18).

The SMART client keys on AWS (A-58, D-69; [15 §10](../docs/15-upstream-v3.9.0-impact.md#10-the-smart-client-keys-on-aws-a-58-d-68-d-69)),
from `infra/smart-keys.json`: `pdr_adapters/key_init.py` is the init container of a task that
needs keys (it checks every key ECS injected into it, writes them read-only on task volumes and
exits; standard library and `cryptography`); `pdr_adapters/smart_keys.py` stores the writer's keys
after `fhir-clients` (`PDR_SMART_SECRETS`), and stages, promotes, registers and retires a key in a
planned rotation. With `PDR_SMART_KEYS=volume`, `pdr-step fhir-publish` does not remake
`fhir-clients` (its keys come from the task volume).

`pdr-step slot-drill` runs the adapter drill (`pdr_adapters/slot_drill.py`, D-28) instead of
upstream's on the aws platform, or anywhere with `PDR_SLOT_DRILL=adapter`.

On an `s3://` data path, the shim measures the prefix when upstream's `sizes()` asks the catalog's
size (upstream itself reads 0 MB there) and `pdr-step` records it under
`platform_facts.<platform>.lakehouse_object_storage`, per scale factor (`pdr_adapters/storage.py`).

With `PDR_INPUTS` (a staged input directory or `s3://` prefix, `tools/inputs/stage.py`), `pdr-step`
places the inputs a step needs into upstream's own cache paths after checking their SHA-256
(`inputs.py`), so upstream does not download.

Not yet here (v0.3.0 backlog): the ASL harness, the images.

Tests: `tests/test_docker_shim.py`, `tests/test_pdr_step.py` (unit, fake programs);
`tests/integration/test_shim_databases.py` (upstream's own functions against PostgreSQL and moto);
`tests/integration/test_slot_drill.py` (upstream's drill and the adapter on upstream's legacy image).
