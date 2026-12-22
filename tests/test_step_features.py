"""Unit tests of the DSN builder, the cgroup sampler, JSON logs and DAG task steps."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))

from pdr_adapters import environment, sampling
from pdr_adapters.step import LOCKED, STEPS, TASKS

STEP = ROOT / "adapters" / "bin" / "pdr-step"


class DsnTest(unittest.TestCase):
    def test_given_dsn_is_kept(self):
        env = {"LEGACY_PG_DSN": "host=x", "LEGACY_PG_HOST": "y"}
        self.assertEqual(environment.build_dsns(env), [])
        self.assertEqual(env["LEGACY_PG_DSN"], "host=x")

    def test_built_from_parts_with_tls(self):
        env = {"LEGACY_PG_HOST": "db.internal", "LEGACY_PG_USER": "pdr_admin",
               "LEGACY_PG_PASSWORD": "s3cr\\t#!", "PDR_PG_SSLROOTCERT": "/opt/certs/rds.pem"}
        self.assertEqual(environment.build_dsns(env), ["LEGACY_PG_DSN"])
        dsn = env["LEGACY_PG_DSN"]
        self.assertIn("dbname=payer_legacy", dsn)
        self.assertIn("sslmode=verify-full", dsn)
        self.assertIn("sslrootcert=/opt/certs/rds.pem", dsn)
        self.assertIn(r"password=s3cr\\t#!", dsn)
        self.assertNotIn("LAKEHOUSE_CATALOG", env)

    def test_require_without_root_certificate(self):
        env = {"LAKEHOUSE_CATALOG_HOST": "c", "LAKEHOUSE_CATALOG_USER": "u", "LAKEHOUSE_CATALOG_PASSWORD": "p"}
        environment.build_dsns(env)
        self.assertIn("sslmode=require", env["LAKEHOUSE_CATALOG"])
        self.assertIn("dbname=lakehouse", env["LAKEHOUSE_CATALOG"])

    def test_r1_dsn_fits_in_upstreams_sql_literal(self):
        """R-1 (2026-12-22): upstream writes ATTACH 'ducklake:postgres:{CATALOG}' and ATTACH '{PG_DSN}';
        a quoted value ends the literal. The built DSN has no single quote; DuckDB parses the ATTACH."""
        env = {"LAKEHOUSE_CATALOG_HOST": "catalog.internal", "LAKEHOUSE_CATALOG_USER": "lakehouse",
               "LAKEHOUSE_CATALOG_PASSWORD": "Ab1\\x!#$%", "LEGACY_PG_HOST": "legacy.internal",
               "LEGACY_PG_USER": "legacy", "LEGACY_PG_PASSWORD": "Zz9~^&*()"}
        environment.build_dsns(env)
        for name in ("LAKEHOUSE_CATALOG", "LEGACY_PG_DSN"):
            self.assertNotIn("'", env[name])
        try:
            import duckdb
        except ImportError:
            self.skipTest("duckdb not installed")
        con = duckdb.connect()
        for sql in (f"ATTACH 'ducklake:postgres:{env['LAKEHOUSE_CATALOG']}' AS lake (DATA_PATH 'x/')",
                    f"ATTACH '{env['LEGACY_PG_DSN']}' AS legacy (TYPE postgres, READ_ONLY)"):
            with self.assertRaises(duckdb.Error) as caught:  # no server: fails to connect, never to parse
                con.execute(sql)
            self.assertNotIn("Parser Error", str(caught.exception))

    def test_r1_values_the_sql_literal_cannot_carry_are_refused_unshown(self):
        for value in ("it's", "p w", "tab\there"):
            env = {"LEGACY_PG_HOST": "h", "LEGACY_PG_USER": "u", "LEGACY_PG_PASSWORD": value}
            with self.subTest(value=value), self.assertRaises(ValueError) as caught:
                environment.build_dsns(env)
            self.assertIn("LEGACY_PG_PASSWORD", str(caught.exception))
            self.assertNotIn(value, str(caught.exception))

    def test_dsn_is_understood_by_the_shim(self):
        from pdr_adapters.common import dsn_dbname
        env = {"LEGACY_PG_HOST": "h", "LEGACY_PG_USER": "u", "LEGACY_PG_PASSWORD": "p\\w"}
        environment.build_dsns(env)
        self.assertEqual(dsn_dbname(env["LEGACY_PG_DSN"]), "payer_legacy")

    def test_platform_facts_never_record_arns(self):
        facts = environment.platform_facts("cpu")
        self.assertNotIn("arn:", json.dumps(facts))
        self.assertIn("architecture", facts)


class SamplerTest(unittest.TestCase):
    def test_peak_and_mean_cpu_from_a_fake_cgroup(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "memory.current").write_text(str(100 * 2 ** 20))
            (root / "cpu.stat").write_text("usage_usec 0\nuser_usec 0\n")
            self.assertTrue(sampling.available(root))
            s = sampling.CgroupSampler(interval=0.1, root=root).start()
            time.sleep(0.35)
            (root / "memory.current").write_text(str(300 * 2 ** 20))
            (root / "cpu.stat").write_text("usage_usec 1000000\n")  # 1 CPU-second
            time.sleep(0.35)
            out = s.stop()
        self.assertEqual(out["peak_mem_mb"], 300.0)
        self.assertGreater(out["samples"], 3)
        self.assertGreater(out["mean_cpu_pct"], 0)

    def test_unavailable_without_files(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(sampling.available(Path(d)))


class TaskStepTest(unittest.TestCase):
    def test_dag_tasks_are_steps_and_builds_are_locked(self):
        self.assertTrue(set(TASKS) <= STEPS)
        self.assertIn("dbt-build", LOCKED)
        self.assertNotIn("slot-check", LOCKED)
        for name in ("cdc-sync", "load-fhir", "load-pbm", "load-terminology", "views-check", "dbt-build",
                     "dbt-coverage"):
            self.assertIn(name, TASKS)

    def test_task_runs_the_dag_command_with_json_logs(self):
        with tempfile.TemporaryDirectory() as d:
            up = Path(d) / "up"
            (up / "ingestion").mkdir(parents=True)
            (up / "Makefile").write_text("seed:\n\t@true\n")
            (up / "ingestion" / "cdc_legacy.py").write_text(
                "import sys\nprint('synced', sys.argv[1:])\nprint('warn', file=sys.stderr)\n")
            env = {**os.environ, "PDR_UPSTREAM_DIR": str(up), "PDR_RESULTS_DIR": str(Path(d) / "r"),
                   "PDR_LOG_FORMAT": "json", "PDR_DBT_LOCK": "off", "PDR_PYTHON": sys.executable}
            r = subprocess.run([str(STEP), "cdc-sync"], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = [json.loads(line) for line in r.stdout.splitlines()]
            messages = {(x.get("stream"), x.get("message")) for x in lines}
            self.assertIn(("stdout", "synced ['sync']"), messages)
            self.assertIn(("stderr", "warn"), messages)
            result = json.loads((Path(d) / "r" / "cdc-sync.json").read_text())
            self.assertIn("platform", result["platform_facts"]["local"])


if __name__ == "__main__":
    unittest.main()
