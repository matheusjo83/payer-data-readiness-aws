#!/usr/bin/env python3
"""Targeted repetitions of the CARIN validation (D-111): does the validator stop without output again?

Runs the adapted step `fhir-validate-carin` a fixed number of times on data already built. Every repetition starts
as the first one of a machine does: no earlier output and the FHIR package cache as the staged inputs leave it. A
failure is recorded and the next repetition runs; none is repeated to replace it, and one failure fails the run.
No failure means "not reproduced": the cause in run 51335162343 stays unknown.

    python tools/targeted/carin_repeat.py --upstream DIR --out DIR   (on a disposable CI machine only)
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.equivalence.snapshot import Sanitizer, sanitized

STEP = "fhir-validate-carin"
WORK = "data/fhir_validation_carin-bb"
REPEATS, TIMEOUT = 9, 600  # a normal one takes 137 s on arm64


def now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def tree_sha256(d: Path) -> dict:
    files = sorted(p for p in d.rglob("*") if p.is_file()) if d.is_dir() else []
    h = hashlib.sha256()
    for p in files:
        h.update(p.relative_to(d).as_posix().encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return {"files": len(files), "sha256": h.hexdigest()}


def text(*cmd: str) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"unavailable: {type(exc).__name__}"
    return (p.stdout + p.stderr).strip()


class Memory(threading.Thread):
    """The machine's lowest available memory while a repetition runs."""

    def __init__(self):
        super().__init__(daemon=True)
        self.done, self.lowest = threading.Event(), None

    def run(self) -> None:
        while not self.done.is_set():
            with contextlib.suppress(OSError, AttributeError):
                mb = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) // 1024
                self.lowest = mb if self.lowest is None else min(self.lowest, mb)
            self.done.wait(0.5)


def repetition(n: int, cmd: list[str], upstream: Path, out: Path, cache: Path, timeout: float, clean: Sanitizer) -> dict:
    d = out / f"run-{n:02d}"
    d.mkdir(parents=True)
    shutil.rmtree(upstream / WORK, ignore_errors=True)
    shutil.rmtree(cache, ignore_errors=True)
    (upstream / "results" / f"{STEP}.json").unlink(missing_ok=True)
    for old in upstream.glob("hs_err_pid*.log"):
        old.unlink()
    r = {"n": n, "started_at": now(), "status": "FAILED"}
    memory, start = Memory(), time.monotonic()
    memory.start()
    proc = subprocess.Popen(cmd, cwd=upstream, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        output, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        r["status"] = "TIMEOUT"
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        output, _ = proc.communicate()
    memory.done.set()
    memory.join(5)
    output = output.decode(errors="replace")
    r.update(exit_code=proc.returncode, seconds=round(time.monotonic() - start, 1), lowest_available_memory_mb=memory.lowest,
             validator_exit=(m := re.search(r"Validator produced no output \(exit (-?\d+)\)", output)) and int(m[1]),
             inputs=tree_sha256(upstream / WORK / "input"), summary_written=(upstream / WORK / "summary.json").is_file())
    with contextlib.suppress(OSError, ValueError):
        step = json.loads((upstream / "results" / f"{STEP}.json").read_text())
        r["step"] = {k: step.get(k) for k in ("exit_code", "seconds", "peak_rss_mb", "upstream_exit_code")}
    if r["status"] != "TIMEOUT" and proc.returncode == 0 and r["summary_written"]:
        r["status"] = "PASSED"
    (d / "step.log").write_text(sanitized(output, clean))
    for src in [upstream / WORK / "validator.log", upstream / WORK / "summary.json", *upstream.glob("hs_err_pid*.log")]:
        with contextlib.suppress(OSError):
            (d / src.name).write_text(sanitized(src.read_text(errors="replace"), clean))
    if r["status"] != "PASSED":
        kernel = text("sudo", "-n", "dmesg", "--time-format", "iso")
        (d / "kernel.log").write_text(sanitized("\n".join(kernel.splitlines()[-200:]), clean) + "\n")
    r["finished_at"] = now()
    return r


def main(argv=None, *, cmd: list[str] | None = None, cache: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--upstream", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--repeats", type=int, default=REPEATS)
    ap.add_argument("--timeout", type=float, default=TIMEOUT)
    args = ap.parse_args(argv)
    if cache is None:
        if os.environ.get("GITHUB_ACTIONS") != "true":
            raise SystemExit("this empties the user's FHIR package cache: only on a disposable CI machine")
        cache = Path.home() / ".fhir" / "packages"
    upstream, out = args.upstream.resolve(), args.out.resolve()
    out.mkdir(parents=True)
    clean = Sanitizer()
    doc = {"schema": "pdr-carin-repeat/1", "class": "local test, no AWS", "started_at": now(), "outcome": "not finished",
           "plan": {"repeats": args.repeats, "timeout_seconds": args.timeout, "retries": 0},
           "environment": {"architecture": platform.machine(), "kernel": platform.release(), "python": platform.python_version(),
                           "java": text("java", "-version"), "runner_image": os.environ.get("ImageVersion"),
                           "commit": os.environ.get("GITHUB_SHA")}, "runs": []}

    def save() -> None:
        (out / "result.json").write_text(json.dumps(doc, indent=1) + "\n")

    save()
    try:
        for n in range(1, args.repeats + 1):
            r = repetition(n, cmd or [str(ROOT / "adapters/bin/pdr-step"), STEP], upstream, out, cache, args.timeout, clean)
            doc["runs"].append(r)
            save()
            print(json.dumps({k: r[k] for k in ("n", "status", "exit_code", "seconds")}), flush=True)
        bad = [r["n"] for r in doc["runs"] if r["status"] != "PASSED"]
        doc["outcome"] = f"reproduced a failure in repetitions {bad}" if bad else \
            "not reproduced: the cause in run 51335162343 stays unknown"
    except BaseException as exc:
        doc["outcome"] = f"stopped: {type(exc).__name__}"
        raise
    finally:
        doc["finished_at"], doc["sanitizer"] = now(), clean.report()
        doc["environment"]["validator"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                           for p in (upstream / "tools").glob("validator_cli-*.jar")}
        save()
        rows = "\n".join(f"| {r['n']} | {r['status']} | {r['exit_code']} | {r['seconds']} | {(r.get('step') or {}).get('peak_rss_mb')} |"
                         for r in doc["runs"])
        (out / "summary.md").write_text(f"# CARIN repetitions\n\nOutcome: **{doc['outcome']}**\n\n"
                                        f"| Run | Status | Exit | Seconds | Peak MB |\n|---:|---|---:|---:|---:|\n{rows}\n")
    return 1 if bad or not doc["runs"] else 0


if __name__ == "__main__":
    sys.exit(main())
