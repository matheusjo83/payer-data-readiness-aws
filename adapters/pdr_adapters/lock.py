"""The single-writer rule for dbt builds (ADR 0003).

Upstream runs `dbt_build` in a one-slot Airflow pool: two builds would rewrite the same DuckLake
tables and one would be rejected. Step Functions has no pools, so the entry point takes a
PostgreSQL advisory lock on the DuckLake catalog for every step that runs `dbt build`, and holds
it (one open session) until the step ends. A step that cannot take it within PDR_LOCK_WAIT_SECONDS
(default 900) exits with code 3 and its state machine retries it, as a task waiting for its pool
slot would eventually run. Needs psycopg (in the pipeline image; upstream's own dependency).
"""

from __future__ import annotations

import hashlib
import os
import time

from .common import ConfigError

# Same default as upstream's ingestion/lakehouse.py.
DEFAULT_CATALOG = "host=localhost port=5434 dbname=lakehouse user=lakehouse password=lakehouse"
LOCK_KEY = int.from_bytes(hashlib.sha256(b"payer-data-readiness-aws:dbt_build").digest()[:8], "big", signed=True)


class LockBusy(Exception):
    """Another step holds the dbt build lock (exit code 3)."""


class DbtBuildLock:
    def __init__(self, dsn: str | None = None, wait_seconds: float | None = None, poll: float = 2.0):
        self.dsn = dsn or os.environ.get("LAKEHOUSE_CATALOG", DEFAULT_CATALOG)
        self.wait = float(os.environ.get("PDR_LOCK_WAIT_SECONDS", "900")) if wait_seconds is None else wait_seconds
        self.poll = poll
        self.conn = None
        self.waited = 0.0

    def __enter__(self):
        try:
            import psycopg
        except ImportError as exc:
            raise ConfigError("psycopg is needed for the dbt build lock") from exc
        try:
            self.conn = psycopg.connect(self.dsn, autocommit=True, application_name="pdr-dbt-build-lock")
        except psycopg.Error as exc:
            raise ConfigError(f"cannot reach the catalog for the dbt build lock: {exc}".strip()) from exc
        start = time.monotonic()
        while True:
            if self.conn.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY]).fetchone()[0]:
                self.waited = round(time.monotonic() - start, 1)
                return self
            if time.monotonic() - start >= self.wait:
                self.conn.close()
                raise LockBusy(f"the dbt build lock is held by another step (waited {self.wait:g} s)")
            time.sleep(self.poll)

    def __exit__(self, *exc):
        if self.conn is not None:
            self.conn.close()  # ends the session, which releases the lock
        return False
