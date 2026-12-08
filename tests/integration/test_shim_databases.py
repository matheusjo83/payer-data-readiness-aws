"""Upstream v3.5.0's own benchmark functions, unmodified, through the docker shim (D-27), against
two PostgreSQL 16 servers reached as non-superuser roles (as on RDS) and the moto S3 emulator.

Needs (skipped unless PDR_INTEGRATION=1):
  PDR_TEST_LEGACY_ADMIN, PDR_TEST_CATALOG_ADMIN  superuser DSNs of the two servers, used only to
                                                 create the roles and databases of the test
                                                 (legacy server with wal_level=logical)
  PDR_TEST_S3_ENDPOINT                           moto server (host:port)
  psql on PATH; tools/upstream/prepare.sh run; duckdb, boto3 (tools/requirements-dev.txt).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / ".build" / "upstream"
SHIM_BIN = ROOT / "adapters" / "bin"
ENABLED = os.environ.get("PDR_INTEGRATION") == "1"
EMULATOR_CREDENTIALS = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}

# Roles like RDS's master user: no superuser; REPLICATION for logical decoding (rds_replication).
LEGACY_ROLE, CATALOG_ROLE, PASSWORD = "pdr_legacy_app", "pdr_lakehouse_app", "pdr_test_only"


def admin(dsn: str, sql: str, db: str | None = None) -> str:
    target = dsn if db is None else dsn.replace("dbname=postgres", f"dbname={db}")
    r = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", target, "-Atc", sql],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise AssertionError(f"admin SQL failed: {r.stderr}")
    return r.stdout.strip()


def app_dsn(admin_dsn: str, db: str, role: str) -> str:
    host = dict(t.split("=", 1) for t in admin_dsn.split())
    return f"host={host['host']} port={host['port']} dbname={db} user={role} password={PASSWORD}"


def upstream_call(code: str, env: dict) -> subprocess.CompletedProcess:
    """Run Python against the unmodified upstream modules, with the shim first on PATH."""
    prelude = (f"import sys; sys.path[:0] = [{str(UPSTREAM / 'scripts')!r}, {str(UPSTREAM / 'ingestion')!r}]\n"
               "import json, scale_benchmark as sb\n")
    return subprocess.run([sys.executable, "-I", "-c", prelude + code], env=env, cwd=UPSTREAM,
                          capture_output=True, text=True, timeout=600)


@unittest.skipUnless(ENABLED, "set PDR_INTEGRATION=1 (needs two PostgreSQL servers, moto, psql)")
class ShimDatabasesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import boto3

        cls.legacy_admin = os.environ["PDR_TEST_LEGACY_ADMIN"]
        cls.catalog_admin = os.environ["PDR_TEST_CATALOG_ADMIN"]
        for dsn, role, db, extra in ((cls.legacy_admin, LEGACY_ROLE, "payer_legacy", "REPLICATION"),
                                     (cls.catalog_admin, CATALOG_ROLE, "lakehouse", "")):
            admin(dsn, f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
            admin(dsn, f"DROP ROLE IF EXISTS {role}")
            admin(dsn, f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE {extra} "
                       f"PASSWORD '{PASSWORD}'")
            admin(dsn, f"CREATE DATABASE {db} OWNER {role}")
        cls.endpoint = os.environ["PDR_TEST_S3_ENDPOINT"]
        cls.bucket = "pdr-shim-" + uuid.uuid4().hex[:8]
        cls.s3 = boto3.client("s3", endpoint_url=f"http://{cls.endpoint}", region_name="us-east-1",
                              **{k.lower(): v for k, v in EMULATOR_CREDENTIALS.items()})
        cls.s3.create_bucket(Bucket=cls.bucket)
        cls.legacy = app_dsn(cls.legacy_admin, "payer_legacy", LEGACY_ROLE)
        cls.catalog = app_dsn(cls.catalog_admin, "lakehouse", CATALOG_ROLE)
        cls.env = {
            # The shim's python3 must be the one with boto3 (in the image it is the only one).
            "PATH": os.pathsep.join([str(SHIM_BIN), str(Path(sys.executable).parent), os.environ["PATH"]]), "HOME": os.environ.get("HOME", "/tmp"),
            "PDR_PLATFORM": "aws", "PDR_UPSTREAM_DIR": str(UPSTREAM),
            "LEGACY_PG_DSN": cls.legacy, "LAKEHOUSE_CATALOG": cls.catalog,
            "LAKEHOUSE_DATA_PATH": f"s3://{cls.bucket}/run/", "LAKEHOUSE_S3_ENDPOINT": cls.endpoint,
            "AWS_DEFAULT_REGION": "us-east-1", **EMULATOR_CREDENTIALS,
        }

    def app(self, dsn: str, sql: str) -> str:
        r = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", dsn, "-Atc", sql],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_1_fresh_environment_resets_without_superuser(self):
        # A used environment: legacy data and a logical slot, catalog tables, lakehouse objects.
        self.app(self.legacy, "CREATE TABLE IF NOT EXISTS pln (pln_id varchar(10)); INSERT INTO pln VALUES ('x')")
        self.app(self.legacy, "SELECT pg_create_logical_replication_slot('lakehouse_cdc', 'test_decoding')")
        self.app(self.catalog, "CREATE SCHEMA IF NOT EXISTS ducklake_meta; CREATE TABLE ducklake_meta.t (i int)")
        self.s3.put_object(Bucket=self.bucket, Key="run/main/t/a.parquet", Body=b"x")
        self.s3.put_object(Bucket=self.bucket, Key="other/keep.parquet", Body=b"x")

        r = upstream_call("sb.fresh_environment(); print('done')", self.env)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)

        self.assertEqual(self.app(self.legacy, "select count(*) from pg_replication_slots"), "0")
        self.assertEqual(self.app(self.legacy, "select count(*) from pln"), "0")
        tables = self.app(self.legacy, "select count(*) from pg_tables where schemaname = 'public'")
        self.assertGreater(int(tables), 5, "upstream's legacy_db/init schema applied")
        self.assertEqual(self.app(self.catalog, "select count(*) from pg_namespace where nspname = 'ducklake_meta'"), "0")
        keys = [o["Key"] for o in self.s3.list_objects_v2(Bucket=self.bucket).get("Contents", [])]
        self.assertEqual(keys, ["other/keep.parquet"], "only the data path's prefix is cleared")

    def test_2_legacy_rows_through_exec_psql(self):
        r = upstream_call("print(json.dumps(sb.legacy_rows()))", self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(set(rows), {"mbr_mstr", "elig_span", "prv", "clm_hdr", "clm_ln", "pa_req", "mbr_cnsnt"})

    def test_3_sizes_need_pg_monitor(self):
        """Finding kept on record: upstream's legacy_wal_mb reads pg_ls_waldir(), which needs
        pg_monitor (or superuser). Whether RDS's master user has it is verified on AWS (R-02)."""
        admin(self.legacy_admin, f"REVOKE pg_monitor FROM {LEGACY_ROLE}")
        r = upstream_call("print(json.dumps(sb.sizes()))", self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("pg_ls_waldir", r.stderr)
        admin(self.legacy_admin, f"GRANT pg_monitor TO {LEGACY_ROLE}")
        r = upstream_call("print(json.dumps(sb.sizes()))", self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        sizes = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertGreater(sizes["legacy_db_mb"], 0)
        self.assertGreater(sizes["lakehouse_catalog_mb"], 0)

    def test_4_sampler_tolerates_no_stats(self):
        code = ("import time\ns = sb.DockerSampler(); s.step = 'x'; s.start(); time.sleep(2.5); s.stop()\n"
                "print(json.dumps(s.summary('x')))")
        r = upstream_call(code, self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), {})

    def test_5_sizes_measure_the_s3_prefix_at_the_same_moment(self):
        """Upstream's own sizes() reads 0 MB on S3 (kept on record); the shim measures the prefix
        when sizes() asks the catalog's size and records it as a platform fact."""
        import tempfile
        admin(self.legacy_admin, f"GRANT pg_monitor TO {LEGACY_ROLE}")
        for key, size in (("run/main/a/x.parquet", 3 * 2 ** 20), ("run/main/b/y.parquet", 2 ** 20),
                          ("run/main/b/note.json", 10)):
            self.s3.put_object(Bucket=self.bucket, Key=key, Body=b"0" * size)
        self.s3.put_object(Bucket=self.bucket, Key="elsewhere/z.parquet", Body=b"0" * 2 ** 20)
        with tempfile.TemporaryDirectory() as d:
            facts = Path(d) / "facts.jsonl"
            r = upstream_call("print(json.dumps(sb.sizes()))", dict(self.env, PDR_PLATFORM_FACTS=str(facts)))
            self.assertEqual(r.returncode, 0, r.stderr)
            sizes = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertEqual((sizes["lakehouse_parquet_mb"], sizes["lakehouse_parquet_files"]), (0.0, 0))
            fact = json.loads(facts.read_text().splitlines()[-1])
        self.assertEqual(fact["fact"], "lakehouse_object_storage")
        self.assertEqual((fact["lakehouse_parquet_mb"], fact["lakehouse_parquet_files"], fact["objects"]),
                         (4.0, 2, 3))

    def test_6_reset_clears_more_than_one_delete_batch(self):
        for i in range(1005):
            self.s3.put_object(Bucket=self.bucket, Key=f"run/many/{i}.parquet", Body=b"x")
        r = subprocess.run(["docker", "compose", "rm", "--stop", "--force", "--volumes", "lakehouse-catalog"],
                           env=self.env, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        left = self.s3.list_objects_v2(Bucket=self.bucket, Prefix="run/").get("KeyCount", 0)
        self.assertEqual(left, 0)


if __name__ == "__main__":
    unittest.main()
