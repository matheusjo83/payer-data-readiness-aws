"""`pdr-step <step> [NAME=value ...]`: the workload contract's entry point (docs/06, section 1).

A step is an upstream `make` target of the pinned release, run unchanged in PDR_UPSTREAM_DIR
with the `docker` shim first on PATH. Writes results/<step>.json and returns the contract's
exit codes: 0 success, 1 failure, 2 configuration error, 3 precondition not met, 124 timeout.

  PDR_UPSTREAM_DIR   the prepared upstream copy (tools/upstream/prepare.sh), default: current dir
  PDR_RESULTS_DIR    where results go (default: results/ in the current directory)
  PDR_STEP_TIMEOUT   seconds before the step is stopped (default: none)
  PDR_PLATFORM       local (reference run) or aws (see docker_shim)
"""

from __future__ import annotations

import json
import os
import platform
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .common import CONFIG_ERROR, FAILURE, OK, PRECONDITION, TIMEOUT

BIN = Path(__file__).resolve().parents[1] / "bin"

# Batch targets of the upstream Makefile (v3.5.0). Not steps: the targets that start or stop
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
}
# Make variables a step accepts as arguments.
STEP_VARIABLES = {"scale": {"SCALE"}, "dq-snapshot": {"DQ_SCENARIO"}}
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


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_result(results: Path, step: str, record: dict) -> None:
    results.mkdir(parents=True, exist_ok=True)
    (results / f"{step}.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


def run(step: str, args: list[str]) -> int:
    upstream = Path(os.environ.get("PDR_UPSTREAM_DIR", ".")).resolve()
    results = Path(os.environ.get("PDR_RESULTS_DIR", "results")).resolve()
    plat = os.environ.get("PDR_PLATFORM", "local")
    record = {"schema_version": 1, "step": step, "args": args, "platform": plat,
              "upstream": upstream_identity(upstream), "started_at": now()}

    def finish(code: int, **extra) -> int:
        record.update(exit_code=code, ended_at=now(), **extra)
        if step in STEPS:  # never a file named after an unchecked argument
            write_result(results, step, record)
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
    if (plat, step) in UNAVAILABLE:
        return finish(CONFIG_ERROR, error=f"not available on {plat}: {UNAVAILABLE[(plat, step)]}")
    reason = precondition(step, upstream)
    if reason:
        return finish(PRECONDITION, error=reason)
    timeout = os.environ.get("PDR_STEP_TIMEOUT")
    try:
        timeout_s = float(timeout) if timeout else None
    except ValueError:
        return finish(CONFIG_ERROR, error=f"PDR_STEP_TIMEOUT={timeout!r} is not a number")

    env = dict(os.environ)
    env["PATH"] = f"{BIN}{os.pathsep}{env.get('PATH', '')}"
    env["PDR_UPSTREAM_DIR"] = str(upstream)
    env.setdefault("PDR_DOCKER_LOG", str(results / f"{step}.docker-calls.jsonl"))
    facts_file = Path(env.setdefault("PDR_PLATFORM_FACTS", str(results / f"{step}.platform-facts.jsonl")))
    results.mkdir(parents=True, exist_ok=True)
    facts_file.unlink(missing_ok=True)
    python = os.environ.get("PDR_PYTHON", sys.executable)
    cmd = ["make", "--no-print-directory", "-C", str(upstream), step, f"PY={python}", *make_vars]
    if uses_slot_drill_adapter(step, plat):
        cmd = [python, "-m", "pdr_adapters.slot_drill"]
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ADAPTERS), env.get("PYTHONPATH")]))
        record["variant"] = "adapter (D-28)"

    start = time.monotonic()
    proc = subprocess.Popen(cmd, env=env, cwd=upstream, start_new_session=True)
    timed_out = threading.Event()

    def stop():
        timed_out.set()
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
    _, status, usage = os.wait4(proc.pid, 0)
    if timer:
        timer.cancel()
    upstream_code = os.waitstatus_to_exitcode(status)
    measured = {"seconds": round(time.monotonic() - start, 2), "upstream_exit_code": upstream_code,
                "peak_rss_mb": round(usage.ru_maxrss / 1024, 1),
                "cgroup_memory_peak_mb": cgroup_memory_peak_mb(),
                "cpu_model": cpu_model(), "cpu_count": os.cpu_count(), "architecture": platform.machine()}
    facts = platform_facts(step, make_vars, facts_file)
    if facts:
        measured["platform_facts"] = {plat: facts}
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
