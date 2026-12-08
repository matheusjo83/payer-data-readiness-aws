"""The slot check Lambda handler (ADR 0003) with upstream's own check_slot against PostgreSQL.

Needs PDR_INTEGRATION=1, PDR_TEST_LEGACY_ADMIN (superuser DSN, dbname=postgres, of a server with
wal_level=logical), psycopg and duckdb (imported by upstream's module), and the prepared upstream.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENABLED = os.environ.get("PDR_INTEGRATION") == "1"
DB = "pdr_slot_lambda_it"


def run_handler(dsn: str) -> subprocess.CompletedProcess:
    """A fresh interpreter per call: upstream's module reads the DSN at import."""
    code = ("import json, sys; sys.path.insert(0, sys.argv[1]); import handler\n"
            "try:\n    print('RESULT' + json.dumps(handler.handler({}, None)))\n"
            "except handler.SlotAlert as a:\n    print('ALERT' + str(a)); sys.exit(1)\n")
    env = {**os.environ, "LEGACY_PG_DSN": dsn, "PDR_UPSTREAM_INGESTION": str(ROOT / ".build" / "upstream" / "ingestion"),
           "PYTHONPATH": str(ROOT / "adapters")}
    return subprocess.run([sys.executable, "-c", code, str(ROOT / "infra" / "lambda" / "slot_check")],
                          env=env, capture_output=True, text=True, timeout=120)


@unittest.skipUnless(ENABLED, "set PDR_INTEGRATION=1 (needs PostgreSQL with logical decoding)")
class SlotCheckLambdaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        cls.admin = os.environ["PDR_TEST_LEGACY_ADMIN"]
        with psycopg.connect(cls.admin, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
            c.execute(f"CREATE DATABASE {DB}")
        cls.dsn = cls.admin.replace("dbname=postgres", f"dbname={DB}")

    @classmethod
    def tearDownClass(cls):
        import psycopg
        with psycopg.connect(cls.dsn, autocommit=True) as c:
            c.execute("SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots WHERE slot_name = 'lakehouse_cdc'")

    def test_1_missing_slot_is_an_alert(self):
        r = run_handler(self.dsn)
        self.assertEqual(r.returncode, 1, r.stderr)
        alert = json.loads(r.stdout.split("ALERT", 1)[1])
        self.assertEqual(alert["exit_code"], 1)
        self.assertIn("does not exist", " ".join(alert["output"]))

    def test_2_healthy_slot_passes(self):
        import psycopg
        with psycopg.connect(self.dsn, autocommit=True) as c:
            c.execute("SELECT pg_create_logical_replication_slot('lakehouse_cdc', 'test_decoding')")
        r = run_handler(self.dsn)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        result = json.loads(r.stdout.split("RESULT", 1)[1])
        self.assertEqual((result["exit_code"], result["threshold_mb"]), (0, 512))
        self.assertIn("OK", result["output"])
        self.assertNotIn("password", r.stdout)

    def test_3_a_login_role_without_privileges_is_enough(self):
        """Basis of A-27: the check reads pg_replication_slots, readable by any role."""
        import psycopg
        with psycopg.connect(self.dsn, autocommit=True) as c:
            c.execute("DROP ROLE IF EXISTS pdr_slot_check_it")
            c.execute("CREATE ROLE pdr_slot_check_it LOGIN PASSWORD 'slot-check-it' NOSUPERUSER NOREPLICATION")
        try:
            dsn = " ".join(p for p in self.dsn.split() if not p.startswith(("user=", "password=")))
            r = run_handler(f"{dsn} user=pdr_slot_check_it password=slot-check-it")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("OK", json.loads(r.stdout.split("RESULT", 1)[1])["output"])
        finally:
            with psycopg.connect(self.dsn, autocommit=True) as c:
                c.execute("DROP ROLE pdr_slot_check_it")


if __name__ == "__main__":
    unittest.main()
