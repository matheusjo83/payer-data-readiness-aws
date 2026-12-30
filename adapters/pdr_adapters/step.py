"""`pdr-step <step> [NAME=value ...]`: the workload contract's entry point (docs/06, section 1).

A step is an upstream `make` target of the pinned release, or a task of upstream's Airflow DAGs
(the same command the DAG runs), run unchanged in PDR_UPSTREAM_DIR with the `docker` shim first on
PATH. Writes results/<step>.json and returns the contract's exit codes: 0 success, 1 failure,
2 configuration error, 3 precondition not met (including the dbt build lock held elsewhere),
124 timeout.

  PDR_UPSTREAM_DIR   the prepared upstream copy (tools/upstream/prepare.sh), default: current dir
  PDR_RESULTS_DIR    where results go (default: results/ in the current directory)
  PDR_WORK_DIR       a writable working copy of PDR_UPSTREAM_DIR, made before the step and run in
                     (AWS: the task's root filesystem is read-only and upstream writes into its own
                     tree, 0.8-76 and 0.8-83); mount points inside are linked, never copied
  PDR_STEP_TIMEOUT   seconds before the step is stopped (default: none)
  PDR_PLATFORM       local (reference run) or aws (see docker_shim)
  PDR_LOG_FORMAT     plain (default) or json: every output line as a JSON object on stdout
  PDR_DBT_LOCK       on (default) or off: the advisory lock of steps that run dbt build (lock.py)
  PDR_INPUTS         staged inputs (directory or s3:// prefix) placed before the step (inputs.py)
  PDR_SMART_KEYS     files (default: upstream's own key files) or volume (AWS, A-58: the client
                     keys are on the task volume the init container wrote, read-only; fhir-publish
                     then does not remake fhir-clients, whose keys live in Secrets Manager)
  PDR_SMART_SECRETS  JSON secret name -> ARN (the writer family): after fhir-clients, its keys are
                     stored in their secrets (smart_keys.py)
  PDR_LOCK_CHECK_SECONDS  how often the dbt lock's connection is checked while the step runs (default 5)

A step that writes a lakehouse on object storage is checked against the catalog before and after
(lakehouse_check.py): it fails if the catalog points at files that are not there.
  <PREFIX>HOST ...   DSN parts when LEGACY_PG_DSN / LAKEHOUSE_CATALOG are not given (environment.py)
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from . import artifacts, environment, inputs, lakehouse_check, memory, reset, sampling, smart_keys
from .common import CONFIG_ERROR, FAILURE, OK, PRECONDITION, TIMEOUT, ConfigError
from .lock import DbtBuildLock, LockBusy

BIN = Path(__file__).resolve().parents[1] / "bin"

# Batch targets of the upstream Makefile (v3.5.0, and v3.6.0's below). Not steps: the targets that start or stop
# services (up, down, reset, fhir-up, dashboard-up, airflow-*), the continuous `cdc` loop and the
# interactive `docs` server; on AWS those are the platform's job.
STEPS = {
    "seed", "pbm", "synthea", "ingest", "slot-check", "slot-drill", "changes", "cdc-check",
    "cdc-reconcile", "views", "conformance", "dbt", "review", "coverage",
    "fhir-validate", "fhir-validate-carin", "fhir-validate-pdex", "fhir-validate-provider",
    "fhir-validate-p2p", "fhir-validate-prior-auth", "fhir-validate-all",
    "fhir-clients", "fhir-publish", "fhir-api-check", "fhir-security-check",
    "fhir-prior-auth-check", "pa-review", "fhir-provider-api-check",
    "dq-snapshot", "dq-history", "dq-check", "scale", "scale-check", "docs-static",
    # v3.6.0: evidence packages (8.1), the repeatable change batch, the terminology check against
    # an earlier version (8.2), the validation's self-test. Not steps: the public-names targets
    # (out of this cycle, D-51) and the quality history archive's (it stays in GitHub).
    "evidence-verify", "evidence-test", "change-batch-test", "terminology-equivalence", "fhir-validate-test",
    # v3.7.0: the failure checks (9.4; their docker calls go through the shim, A-48). Not steps here:
    # fhir-perf (9.3, k6 in a container of its own: the C3 load task, run later, A-50) and scale-api
    # (9.0, HAPI at 10x and 30x: not run on this platform, H2 at 1x only, A-49).
    "fhir-failure-check",
    # v3.8.0 and v3.9.0 (A-62, D-68): the traceability matrix (10.5) and the incremental publish's
    # check (11.2), both in upstream's CI. Not steps: fhir-reset and fhir-auth-rotate (service
    # operations: the rotation runs inside fhir-security-check, a one-off task on AWS, A-57),
    # fhir-revocation-bench (recreates a gateway; a benchmark) and the Inferno, Keycloak and DuckLake
    # spikes (A-61).
    "traceability", "fhir-publish-check",
    # v3.10.0 (Phase 12, D-110): the audit of what each HAPI serves (12.2), the check of the reference
    # contract against the HL7 packages (12.1) and their offline fixtures, all in upstream's CI. Not
    # steps: the controlled defects (fhir/reference_regression.py, 12.3) and the FHIR publication at
    # scale (scripts/fhir_scale.py, 12.4), which upstream runs on one machine only, outside its CI.
    "fhir-reference-audit", "fhir-reference-profiles", "fhir-reference-test", "fhir-reference-audit-test",
    "fhir-reference-regression-test", "fhir-reference-history-test",
}

# A-58 (D-68): with PDR_SMART_KEYS=volume, these prerequisites are not remade: the keys they would
# write come from Secrets Manager through the task's init container (infra/smart-keys.json).
SMART_PREREQUISITES = {"fhir-publish": ["fhir-clients"]}
# Tasks of upstream's Airflow DAGs (airflow/dags/payer_lakehouse.py, v3.5.0) that are not make
# targets, with the DAG's own commands; run by the Step Functions definitions (ADR 0003).
TASKS = {
    "cdc-sync": '"$PDR_PY" ingestion/cdc_legacy.py sync',
    # Not in a DAG: upstream's own command for a new initial load, the recovery when change tables lost files (0.8-111).
    "cdc-snapshot": '"$PDR_PY" ingestion/cdc_legacy.py snapshot',
    "load-fhir": '"$PDR_PY" ingestion/load_fhir.py',
    "load-pbm": '"$PDR_PY" ingestion/load_pbm.py',
    "load-terminology": '"$PDR_PY" ingestion/load_terminology.py',
    "views-check": '"$PDR_PY" fhir/build_views.py --check',
    "dbt-build": 'cd dbt && "$PDR_DBT" build --profiles-dir .',
    "dbt-coverage": 'cd dbt && "$PDR_DBT" docs generate --profiles-dir . && cd .. && "$PDR_PY" scripts/dbt_coverage.py',
}
STEPS = STEPS | set(TASKS)
# Steps that run `dbt build` (directly or through upstream scripts): one at a time (ADR 0003).
LOCKED = {"dbt-build", "dbt", "cdc-check", "review", "dq-snapshot", "dq-history", "scale",
          "fhir-prior-auth-check"}
# Make variables a step accepts as arguments.
STEP_VARIABLES = {"scale": {"SCALE"}, "dq-snapshot": {"DQ_SCENARIO"}, "traceability": {"RUN_ID"},
                  "fhir-reference-audit": {"FHIR_AUDIT_DIR"}}
# Steps that need a platform adapter not built yet on a given platform.
UNAVAILABLE: dict[tuple[str, str], str] = {}
ADAPTERS = BIN.parent


def uses_slot_drill_adapter(step: str, plat: str) -> bool:
    """Upstream's drill needs a superuser (pg_switch_wal, CHECKPOINT): the adapter drill (D-28)
    replaces it on aws, and anywhere with PDR_SLOT_DRILL=adapter (for the local comparison)."""
    return step == "slot-drill" and (plat == "aws" or os.environ.get("PDR_SLOT_DRILL") == "adapter")


def precondition(step: str, upstream: Path) -> str | None:
    """A reason the step cannot start, or None. Only preconditions upstream documents."""
    if step == "scale":
        fhir = upstream / "data" / "synthea" / "fhir"
        if not fhir.is_dir() or not any(fhir.iterdir()):
            return "scale runs after synthea (data/synthea/fhir is empty)"
    return None


def parse_args(step: str, args: list[str]) -> list[str]:
    allowed = STEP_VARIABLES.get(step, set())
    out = []
    for a in args:
        m = re.fullmatch(r"([A-Z_]+)=([\w .,:/-]*)", a)
        if not m or m.group(1) not in allowed:
            raise ValueError(f"argument {a!r} not accepted by step {step} (accepted: {sorted(allowed) or 'none'})")
        out.append(a)
    return out


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith(("model name", "cpu model")):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def stream(pipe, name: str, step: str, out) -> None:
    """Copy a child's output line by line as JSON objects (PDR_LOG_FORMAT=json)."""
    for raw in iter(pipe.readline, b""):
        line = raw.decode("utf-8", "replace").rstrip("\n")
        out.write(json.dumps({"time": now(), "step": step, "stream": name, "message": line}) + "\n")
        out.flush()
    pipe.close()


def cgroup_memory_peak_mb() -> float | None:
    try:
        return round(int(Path("/sys/fs/cgroup/memory.peak").read_text()) / 1024 ** 2, 1)
    except (OSError, ValueError):
        return None


def upstream_identity(upstream: Path) -> dict:
    def read(name):
        p = upstream / name
        return p.read_text().split() if p.is_file() else []
    ident = read("UPSTREAM")
    patches = read("PATCHES")
    return {"tag": ident[0] if ident else None, "commit": ident[1] if len(ident) > 1 else None,
            "patches": [{"sha256": patches[i], "name": patches[i + 1]} for i in range(0, len(patches) - 1, 2)]}


DEFAULT_SCALE = "1 10 30"  # upstream Makefile: SCALE ?= 1 10 30


def platform_facts(step: str, make_vars: list[str], facts_file: Path) -> dict | None:
    """Facts the shim recorded during the step. For `scale`, the i-th lakehouse measurement
    belongs to the i-th factor (upstream measures once per factor, in order); if the counts
    differ, the list is kept unpaired and the mismatch is stated."""
    if not facts_file.is_file():
        return None
    facts = [json.loads(line) for line in facts_file.read_text().splitlines() if line.strip()]
    storage = [f for f in facts if f.get("fact") == "lakehouse_object_storage"]
    out: dict = {"facts": facts}
    if step == "scale" and storage:
        scale = next((v.split("=", 1)[1] for v in make_vars if v.startswith("SCALE=")), DEFAULT_SCALE)
        scenarios = [f"{factor}x" for factor in scale.split()]
        if len(scenarios) == len(storage):
            out["lakehouse_object_storage"] = dict(zip(scenarios, storage))
        else:
            out["unpaired"] = f"{len(storage)} measurement(s) for scenarios {scenarios}"
    return out


def scale_memory(upstream: Path, make_vars: list[str]) -> dict:
    """D-49: the process peak, the container's effective limit and DuckDB's memory_limit, apart,
    read inside the task (the cgroup, the ECS task metadata endpoint when ECS sets it)."""
    factor = next((v.split("=", 1)[1] for v in make_vars if v.startswith("SCALE=")), "1").split()[0]
    bench = upstream / "data" / "scale" / f"{factor}x" / "benchmark.json"
    try:
        doc = json.loads(bench.read_text())
    except (OSError, ValueError) as exc:
        return {"error": f"no benchmark.json for {factor}x: {exc.__class__.__name__}"}
    return memory.facts(doc, ecs=memory.ecs_limits(os.environ))


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


WORK_MARK = ".pdr-working-copy"


def working_copy(src: Path, dest: Path, is_mount=os.path.ismount) -> list[str]:
    """Copy the upstream tree to `dest` and return the mount points linked instead of copied (the
    SMART key volumes: their files are never duplicated). An empty mount point is not linked: the
    writer family declares no key volume, so whatever the platform mounts there (the image's VOLUME,
    perhaps owned by root) is not used and the new keys stay in the working copy. `dest` must be absent or an earlier
    working copy (it then is replaced): any other existing directory is refused, never removed."""
    src, dest = src.resolve(), dest.resolve()
    if dest == src or src in dest.parents or dest in src.parents:
        raise ConfigError(f"PDR_WORK_DIR {dest} overlaps PDR_UPSTREAM_DIR {src}")
    if dest.exists() or dest.is_symlink():
        if not (dest.is_dir() and not dest.is_symlink() and (dest / WORK_MARK).is_file()):
            raise ConfigError(f"PDR_WORK_DIR {dest} exists and is not a working copy; not replaced")
        shutil.rmtree(dest)
    linked: list[str] = []

    def skip_mounts(directory: str, names: list[str]) -> set[str]:
        skipped = {n for n in names if is_mount(os.path.join(directory, n)) and os.listdir(os.path.join(directory, n))}
        linked.extend(os.path.join(directory, n) for n in sorted(skipped))
        return skipped

    shutil.copytree(src, dest, symlinks=True, ignore=skip_mounts)
    # The copy keeps the source's modes; a read-only source would give a read-only copy.
    for root, dirs, files in os.walk(dest):
        for name in (*dirs, *files):
            path = os.path.join(root, name)
            if not os.path.islink(path):
                os.chmod(path, os.lstat(path).st_mode | 0o200)
    os.chmod(dest, os.lstat(dest).st_mode | 0o200)
    for path in linked:
        os.symlink(path, dest / Path(path).relative_to(src))
    (dest / WORK_MARK).write_text(f"copy of {src}\n")
    return [Path(p).relative_to(src).as_posix() for p in linked]


def write_result(results: Path, step: str, record: dict) -> None:
    results.mkdir(parents=True, exist_ok=True)
    (results / f"{step}.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


LOOPBACK_ENDPOINT = re.compile(r"127\.0\.0\.1:\d{1,5}", re.ASCII)  # the address: a name could resolve elsewhere
EMULATOR_KEY = "test"  # the placeholder of tools/equivalence/bootstrap.sh; no AWS key looks like it
# Any of these means real credentials can be there: a task on ECS, a web identity, a profile, a session.
REAL_CREDENTIALS = ("AWS_CONTAINER_CREDENTIALS_", "ECS_CONTAINER_METADATA_URI", "AWS_EXECUTION_ENV",
                    "AWS_WEB_IDENTITY_TOKEN_FILE", "AWS_ROLE_ARN", "AWS_PROFILE", "AWS_DEFAULT_PROFILE",
                    "AWS_SHARED_CREDENTIALS_FILE", "AWS_CONFIG_FILE", "AWS_SESSION_TOKEN", "AWS_SECURITY_TOKEN")


def loopback_emulator(env) -> bool:
    """The equivalence matrix: the aws paths against an emulator on this machine. True only if the
    endpoint is loopback, both keys are the placeholder and nothing announces real credentials, so
    no secret exists to be sent and nothing leaves the machine. Never true in an ECS task."""
    return bool(LOOPBACK_ENDPOINT.fullmatch(env.get("LAKEHOUSE_S3_ENDPOINT", ""))) \
        and env.get("AWS_ACCESS_KEY_ID") == EMULATOR_KEY and env.get("AWS_SECRET_ACCESS_KEY") == EMULATOR_KEY \
        and not any(v and k.upper().startswith(REAL_CREDENTIALS) for k, v in env.items())


def plain_http_settings(plat: str, env) -> str:
    """On AWS, refuse the emulator settings: they send the S3 credentials over plain HTTP
    (patches 0001 and 0002, storage.s3_client). Returns the reason, or "" when none is set.
    The one exception is `loopback_emulator`."""
    if plat != "aws":
        return ""
    overrides = sorted(k for k, v in env.items() if k.upper().startswith("AWS_ENDPOINT_URL") and v)
    if overrides:
        return f"{', '.join(overrides)}: a custom AWS endpoint (plain HTTP possible); never set on aws"
    if loopback_emulator(env):
        return ""
    if env.get("LAKEHOUSE_S3_ENDPOINT"):
        return "LAKEHOUSE_S3_ENDPOINT is for a local emulator (plain HTTP); never set on aws"
    if env.get("DBT_TARGET") == "s3_emulator":
        return "DBT_TARGET=s3_emulator uses plain HTTP; on aws the target is s3"
    return ""


def run(step: str, args: list[str]) -> int:
    upstream = Path(os.environ.get("PDR_UPSTREAM_DIR", ".")).resolve()
    results = Path(os.environ.get("PDR_RESULTS_DIR", "results")).resolve()
    plat = os.environ.get("PDR_PLATFORM", "local")
    record = {"schema_version": 1, "step": step, "args": args, "platform": plat,
              "upstream": upstream_identity(upstream), "started_at": now()}

    def finish(code: int, **extra) -> int:
        record.update(exit_code=code, ended_at=now(), **extra)
        if step in STEPS:  # never a file named after an unchecked argument
            try:
                write_result(results, step, record)
            except OSError as exc:  # 0.8-83: e.g. a volume the step user cannot write
                code = code if code != OK else CONFIG_ERROR
                extra = {**extra, "error": f"{extra['error'] + '; ' if 'error' in extra else ''}result not written: {exc}"}
        print(json.dumps({"pdr_step": step, "exit_code": code, **{k: v for k, v in extra.items()
                                                                     if k != "error"}}, sort_keys=True))
        if "error" in extra:
            print(f"pdr-step {step}: {extra['error']}", file=sys.stderr)
        return code

    if step not in STEPS:
        return finish(CONFIG_ERROR, error=f"unknown step (known: {', '.join(sorted(STEPS))})")
    try:
        make_vars = parse_args(step, args)
    except ValueError as exc:
        return finish(CONFIG_ERROR, error=str(exc))
    if not (upstream / "Makefile").is_file():
        return finish(CONFIG_ERROR, error=f"no upstream Makefile in {upstream} (PDR_UPSTREAM_DIR)")
    work = os.environ.get("PDR_WORK_DIR")
    if work:
        try:
            record["working_copy"] = {"linked": working_copy(upstream, Path(work))}
        except (ConfigError, OSError) as exc:
            return finish(CONFIG_ERROR, error=f"working copy not made: {exc}")
        upstream = Path(work).resolve()
    insecure = plain_http_settings(plat, os.environ)
    if insecure:
        return finish(CONFIG_ERROR, error=insecure)
    no_inputs = inputs.required(step, plat)
    if no_inputs:
        return finish(CONFIG_ERROR, error=no_inputs)
    if (plat, step) in UNAVAILABLE:
        return finish(CONFIG_ERROR, error=f"not available on {plat}: {UNAVAILABLE[(plat, step)]}")
    # B2 (D-89): what an earlier task generated, restored and checked before this step.
    try:
        artifact_location = artifacts.location()
        restored = artifacts.restore(step, upstream, artifact_location)
    except artifacts.MissingArtifact as exc:
        return finish(PRECONDITION, error=str(exc))
    except ConfigError as exc:
        return finish(CONFIG_ERROR, error=str(exc))
    except Exception as exc:  # noqa: BLE001 - the storage service's message is not echoed (it may name resources)
        return finish(FAILURE, error=f"artifacts not restored: {type(exc).__name__}")
    if restored:
        record["artifacts_restored"] = restored
    reason = precondition(step, upstream)
    if reason:
        return finish(PRECONDITION, error=reason)
    try:
        placed = inputs.materialize(step, upstream)
    except inputs.MissingInput as exc:
        return finish(PRECONDITION, error=str(exc))
    except ConfigError as exc:
        return finish(CONFIG_ERROR, error=str(exc))
    except Exception as exc:  # noqa: BLE001 - the storage service's message is not echoed (it may name resources)
        return finish(FAILURE, error=f"inputs not placed: {type(exc).__name__}")
    if placed:
        record["inputs_placed"] = placed
    timeout = os.environ.get("PDR_STEP_TIMEOUT")
    try:
        timeout_s = float(timeout) if timeout else None
    except ValueError:
        return finish(CONFIG_ERROR, error=f"PDR_STEP_TIMEOUT={timeout!r} is not a number")

    env = dict(os.environ)
    try:
        built = environment.build_dsns(env)
    except KeyError as exc:
        return finish(CONFIG_ERROR, error=f"incomplete database settings: {exc}")
    except ValueError as exc:
        return finish(CONFIG_ERROR, error=f"database settings: {exc}")
    if built:
        record["dsn_from_parts"] = built
    if plat == "aws" and step == "seed":
        # B2: an RDS database starts empty; upstream's init scripts create the legacy schema, as
        # the database container does locally on first start (reset.ensure_legacy_schema).
        if not env.get("LEGACY_PG_DSN"):
            return finish(CONFIG_ERROR, error="seed on aws needs the legacy database settings")
        try:
            reset.wait_ready(env["LEGACY_PG_DSN"])
            record["legacy_schema_created"] = reset.ensure_legacy_schema(env["LEGACY_PG_DSN"])
        except (reset.ResetError, ConfigError) as exc:
            return finish(FAILURE, error=f"legacy schema: {exc}")
    env["PATH"] = f"{BIN}{os.pathsep}{env.get('PATH', '')}"
    env["PDR_UPSTREAM_DIR"] = str(upstream)
    # Upstream's evidence packages (v3.6.0, scripts/evidence.py) take the commit from git; the
    # patched build copy is a `git archive` export, so its pinned identity is passed instead.
    ident = upstream_identity(upstream)
    if ident["commit"]:
        env.setdefault("DQ_COMMIT", ident["commit"])
        env.setdefault("EVIDENCE_PIPELINE_COMMIT", ident["commit"])
    if ident["tag"]:
        env.setdefault("DQ_RELEASE", ident["tag"])
    env.setdefault("PDR_DOCKER_LOG", str(results / f"{step}.docker-calls.jsonl"))
    facts_file = Path(env.setdefault("PDR_PLATFORM_FACTS", str(results / f"{step}.platform-facts.jsonl")))
    results.mkdir(parents=True, exist_ok=True)
    facts_file.unlink(missing_ok=True)
    python = os.environ.get("PDR_PYTHON", sys.executable)
    dbt = Path(python).parent / "dbt"
    env["PDR_PY"], env["PDR_DBT"] = python, str(dbt) if dbt.exists() else "dbt"
    smart = os.environ.get("PDR_SMART_KEYS", "files")
    if smart not in ("files", "volume"):
        return finish(CONFIG_ERROR, error=f"PDR_SMART_KEYS={smart!r}: files or volume")
    old_targets = [a for t in SMART_PREREQUISITES.get(step, []) if smart == "volume" for a in ("-o", t)]
    cmd = ["make", "--no-print-directory", "-C", str(upstream), *old_targets, step, f"PY={python}", *make_vars]
    if step == "fhir-clients" and smart == "volume" and not os.environ.get("PDR_SMART_SECRETS"):
        return finish(CONFIG_ERROR, error="PDR_SMART_KEYS=volume needs PDR_SMART_SECRETS for fhir-clients "
                                          "(the keys would be lost with the task)")
    if step == "fhir-clients" and os.environ.get("PDR_SMART_SECRETS"):
        finish = store_keys_after(finish, upstream / "data" / "fhir_auth")
    if step in artifacts.PRODUCES and artifact_location:
        finish = publish_after(finish, step, upstream, artifact_location, ident["commit"] or "")
    if step in TASKS:
        cmd = ["sh", "-c", TASKS[step]]
    if uses_slot_drill_adapter(step, plat):
        cmd = [python, "-m", "pdr_adapters.slot_drill"]
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ADAPTERS), env.get("PYTHONPATH")]))
        record["variant"] = "adapter (D-28)"

    lock = None
    if step in LOCKED and os.environ.get("PDR_DBT_LOCK", "on") != "off":
        try:
            lock = DbtBuildLock(env.get("LAKEHOUSE_CATALOG")).__enter__()
        except LockBusy as exc:
            return finish(PRECONDITION, error=str(exc))
        except ConfigError as exc:
            return finish(CONFIG_ERROR, error=str(exc))
        record["dbt_lock_waited_seconds"] = lock.waited
    try:
        if lakehouse_check.applies(step, env):
            before = lakehouse_check.checked(env)
            refused = lakehouse_check.refusal(step, before)
            if refused:
                return finish(FAILURE, error=refused, lakehouse={"before": before})
            finish = check_lakehouse_after(finish, before, env)
        return execute(step, cmd, env, upstream, timeout_s, make_vars, facts_file, plat, finish, lock)
    finally:
        if lock:
            lock.__exit__(None, None, None)


def check_lakehouse_after(finish, before: dict, env):
    """0.8-111: whatever the step's own exit code, its record says what the catalog and the bucket agree on."""
    def wrapped(code: int, **extra) -> int:
        extra["lakehouse"], why = lakehouse_check.verdict(before, lakehouse_check.checked(env))
        if why:
            extra["error"] = f"{extra['error']}; {why}" if "error" in extra else why
        return finish(FAILURE if why and code == OK else code, **extra)
    return wrapped


def publish_after(finish, step: str, upstream: Path, location: str, commit: str):
    """B2: after a successful producing step, its files and manifest to the deployment's artifacts."""
    def wrapped(code: int, **extra) -> int:
        if code != OK:
            return finish(code, **extra)
        try:
            extra["artifacts_published"] = artifacts.publish(step, upstream, location, commit)
        except ConfigError as exc:
            return finish(FAILURE, error=f"artifacts not published: {exc}", **extra)
        except Exception as exc:  # noqa: BLE001 - the storage service's message is not echoed
            return finish(FAILURE, error=f"artifacts not published: {type(exc).__name__}", **extra)
        return finish(code, **extra)
    return wrapped


def store_keys_after(finish, root: Path):
    """The writer's post-step (A-58): after a successful fhir-clients, its keys into their secrets."""
    def wrapped(code: int, **extra) -> int:
        if code != OK:
            return finish(code, **extra)
        try:
            arns = json.loads(os.environ["PDR_SMART_SECRETS"])
            extra["smart_keys"] = smart_keys.store(root, arns)
        except (ValueError, smart_keys.key_init.KeyError_) as exc:
            return finish(FAILURE, error=f"keys not stored: {exc}", **extra)
        except Exception as exc:  # noqa: BLE001 - the service's message is not echoed (it may name resources)
            return finish(FAILURE, error=f"keys not stored: {type(exc).__name__}", **extra)
        return finish(code, **extra)
    return wrapped


def execute(step, cmd, env, upstream, timeout_s, make_vars, facts_file, plat, finish, lock=None) -> int:
    json_logs = os.environ.get("PDR_LOG_FORMAT", "plain") == "json"
    sampler = sampling.CgroupSampler().start() if sampling.available() else None
    start = time.monotonic()
    pipes = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE} if json_logs else {}
    proc = subprocess.Popen(cmd, env=env, cwd=upstream, start_new_session=True, **pipes)
    readers = [threading.Thread(target=stream, args=(getattr(proc, n), n, step, sys.stdout), daemon=True)
               for n in ("stdout", "stderr")] if json_logs else []
    for r in readers:
        r.start()
    timed_out, unlocked, ended = threading.Event(), threading.Event(), threading.Event()

    def stop(why=timed_out):
        why.set()
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            time.sleep(10)
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    timer = threading.Timer(timeout_s, stop) if timeout_s else None
    if timer:
        timer.daemon = True
        timer.start()

    def watch():
        """Another build may start the moment the lock is gone: this one stops (0.8-111)."""
        while not ended.wait(float(os.environ.get("PDR_LOCK_CHECK_SECONDS", "5"))):
            if lock.lost():
                stop(unlocked)
                return

    watcher = threading.Thread(target=watch, daemon=True) if lock else None
    if watcher:
        watcher.start()
    _, status, usage = os.wait4(proc.pid, 0)
    ended.set()
    if watcher:
        watcher.join(timeout=30)
        if lock.lost():  # also in the last seconds, between two checks
            unlocked.set()
    if timer:
        timer.cancel()
    for r in readers:
        r.join(timeout=30)
    upstream_code = os.waitstatus_to_exitcode(status)
    measured = {"seconds": round(time.monotonic() - start, 2), "upstream_exit_code": upstream_code,
                "peak_rss_mb": round(usage.ru_maxrss / 1024, 1),
                "cgroup_memory_peak_mb": cgroup_memory_peak_mb(),
                "cpu_model": cpu_model(), "cpu_count": os.cpu_count(), "architecture": platform.machine()}
    # Same names as upstream's per-container sample (peak_mem_mb, mean_cpu_pct), for the task.
    measured["cgroup"] = sampler.stop() if sampler else {"samples": 0, "reason": "no container cgroup"}
    facts = platform_facts(step, make_vars, facts_file) or {}
    facts["platform"] = environment.platform_facts(cpu_model())
    measured["platform_facts"] = {plat: facts}
    if step == "scale" and upstream_code == 0:
        measured["memory"] = scale_memory(upstream, make_vars)
    if unlocked.is_set():
        return finish(FAILURE, error="stopped: the connection that holds the dbt build lock was lost", **measured)
    if timed_out.is_set():
        return finish(TIMEOUT, error=f"stopped after {timeout_s:g} s", **measured)
    return finish(OK if upstream_code == 0 else FAILURE, **measured)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return OK if argv else CONFIG_ERROR
    return run(argv[0], argv[1:])


if __name__ == "__main__":
    sys.exit(main())
