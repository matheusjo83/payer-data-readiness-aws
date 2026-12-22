"""Database connection strings from their parts, and the platform facts of a run.

DSNs (0.3-04): upstream reads two libpq strings, LEGACY_PG_DSN and LAKEHOUSE_CATALOG. On ECS the
RDS-managed master secret is injected as separate values (task definition `secrets`, one JSON key
each), so when a DSN is not given it is built from <PREFIX>HOST, PORT, DBNAME, USER, PASSWORD and
TLS settings, with PREFIX LEGACY_PG_ or LAKEHOUSE_CATALOG_. With SSLROOTCERT the default sslmode
is verify-full, otherwise require. The result is never logged.

Platform facts (docs/06, section 4): what is known inside the task without any AWS API call:
architecture, CPU, memory, the image and infrastructure identity given by the deployment, and, on
ECS, the task metadata endpoint (a link-local address inside the task; free). ARNs and account
identifiers from that endpoint are never recorded.
"""

from __future__ import annotations

import json
import os
import platform
import urllib.request
from pathlib import Path

DATABASES = {"LEGACY_PG_DSN": ("LEGACY_PG_", "payer_legacy"),
             "LAKEHOUSE_CATALOG": ("LAKEHOUSE_CATALOG_", "lakehouse")}


def bare(name: str, value: str) -> str:
    """A libpq value without quotes. Upstream embeds both DSNs in DuckDB SQL string literals
    (ingestion/lakehouse.py, cdc_legacy.py, cdc_reconcile.py, the dbt profile's attach path), where a
    quoted value (host='x') ends the literal: found by the local run of R-1, 2026-12-22. A value that
    libpq can only read quoted (whitespace, a single quote) is refused, never logged; RDS master
    passwords contain neither. A backslash is escaped for libpq and is literal in the SQL string."""
    if any(c.isspace() for c in value) or "'" in value:
        raise ValueError(f"{name} contains whitespace or a single quote, which the DSN cannot carry "
                         "inside upstream's SQL (value not shown)")
    return value.replace("\\", "\\\\")


def build_dsns(env: dict) -> list[str]:
    """Fill missing DSNs in env from their parts; returns the names built."""
    built = []
    for name, (prefix, default_db) in DATABASES.items():
        if env.get(name) or not env.get(prefix + "HOST"):
            continue
        parts = {"host": env[prefix + "HOST"], "port": env.get(prefix + "PORT", "5432"),
                 "dbname": env.get(prefix + "DBNAME", default_db), "user": env.get(prefix + "USER", ""),
                 "password": env.get(prefix + "PASSWORD", "")}
        root = env.get(prefix + "SSLROOTCERT") or env.get("PDR_PG_SSLROOTCERT")
        parts["sslmode"] = env.get(prefix + "SSLMODE") or ("verify-full" if root else "require")
        if root:
            parts["sslrootcert"] = root
        env[name] = " ".join(f"{k}={bare(prefix + k.upper(), v)}" for k, v in parts.items() if v != "")
        built.append(name)
    return built


def memory_total_mb() -> float | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


def cgroup_limits() -> dict:
    out = {}
    try:
        mem = Path("/sys/fs/cgroup/memory.max").read_text().strip()
        out["memory_max_mb"] = None if mem == "max" else round(int(mem) / 2 ** 20, 1)
    except (OSError, ValueError):
        pass
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        out["cpu_max"] = None if quota == "max" else round(int(quota) / int(period), 2)
    except (OSError, ValueError):
        pass
    return out


def ecs_task_metadata() -> dict | None:
    uri = os.environ.get("ECS_CONTAINER_METADATA_URI_V4")
    if not uri:
        return None
    try:
        with urllib.request.urlopen(f"{uri}/task", timeout=2) as r:
            task = json.load(r)
    except (OSError, ValueError) as exc:
        return {"error": f"task metadata unavailable: {exc}"}
    keep = ("AvailabilityZone", "LaunchType", "Revision", "Family", "Limits")
    return {k: task[k] for k in keep if k in task}


def platform_facts(cpu_model: str) -> dict:
    facts = {"architecture": platform.machine(), "cpu_model": cpu_model, "cpu_count": os.cpu_count(),
             "memory_total_mb": memory_total_mb(), **cgroup_limits()}
    for key, env in (("image_digest", "PDR_IMAGE_DIGEST"), ("infrastructure_release", "PDR_INFRA_RELEASE"),
                     ("infrastructure_commit", "PDR_INFRA_COMMIT"), ("region", "AWS_REGION")):
        if os.environ.get(env):
            facts[key] = os.environ[env]
    task = ecs_task_metadata()
    if task is not None:
        facts["ecs_task"] = task
    return facts
