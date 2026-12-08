"""Slot drill adapter (D-28) compared with upstream's drill on the same server and data.

Server: upstream's legacy image (PostgreSQL 16 + wal2json), started with upstream's settings
(max_slot_wal_keep_size=1GB) and its init SQL. Each drill writes about 1.1 GB of WAL.

Needs (skipped unless PDR_INTEGRATION=1 and PDR_TEST_DRILL_LEGACY set):
  PDR_TEST_DRILL_LEGACY   superuser DSN of that server's payer_legacy database (upstream's
                          own setup is a superuser: the reference drill runs as it)
  PDR_TEST_CATALOG_ADMIN  superuser DSN (dbname=postgres) of a catalog server
  psql on PATH; tools/upstream/prepare.sh run; upstream's psycopg and duckdb.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / ".build" / "upstream"
ENABLED = os.environ.get("PDR_INTEGRATION") == "1" and bool(os.environ.get("PDR_TEST_DRILL_LEGACY"))
APP_ROLE, APP_PASSWORD = "pdr_drill_app", "pdr_test_only"
CATALOG_DB = "pdr_drill_lakehouse"


def psql(dsn: str, sql: str) -> str:
    r = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", dsn, "-Atc", sql],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return r.stdout.strip()


@unittest.skipUnless(ENABLED, "set PDR_INTEGRATION=1 and PDR_TEST_DRILL_LEGACY")
class SlotDrillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.super_dsn = os.environ["PDR_TEST_DRILL_LEGACY"]
        params = dict(t.split("=", 1) for t in cls.super_dsn.split())
        cls.app_dsn = (f"host={params['host']} port={params['port']} dbname={params['dbname']} "
                       f"user={APP_ROLE} password={APP_PASSWORD}")
        catalog_admin = os.environ["PDR_TEST_CATALOG_ADMIN"]
        psql(catalog_admin, f"DROP DATABASE IF EXISTS {CATALOG_DB} WITH (FORCE)")
        psql(catalog_admin, f"CREATE DATABASE {CATALOG_DB}")
        cls.catalog = catalog_admin.replace("dbname=postgres", f"dbname={CATALOG_DB}")
        cls.data = tempfile.TemporaryDirectory()
        # A role like RDS's master user: REPLICATION (rds_replication), no superuser.
        psql(cls.super_dsn, f"DROP ROLE IF EXISTS {APP_ROLE}")
        psql(cls.super_dsn, f"CREATE ROLE {APP_ROLE} LOGIN REPLICATION PASSWORD '{APP_PASSWORD}'")
        # Small data, then the initial CDC snapshot that creates the slot (as `make ingest`).
        cls.upstream("legacy_db/seed/generate_legacy_data.py", "--members", "500", "--providers", "50",
                     "--claims", "2000", "--prior-auths", "300", dsn=cls.super_dsn, check=True)
        psql(cls.super_dsn, f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
        cls.upstream("ingestion/cdc_legacy.py", "sync", dsn=cls.super_dsn, check=True)

    @classmethod
    def tearDownClass(cls):
        cls.data.cleanup()

    @classmethod
    def env(cls, dsn: str) -> dict:
        return {"PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]]),
                "HOME": os.environ.get("HOME", "/tmp"), "LEGACY_PG_DSN": dsn,
                "LAKEHOUSE_CATALOG": cls.catalog, "LAKEHOUSE_DATA_PATH": cls.data.name,
                "PDR_UPSTREAM_DIR": str(UPSTREAM)}

    @classmethod
    def upstream(cls, script: str, *args: str, dsn: str, check: bool = False) -> subprocess.CompletedProcess:
        r = subprocess.run([sys.executable, script, *args], cwd=UPSTREAM, env=cls.env(dsn),
                           capture_output=True, text=True, timeout=900)
        if check and r.returncode != 0:
            raise AssertionError(f"{script} failed: {r.stdout[-2000:]}{r.stderr[-2000:]}")
        return r

    def summary(self) -> dict:
        return json.loads((UPSTREAM / "data" / "slot_drill.json").read_text())

    def assert_same_outcome(self, out: str, s: dict) -> None:
        for check in ("slot-status fails above the retained WAL threshold",
                      "the alert comes while the slot is still usable",
                      "slot-status fails on a lost slot", "sync recovers from a lost slot",
                      "the loss is recorded in bronze._cdc_slot_status",
                      "slot-status passes again after the new snapshot"):
            self.assertIn(f"ok: {check}", out)
        self.assertEqual(s["result"], "passed")
        self.assertGreater(s["alert"]["retained_mb"], s["threshold_mb"])
        self.assertLess(s["alert"]["retained_mb"], 1024, "the alert comes before the 1 GB cap")

    def test_1_upstream_drill_as_superuser(self):
        r = self.upstream("scripts/slot_drill.py", dsn=self.super_dsn)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        self.assert_same_outcome(r.stdout, self.summary())
        type(self).reference = self.summary()

    def test_2_upstream_drill_fails_without_superuser(self):
        """Negative result kept on record (R-02): why the adapter exists."""
        r = self.upstream("scripts/slot_drill.py", dsn=self.app_dsn)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("permission denied for function pg_switch_wal", r.stderr)

    def test_3_adapter_with_pg_checkpoint(self):
        psql(self.super_dsn, f"GRANT pg_checkpoint TO {APP_ROLE}")
        try:
            r = subprocess.run([sys.executable, "-m", "pdr_adapters.slot_drill"], cwd=UPSTREAM,
                               env=dict(self.env(self.app_dsn), PYTHONPATH=str(ROOT / "adapters")),
                               capture_output=True, text=True, timeout=900)
        finally:
            psql(self.super_dsn, f"REVOKE pg_checkpoint FROM {APP_ROLE}")
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        s = self.summary()
        self.assert_same_outcome(r.stdout, s)
        self.assertEqual(s["checkpoint_method"], "CHECKPOINT every 8 rounds")
        ref = getattr(type(self), "reference", None)
        if ref:  # same pace as upstream: 16 MB per round, CHECKPOINT every 8 rounds
            self.assertLessEqual(abs(s["alert"]["switches"] - ref["alert"]["switches"]), 1)
            self.assertEqual(s["lost_after_switches"], ref["lost_after_switches"])

    def test_4_adapter_with_server_checkpoints_through_pdr_step(self):
        with tempfile.TemporaryDirectory() as results:
            r = subprocess.run([str(ROOT / "adapters" / "bin" / "pdr-step"), "slot-drill"], cwd=UPSTREAM,
                               env=dict(self.env(self.app_dsn), PDR_PLATFORM="aws", PDR_RESULTS_DIR=results,
                                        PDR_PYTHON=sys.executable),
                               capture_output=True, text=True, timeout=1800)
            self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
            result = json.loads(Path(results, "slot-drill.json").read_text())
        self.assertEqual((result["exit_code"], result["variant"]), (0, "adapter (D-28)"))
        s = self.summary()
        self.assert_same_outcome(r.stdout, s)
        self.assertEqual(s["checkpoint_method"], "server checkpoints (max_wal_size, checkpoint_timeout)")


if __name__ == "__main__":
    unittest.main()
