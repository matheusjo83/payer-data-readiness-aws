"""Integration test of the object-storage patches (D-33) against PostgreSQL 16 and moto S3.

Needs: tools/upstream/fetch.sh and prepare.sh run; a DuckLake catalog database reachable through
PDR_TEST_CATALOG (libpq string); a moto server at PDR_TEST_S3_ENDPOINT (host:port); duckdb,
dbt-duckdb and boto3 from tools/requirements-dev.txt. Skipped unless PDR_INTEGRATION=1.
Each test writes under its own prefix and its own schema, so the order does not matter.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATCHED = ROOT / ".build" / "upstream"
PRISTINE = ROOT / ".upstream"
ENABLED = os.environ.get("PDR_INTEGRATION") == "1"
# Fixed dummy credentials accepted by the local moto emulator; never real keys.
EMULATOR_CREDENTIALS = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}


def run_lakehouse(lakehouse_py: Path, env: dict, cwd: Path, table: str) -> subprocess.CompletedProcess:
    """Import lakehouse.py in a fresh interpreter, create a table, print its row count."""
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('lakehouse', sys.argv[1])\n"
        "lh = importlib.util.module_from_spec(spec); spec.loader.exec_module(lh)\n"
        "con = lh.connect()\n"
        f"con.execute('CREATE OR REPLACE TABLE {table} AS SELECT range AS id FROM range(1000)')\n"
        f"print(con.execute('SELECT count(*) FROM {table}').fetchone()[0])\n"
    )
    return subprocess.run([sys.executable, "-I", "-c", code, str(lakehouse_py)], env=env, cwd=cwd,
                          capture_output=True, text=True, timeout=300)


@unittest.skipUnless(ENABLED, "set PDR_INTEGRATION=1 (needs PostgreSQL and moto)")
class ObjectStoragePatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import boto3

        cls.endpoint = os.environ["PDR_TEST_S3_ENDPOINT"]
        cls.bucket = "pdr-it-" + uuid.uuid4().hex[:8]
        cls.s3 = boto3.client("s3", endpoint_url=f"http://{cls.endpoint}", region_name="us-east-1",
                              **{name.lower(): value for name, value in EMULATOR_CREDENTIALS.items()})
        cls.s3.create_bucket(Bucket=cls.bucket)
        cls.base_env = {
            "PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"),
            "LAKEHOUSE_CATALOG": os.environ["PDR_TEST_CATALOG"],
            **EMULATOR_CREDENTIALS, "AWS_DEFAULT_REGION": "us-east-1",
        }

    def keys(self, prefix: str) -> list[str]:
        return [o["Key"] for o in self.s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix).get("Contents", [])]

    def test_patched_writes_parquet_to_s3(self):
        prefix = f"lh-{uuid.uuid4().hex[:6]}"
        env = dict(self.base_env, LAKEHOUSE_DATA_PATH=f"s3://{self.bucket}/{prefix}/",
                   LAKEHOUSE_S3_ENDPOINT=self.endpoint)
        with tempfile.TemporaryDirectory() as cwd:
            r = run_lakehouse(PATCHED / "ingestion" / "lakehouse.py", env, Path(cwd), "it_s3")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "1000")
            self.assertFalse((Path(cwd) / "s3:").exists(), "nothing may be written locally")
        self.assertTrue(any(k.endswith(".parquet") for k in self.keys(prefix + "/")))

    def test_patched_local_path_unchanged(self):
        with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory() as cwd:
            env = dict(self.base_env, LAKEHOUSE_DATA_PATH=data)
            r = run_lakehouse(PATCHED / "ingestion" / "lakehouse.py", env, Path(cwd), "it_local")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(list(Path(data).rglob("*.parquet"))), 1)

    def test_unpatched_upstream_silently_writes_locally(self):
        """Negative result kept on record (D-33): without the patch nothing reaches S3."""
        prefix = f"np-{uuid.uuid4().hex[:6]}"
        env = dict(self.base_env, LAKEHOUSE_DATA_PATH=f"s3://{self.bucket}/{prefix}/")
        with tempfile.TemporaryDirectory() as cwd:
            r = run_lakehouse(PRISTINE / "ingestion" / "lakehouse.py", env, Path(cwd), "it_unpatched")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(list((Path(cwd) / "s3:").rglob("*.parquet")), "expected the local s3: directory")
        self.assertEqual(self.keys(prefix + "/"), [])

    def test_dbt_s3_emulator_target(self):
        prefix = f"dbt-{uuid.uuid4().hex[:6]}"
        with tempfile.TemporaryDirectory() as project:
            p = Path(project)
            shutil.copy(PATCHED / "dbt" / "profiles.yml", p / "profiles.yml")
            (p / "dbt_project.yml").write_text(
                "name: payer_data_readiness\nversion: '1.0'\nprofile: payer_data_readiness\nconfig-version: 2\n")
            (p / "models").mkdir()
            (p / "models" / "it_dbt.sql").write_text(
                "{{ config(materialized='table') }} select range as id from range(500)")
            env = dict(self.base_env, DBT_TARGET="s3_emulator", LAKEHOUSE_S3_ENDPOINT=self.endpoint,
                       LAKEHOUSE_DATA_PATH=f"s3://{self.bucket}/{prefix}/")
            dbt = Path(sys.executable).with_name("dbt")
            r = subprocess.run([str(dbt), "run", "--profiles-dir", project, "--project-dir", project],
                               env=env, cwd=project, capture_output=True, text=True, timeout=600)
            self.assertEqual(r.returncode, 0, r.stdout[-2000:])
        self.assertTrue(any(k.endswith(".parquet") for k in self.keys(prefix + "/")))


if __name__ == "__main__":
    unittest.main()
