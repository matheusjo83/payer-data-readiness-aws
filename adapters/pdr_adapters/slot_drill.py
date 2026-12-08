"""Slot drill without a superuser (D-28, risk R-02).

Upstream's drill (scripts/slot_drill.py, v3.5.0) moves WAL with pg_switch_wal() and invalidates
the slot with CHECKPOINT, both superuser-only (CHECKPOINT also with the pg_checkpoint role). On RDS
there is no superuser. Measured on PostgreSQL 16 with a non-superuser role with REPLICATION
(2026-12-07): pg_logical_emit_message is allowed, pg_switch_wal and CHECKPOINT are denied,
CHECKPOINT is allowed once pg_checkpoint is granted.

This drill makes the same checks in the same order, with the upstream functions themselves
(cdc_legacy.slot_status, the `cdc_legacy.py slot-status` and `sync` commands, the same threshold),
and differs only in how WAL is written and how the checkpoint happens:

  WAL          pg_logical_emit_message with a 16 MB payload per round (upstream: a 1-byte message
               and a segment switch, also 16 MB per round); no table is touched
  checkpoint   CHECKPOINT every 8 rounds if the role may (as upstream); otherwise the server's own
               checkpoints, triggered by WAL volume (max_wal_size) or checkpoint_timeout

It writes the same data/slot_drill.json (read by upstream's quality history: `result`,
`alert.retained_mb`) with the variant and the methods added.

Run from the upstream directory: python -m pdr_adapters.slot_drill (pdr-step does this for
slot-drill on the aws platform, or anywhere with PDR_SLOT_DRILL=adapter).
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROUND_BYTES = 16 * 2 ** 20
CHECKPOINT_EVERY = 8


def setting_bytes(pg, name: str) -> int:
    value, unit = pg.execute("SELECT setting, unit FROM pg_settings WHERE name = %s", [name]).fetchone()
    scale = {"8kB": 8192, "kB": 1024, "MB": 2 ** 20, "s": 1, "ms": 0.001, None: 1}[unit]
    return int(float(value) * scale)


def main() -> None:
    upstream = Path(os.environ.get("PDR_UPSTREAM_DIR", ".")).resolve()
    sys.path[:0] = [str(upstream / "scripts"), str(upstream / "ingestion")]
    import psycopg
    import slot_drill as up  # upstream's helpers: run, expect, mb, SUMMARY, slot_status, PG_DSN

    summary = {"threshold_mb": up.DEFAULT_MAX_RETAINED_MB, "variant": "adapter (D-28)",
               "wal_method": "pg_logical_emit_message, 16 MB per round"}
    started = time.monotonic()

    with psycopg.connect(up.PG_DSN, autocommit=True) as pg:
        cap = pg.execute("SHOW max_slot_wal_keep_size").fetchone()[0]
        summary["max_slot_wal_keep_size"] = cap
        up.expect(cap not in ("-1", ""), f"the WAL retention cap is set ({cap})")
        up.expect(up.slot_status(pg) is not None, "the CDC slot exists (run make ingest first)")
        up.expect(up.run("slot-status").returncode == 0, "slot-status passes on a healthy slot")

        can_checkpoint = pg.execute(
            "SELECT pg_has_role(current_user, 'pg_checkpoint', 'MEMBER') OR "
            "(SELECT rolsuper FROM pg_roles WHERE rolname = current_user)").fetchone()[0]
        summary["checkpoint_method"] = ("CHECKPOINT every 8 rounds" if can_checkpoint
                                        else "server checkpoints (max_wal_size, checkpoint_timeout)")
        cap_bytes = setting_bytes(pg, "max_slot_wal_keep_size")
        max_wal = setting_bytes(pg, "max_wal_size")
        timeout_s = setting_bytes(pg, "checkpoint_timeout")
        # Past the cap, the next checkpoint invalidates the slot; one comes at the latest after
        # about max_wal_size of WAL. Twice that, plus margin, bounds the WAL written.
        budget = cap_bytes + 2 * max_wal + 512 * 2 ** 20
        summary["wal_budget_mb"] = up.mb(budget)

        payload = "x" * ROUND_BYTES
        alerted_at, lost_after, written = None, None, 0
        rounds = budget // ROUND_BYTES
        for i in range(1, rounds + 1):
            pg.execute("SELECT pg_logical_emit_message(false, 'slot_drill', %s)", [payload])
            written += ROUND_BYTES
            status = up.slot_status(pg)
            if alerted_at is None and (status["retained_bytes"] or 0) > up.DEFAULT_MAX_RETAINED_MB * 2 ** 20:
                alerted_at = {"switches": i, "retained_mb": up.mb(status["retained_bytes"]),
                              "wal_status": status["wal_status"]}
                result = up.run("slot-status")
                up.expect(result.returncode == 1, "slot-status fails above the retained WAL threshold")
                up.expect(status["wal_status"] in ("reserved", "extended"),
                          f"the alert comes while the slot is still usable ({status['wal_status']})")
            if can_checkpoint and i % CHECKPOINT_EVERY == 0:
                pg.execute("CHECKPOINT")
            if status["wal_status"] == "lost" or up.slot_status(pg)["wal_status"] == "lost":
                lost_after = i
                break
        else:
            # Budget spent without a loss: wait for a timed checkpoint, writing nothing more.
            deadline = time.monotonic() + timeout_s + 60
            while time.monotonic() < deadline:
                if up.slot_status(pg)["wal_status"] == "lost":
                    lost_after = rounds
                    summary["lost_by"] = "checkpoint_timeout"
                    break
                time.sleep(5)

        up.expect(alerted_at is not None, "the threshold alert fired")
        up.expect(lost_after is not None, f"the slot was lost within {up.mb(budget)} MB of WAL")
        summary["alert"] = alerted_at
        summary["lost_after_switches"] = lost_after
        summary["wal_written_mb"] = up.mb(written)

    up.expect(up.run("slot-status").returncode == 1, "slot-status fails on a lost slot")
    result = up.run("sync")
    up.expect(result.returncode == 0, "sync recovers from a lost slot")
    up.expect("invalidated" in result.stdout, "sync reports the loss and takes a new snapshot")

    with up.lakehouse.connect(read_only=True) as con:
        losses = con.execute("SELECT count(*) FROM bronze._cdc_slot_status "
                             "WHERE action = 'resnapshot' AND wal_status = 'lost'").fetchone()[0]
    up.expect(losses >= 1, "the loss is recorded in bronze._cdc_slot_status")
    up.expect(up.run("slot-status").returncode == 0, "slot-status passes again after the new snapshot")

    summary["seconds"] = round(time.monotonic() - started, 1)
    summary["result"] = "passed"
    up.SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    up.SUMMARY.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
