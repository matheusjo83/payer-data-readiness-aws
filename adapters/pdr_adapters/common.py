"""Shared helpers: configuration errors, the call log, libpq connection strings."""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import time
from urllib.parse import unquote, urlparse

# Workload contract exit codes (docs/06-workload-contract.md, section 1).
OK, FAILURE, CONFIG_ERROR, PRECONDITION, TIMEOUT = 0, 1, 2, 3, 124


class ConfigError(Exception):
    """The adapter cannot do what was asked with this configuration (exit code 2)."""


def log_call(record: dict) -> None:
    """Append one JSON line to PDR_DOCKER_LOG, if set. Never raises: logging must not change
    the outcome of the call it records."""
    path = os.environ.get("PDR_DOCKER_LOG")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": round(time.time(), 3), **record}, sort_keys=True) + "\n")
    except OSError as exc:  # pragma: no cover - reported, not fatal
        print(f"pdr-adapters: cannot write call log {path}: {exc}", file=sys.stderr)


def redact_dsn(dsn: str) -> str:
    """A connection string with its password removed, for logs."""
    dsn = re.sub(r"(password\s*=\s*)('(?:[^'\\]|\\.)*'|\S+)", r"\1***", dsn)
    return re.sub(r"(://[^:/@]+):[^@]*@", r"\1:***@", dsn)


def dsn_dbname(dsn: str) -> str | None:
    """The database name of a libpq key=value string or postgresql:// URI (None if absent)."""
    if dsn.startswith(("postgresql://", "postgres://")):
        path = urlparse(dsn).path.lstrip("/")
        return unquote(path) or None
    for token in shlex.split(dsn):
        key, _, value = token.partition("=")
        if key.strip() == "dbname":
            return value
    return None
