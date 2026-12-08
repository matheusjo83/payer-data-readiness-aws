#!/usr/bin/env python3
"""WAL probe of the legacy PostgreSQL server during a regression run (D-54).

    python tools/regression/wal_probe.py --dsn DSN --out FILE.jsonl [--interval 0.5] [--stop FILE]

Polls the server until the stop file exists (or SIGTERM), one JSON line per sample: the local
time (UTC) and the server's clock, pg_current_wal_lsn(), every replication slot's
confirmed_flush_lsn and restart_lsn, the raw counters of pg_stat_wal and pg_stat_bgwriter, and
each table's autovacuum and autoanalyze counters and last times (pg_stat_user_tables, D-55).
LSNs are also given as bytes from 0/0, so deltas are plain subtractions. Read only: it forces no
checkpoint and writes no WAL (statistics views and LSN functions only). A sample that fails (the
benchmark recreates the server) is recorded with its error, never dropped.
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

QUERY = """
SELECT json_build_object(
  'server_time', clock_timestamp(),
  'wal_lsn', pg_current_wal_lsn()::text,
  'wal_lsn_bytes', pg_wal_lsn_diff(pg_current_wal_lsn(), '0/0')::bigint,
  'slots', (SELECT coalesce(json_agg(json_build_object(
              'slot_name', slot_name, 'active', active, 'wal_status', wal_status,
              'confirmed_flush_lsn', confirmed_flush_lsn::text,
              'confirmed_flush_bytes', pg_wal_lsn_diff(confirmed_flush_lsn, '0/0')::bigint,
              'restart_lsn_bytes', pg_wal_lsn_diff(restart_lsn, '0/0')::bigint) ORDER BY slot_name), '[]'::json)
            FROM pg_replication_slots),
  'pg_stat_wal', (SELECT row_to_json(w) FROM pg_stat_wal w),
  'pg_stat_bgwriter', (SELECT row_to_json(b) FROM pg_stat_bgwriter b),
  'autovacuum', (SELECT coalesce(json_object_agg(schemaname || '.' || relname, json_build_object(
                   'autovacuum_count', autovacuum_count, 'autoanalyze_count', autoanalyze_count,
                   'last_autovacuum', last_autovacuum, 'last_autoanalyze', last_autoanalyze)), '{}'::json)
                 FROM pg_stat_user_tables))
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--interval", type=float, default=0.5)
    ap.add_argument("--stop", type=Path, help="stop when this file exists")
    args = ap.parse_args(argv)
    import psycopg

    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    con = None
    with args.out.open("a") as f:
        while running and not (args.stop and args.stop.exists()):
            sample = {"local_time": datetime.now(UTC).isoformat()}
            try:
                if con is None or con.closed:
                    con = psycopg.connect(args.dsn, autocommit=True, connect_timeout=2)
                sample.update(con.execute(QUERY).fetchone()[0])
            except Exception as exc:  # noqa: BLE001 - recorded: the server is recreated mid-run
                sample["error"] = f"{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}"
                if con is not None:
                    try:
                        con.close()
                    except Exception:  # noqa: BLE001, S110 - closing a broken connection
                        pass
                con = None
            f.write(json.dumps(sample, default=str) + "\n")
            f.flush()
            time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())
