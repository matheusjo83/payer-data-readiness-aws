"""Benchmark reset without a Docker engine: what `compose rm --volumes` and `compose up` do to
the two databases upstream, done through their DSNs with ordinary (non-superuser) privileges.

  empty_database      drop the database's replication slots and every user schema, recreate public
                      (the equivalent of deleting the container's volume, for its contents)
  wait_ready          the database accepts connections (compose up --wait)
  ensure_legacy_schema run upstream's init scripts on an empty legacy database, as the Postgres
                      image's entrypoint does on an empty volume
  clear_data_path     delete the lakehouse's objects under an s3:// data path (upstream deletes
                      the local data/lakehouse/ directory itself)

Known difference, recorded with the results: the server's WAL directory is not reset (a managed
database keeps its own WAL), so upstream's legacy_wal_mb is not comparable with a fresh volume.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

from .common import ConfigError, redact_dsn

EMPTY_DATABASE_SQL = r"""
SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots WHERE database = current_database();
DO $$
DECLARE s text;
BEGIN
  FOR s IN SELECT nspname FROM pg_namespace
           WHERE nspname NOT LIKE 'pg\_%' AND nspname <> 'information_schema' LOOP
    EXECUTE format('DROP SCHEMA %I CASCADE', s);
  END LOOP;
  CREATE SCHEMA public;
END $$;
"""


class ResetError(Exception):
    """A reset step failed (reported with exit code 2: the environment is not what was asked)."""


def psql(dsn: str, *args: str, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", dsn, *args],
                          capture_output=capture, text=True)


def empty_database(dsn: str) -> None:
    r = psql(dsn, "-c", EMPTY_DATABASE_SQL, capture=True)
    if r.returncode != 0:
        raise ResetError(f"could not empty {redact_dsn(dsn)}: {r.stderr.strip()}")


def wait_ready(dsn: str, seconds: float | None = None) -> None:
    deadline = time.monotonic() + (seconds if seconds is not None
                                   else float(os.environ.get("PDR_DB_WAIT_SECONDS", "120")))
    while True:
        r = psql(dsn, "-Atc", "select 1", capture=True)
        if r.returncode == 0:
            return
        if time.monotonic() >= deadline:
            raise ResetError(f"{redact_dsn(dsn)} not ready: {r.stderr.strip()}")
        time.sleep(2)


def init_scripts() -> list[Path]:
    explicit = os.environ.get("PDR_LEGACY_INIT_DIR")
    base = Path(explicit) if explicit else Path(os.environ.get("PDR_UPSTREAM_DIR", ".")) / "legacy_db" / "init"
    if not base.is_dir():
        raise ConfigError(f"legacy init scripts not found in {base}")
    files = sorted(p for p in base.iterdir() if p.is_file())
    unsupported = [p.name for p in files if p.suffix != ".sql"]
    if unsupported:
        raise ConfigError(f"init scripts other than .sql are not supported: {unsupported}")
    return files


def ensure_legacy_schema(dsn: str) -> bool:
    """Run the init scripts if the database has no user table yet. Returns whether it ran them."""
    r = psql(dsn, "-Atc", "select count(*) from pg_tables where schemaname = 'public'", capture=True)
    if r.returncode != 0:
        raise ResetError(f"cannot inspect {redact_dsn(dsn)}: {r.stderr.strip()}")
    if int(r.stdout.strip() or 0) > 0:
        return False
    for script in init_scripts():
        done = psql(dsn, "-f", str(script), capture=True)
        if done.returncode != 0:
            raise ResetError(f"{script.name} failed: {done.stderr.strip()}")
    return True


def clear_data_path(data_path: str) -> int:
    """Delete every object under an s3:// data path; a local path is left to upstream. Returns
    the number of objects deleted."""
    if "://" not in data_path:
        return 0
    url = urlparse(data_path)
    if url.scheme != "s3":
        raise ConfigError(f"data path scheme {url.scheme!r} not supported on this platform")
    prefix = url.path.lstrip("/")
    if not url.netloc or not prefix.strip("/"):
        raise ConfigError("refusing to clear a whole bucket: the data path needs a prefix")
    prefix = prefix.rstrip("/") + "/"
    try:
        import boto3  # lazily: only the object-storage reset needs it
    except ImportError as exc:
        raise ConfigError("boto3 is needed to clear an s3:// data path") from exc

    endpoint = os.environ.get("LAKEHOUSE_S3_ENDPOINT")
    s3 = boto3.client("s3", endpoint_url=f"http://{endpoint}" if endpoint else None)
    deleted = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=url.netloc, Prefix=prefix):
        keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if keys:
            out = s3.delete_objects(Bucket=url.netloc, Delete={"Objects": keys, "Quiet": True})
            if out.get("Errors"):
                raise ResetError(f"could not delete {len(out['Errors'])} object(s) under {data_path}")
            deleted += len(keys)
    return deleted
