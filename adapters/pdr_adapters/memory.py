"""Memory facts of a benchmark run, kept apart (D-49).

Three different numbers, never merged into one:

- the process peak: the largest resident set of each step's process tree, as upstream's
  benchmark records it (`ru_maxrss` of `wait4`, benchmark.json `steps[].peak_rss_mb`);
- the container's effective limit: the cgroup limit the process runs under (v2 `memory.max`,
  v1 `memory.limit_in_bytes`) and, on ECS, the task and container limits from the task metadata
  endpoint (read only when ECS sets `ECS_CONTAINER_METADATA_URI_V4`);
- DuckDB's `memory_limit`: what upstream's benchmark writes into the dbt profile, by default 70%
  of the memory the operating system reports (`os.sysconf`), which is not the cgroup limit.
  Upstream computes it in MiB and writes the unit "MB", which DuckDB reads as 10^6 bytes
  (measured with DuckDB 1.5.6: "10991MB" is 10.2 GiB): the value is parsed as DuckDB parses it.

Units: bytes and GiB are reported; the R-22 triggers are decimal GB (10^9 bytes). Upstream's
`peak_rss_mb` is `ru_maxrss` / 1024, so MiB.

DuckDB's limit covers its buffer manager, not the whole process (Python, Splink, the dbt runtime
and allocations outside the buffer pool add to it), so a limit that fits the container does not
prove the process fits, and a limit below a threshold is checked against its configuration before
a larger task is assumed to help.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path

GIB = 1024 ** 3
GB = 1000 ** 3
UNLIMITED = 1 << 60  # cgroup v1 reports "no limit" as a number near 2**63
# R-22 triggers for evaluating 4 vCPU / 20 GB (D-49)
PEAK_TRIGGER_GB = 10.5
DUCKDB_LIMIT_TRIGGER_GB = 11.0


def parse_size(text: str | None) -> int | None:
    """A DuckDB memory setting in bytes, as DuckDB reads it: KB, MB, GB, TB are powers of 1000,
    KiB, MiB, GiB, TiB powers of 1024; a bare number is bytes. None if absent or unreadable."""
    if text is None:
        return None
    m = re.fullmatch(r"\s*([0-9.]+)\s*([KMGT]i?B|B)?\s*", str(text), re.IGNORECASE)
    if not m:
        return None
    unit = (m.group(2) or "B").upper()
    if unit == "B":
        return int(float(m.group(1)))
    base = 1024 if unit[1:2] == "I" else 1000
    return int(float(m.group(1)) * base ** {"K": 1, "M": 2, "G": 3, "T": 4}[unit[0]])


def cgroup_limit(root: Path = Path("/sys/fs/cgroup")) -> tuple[int | None, str]:
    """The process's cgroup memory limit in bytes (None: unlimited or not found) and its source."""
    v2 = root / "memory.max"
    if v2.is_file():
        raw = v2.read_text().strip()
        return (None if raw == "max" else int(raw)), "cgroup v2 memory.max"
    v1 = root / "memory" / "memory.limit_in_bytes"
    if v1.is_file():
        raw = int(v1.read_text().strip())
        return (None if raw >= UNLIMITED else raw), "cgroup v1 memory.limit_in_bytes"
    return None, "no cgroup memory file"


def ecs_limits(env: dict | None = None, timeout: float = 2.0) -> dict | None:
    """Task and container memory limits (MiB) from the ECS task metadata endpoint, on ECS only."""
    env = os.environ if env is None else env
    uri = env.get("ECS_CONTAINER_METADATA_URI_V4")
    if not uri:
        return None
    with urllib.request.urlopen(f"{uri}/task", timeout=timeout) as r:
        task = json.load(r)
    return {"task_memory_mib": (task.get("Limits") or {}).get("Memory"),
            "containers": {c.get("Name"): (c.get("Limits") or {}).get("Memory") for c in task.get("Containers", [])}}


def facts(benchmark: dict, cgroup: tuple[int | None, str] | None = None, ecs: dict | None = None,
          machine_bytes: int | None = None) -> dict:
    """The three numbers and the R-22 checks, from upstream's benchmark.json of one scale factor."""
    steps = {s["step"]: s.get("peak_rss_mb") for s in benchmark.get("steps", [])}
    peak_mb = max((v for v in steps.values() if v is not None), default=None)
    limit, source = cgroup if cgroup is not None else cgroup_limit()
    machine_bytes = machine_bytes if machine_bytes is not None else os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    duckdb = parse_size((benchmark.get("machine") or {}).get("duckdb_memory_limit"))
    ecs_task = (ecs or {}).get("task_memory_mib")
    effective = min(x for x in (limit, ecs_task * 1024 ** 2 if ecs_task else None, machine_bytes) if x)

    def gb(b):
        return None if b is None else {"bytes": b, "gib": round(b / GIB, 2), "gb": round(b / GB, 2)}

    peak = None if peak_mb is None else int(peak_mb * 1024 ** 2)
    peak_over = peak is not None and peak / GB > PEAK_TRIGGER_GB
    duckdb_low = duckdb is not None and duckdb / GB < DUCKDB_LIMIT_TRIGGER_GB
    notes = []
    if duckdb is not None and duckdb > effective:
        notes.append("DuckDB's memory_limit exceeds the container's effective limit: it was derived from the "
                     "memory the operating system reports, not from the container limit")
    if duckdb_low and not peak_over:
        notes.append("only DuckDB's limit is below the trigger: check its configuration (upstream sets 70% of the "
                     "reported memory; --memory-limit) before concluding that a larger task helps")
    return {
        "process_peak": {"max_peak_rss": gb(peak),
                         "by_step_mb": steps, "source": "benchmark.json steps[].peak_rss_mb (wait4 ru_maxrss)"},
        "container_limit": {"cgroup": gb(limit), "cgroup_source": source,
                            "ecs": ecs, "machine_reported": gb(machine_bytes), "effective": gb(effective)},
        "duckdb_memory_limit": {"value": gb(duckdb), "as_written": (benchmark.get("machine") or {}).get("duckdb_memory_limit"),
                                "source": "benchmark.json machine.duckdb_memory_limit (the dbt profile)"},
        "r22": {"peak_over_trigger": peak_over, "duckdb_limit_below_trigger": duckdb_low,
                "evaluate_20gb": peak_over, "check_duckdb_configuration_first": duckdb_low and not peak_over,
                "triggers_gb": {"peak": PEAK_TRIGGER_GB, "duckdb_limit": DUCKDB_LIMIT_TRIGGER_GB},
                "notes": notes},
    }
