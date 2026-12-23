#!/usr/bin/env python3
"""The conditions of one regression run (D-113), so that a control can be traced and shown to be independent.

    python tools/regression/conditions.py --out FILE --side SIDE --pipeline base|head|control [--rep N] --inputs-key KEY

Written before the benchmark. No account, address or name of the machine: its boot identifier is kept
only as a hash, to show that no two runs shared one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCKS = ("upstream.lock", "tools/inputs/inputs.lock.json", "tools/requirements-dev.txt")
SAME = ("commit", "workflow_run", "attempt", "inputs_key", "locks", "arch", "cpus")  # on all runs
REPORTED = ("cpu_model", "image", "kernel", "memory_gb", "python")  # GitHub chooses the machine: recorded, may differ


def _read(path: str) -> str:
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def collect(side: str, pipeline: str, rep: str, inputs_key: str) -> dict:
    lock = json.loads((ROOT / "upstream.lock").read_text())
    pin = lock["previous_pins"][0] if pipeline == "base" else lock["pinned"]
    cpu = re.search(r"model name\s*:\s*(.+)", _read("/proc/cpuinfo"))
    mem = re.search(r"MemTotal:\s*(\d+)", _read("/proc/meminfo"))
    boot = _read("/proc/sys/kernel/random/boot_id").strip()
    env = os.environ.get
    return {"schema": "pdr-regression-conditions/1", "side": side, "pipeline": pipeline, "rep": rep or None,
            "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "upstream": {"version": pin["version"], "commit": pin["commit"]},
            "commit": env("GITHUB_SHA"), "workflow_run": env("GITHUB_RUN_ID"), "attempt": env("GITHUB_RUN_ATTEMPT"),
            "inputs_key": inputs_key,
            "locks": {f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in LOCKS},
            "arch": platform.machine(), "cpus": os.cpu_count(), "cpu_model": cpu[1].strip() if cpu else None,
            "memory_gb": round(int(mem[1]) / 1024 ** 2, 1) if mem else None, "kernel": platform.release(),
            "image": f"{env('ImageOS', '')} {env('ImageVersion', '')}".strip(), "python": platform.python_version(),
            "machine": hashlib.sha256(boot.encode()).hexdigest()[:16] if boot else None}


def check(dirs: dict[str, list[Path]]) -> dict:
    """dirs: {side: [base, head, control...]}. A run that cannot be traced, or shared a machine, is no control."""
    problems, warnings, runs = [], [], {}
    lock = json.loads((ROOT / "upstream.lock").read_text())
    for side, ds in dirs.items():
        for i, d in enumerate(ds):
            want = "base" if i == 0 else "head" if i == 1 else "control"
            try:
                c = json.loads((d / "conditions.json").read_text())
            except (OSError, ValueError):
                problems.append(f"{d.name}: no conditions.json")
                continue
            runs[d.name] = c
            pin = lock["previous_pins"][0] if want == "base" else lock["pinned"]
            if (c.get("side"), c.get("pipeline")) != (side, want):
                problems.append(f"{d.name}: is {c.get('side')} {c.get('pipeline')}, expected {side} {want}")
            if (c.get("upstream") or {}).get("commit") != pin["commit"]:
                problems.append(f"{d.name}: not upstream {pin['version']}")
    for field in SAME:
        if len({json.dumps(c.get(field), sort_keys=True) for c in runs.values()}) > 1 or any(not c.get(field) for c in runs.values()):
            problems.append(f"{field}: missing, or not the same on every run")
    machines = [c.get("machine") for c in runs.values()]
    if None in machines or len(set(machines)) != len(machines):
        problems.append("two runs on one machine, or a machine not recorded: not independent")
    for field in REPORTED:
        seen = sorted({str(c.get(field)) for c in runs.values()})
        if len(seen) > 1:
            warnings.append(f"{field}: {', '.join(seen)}")
    return {"problems": problems, "warnings": warnings, "runs": runs}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--side", choices=["reference", "adapted"], required=True)
    ap.add_argument("--pipeline", choices=["base", "head", "control"], required=True)
    ap.add_argument("--rep", default="")
    ap.add_argument("--inputs-key", required=True)
    args = ap.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(collect(args.side, args.pipeline, args.rep, args.inputs_key), indent=1) + "\n")
    print(args.out.read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
