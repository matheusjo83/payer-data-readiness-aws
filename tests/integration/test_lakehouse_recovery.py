"""Failures of communication on the object-storage path, with upstream's own loader and engine (0.8-111, D-125).

SIMULATED: DuckDB and DuckLake are real; the bucket is moto and PostgreSQL is a local container. Nothing here says how S3
or Fargate behave: docs/30-object-storage-recovery.md lists what only a real test can show (T2, T6, T7, T12).

Needs PDR_INTEGRATION=1, PDR_TEST_CATALOG_ADMIN (superuser, dbname=postgres), PDR_TEST_S3_ENDPOINT and, for the change
capture, PDR_TEST_DRILL_LEGACY (upstream's legacy image) and tools/upstream/prepare.sh.
"""

from __future__ import annotations

import ast
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "adapters"), str(ROOT / "tests/integration")]
UPSTREAM = Path(os.environ.get("PDR_TEST_UPSTREAM", ROOT / ".build" / "upstream"))
ENABLED = os.environ.get("PDR_INTEGRATION") == "1" and bool(os.environ.get("PDR_TEST_CATALOG_ADMIN"))
KEYS = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_DEFAULT_REGION": "us-east-1"}  # moto's, never real
PRELUDE = "import sys; sys.path.insert(0, 'ingestion'); from common import connect; con = connect()\n"


def params(dsn: str) -> dict:
    return dict(t.split("=", 1) for t in dsn.split())


@unittest.skipUnless(ENABLED, "set PDR_INTEGRATION=1 and PDR_TEST_CATALOG_ADMIN")
class RecoveryCase(unittest.TestCase):
    def setUp(self):
        import boto3
        import psycopg
        from commit_proxy import CommitProxy
        admin = os.environ["PDR_TEST_CATALOG_ADMIN"]
        self.db = f"pdr_rec_{uuid.uuid4().hex[:8]}"
        self.admin = psycopg.connect(admin, autocommit=True)
        self.admin.execute(f"CREATE DATABASE {self.db}")
        self.addCleanup(lambda: (self.admin.execute(f"DROP DATABASE {self.db} WITH (FORCE)"), self.admin.close()))
        self.dsn = admin.replace("dbname=postgres", f"dbname={self.db}") + " sslmode=disable"
        host = params(admin)
        self.proxy = CommitProxy(host["host"], int(host["port"]))
        self.addCleanup(self.proxy.close)
        self.through_proxy = self.dsn.replace(f"port={host['port']}", f"port={self.proxy.port}")
        self.endpoint = os.environ["PDR_TEST_S3_ENDPOINT"]
        self.s3 = boto3.client("s3", endpoint_url=f"http://{self.endpoint}", region_name="us-east-1",
                               **{k.lower(): v for k, v in KEYS.items() if "KEY" in k})
        self.bucket = "pdr-rec-" + uuid.uuid4().hex[:8]
        self.s3.create_bucket(Bucket=self.bucket)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def env(self, dsn: str | None = None, **more) -> dict:
        return {"PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]]), "HOME": os.environ["HOME"],
                "LAKEHOUSE_CATALOG": dsn or self.dsn, "LAKEHOUSE_DATA_PATH": f"s3://{self.bucket}/lake",
                "LAKEHOUSE_S3_ENDPOINT": self.endpoint, "PDR_PLATFORM": "aws", "PDR_UPSTREAM_DIR": str(UPSTREAM),
                "PDR_RESULTS_DIR": str(self.tmp / "results"), "PDR_PYTHON": sys.executable, **KEYS, **more}

    def sql(self, code: str, dsn: str | None = None, **more) -> subprocess.CompletedProcess:
        """Python lines with upstream's own connection as `con`, in a process of their own."""
        return subprocess.run([sys.executable, "-c", PRELUDE + code], cwd=UPSTREAM, env=self.env(dsn, **more),
                              capture_output=True, text=True, timeout=120)

    def ok(self, code: str, **kw) -> str:
        r = self.sql(code, **kw)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return (r.stdout.strip().splitlines() or [""])[-1]  # a long query draws its progress first

    def report(self, footers: bool = True) -> dict:
        from pdr_adapters import lakehouse_check
        return lakehouse_check.inspect(self.dsn, f"s3://{self.bucket}/lake", self.s3, footers)

    def keys(self) -> list[str]:
        pages = self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket)
        return [o["Key"] for page in pages for o in page.get("Contents", [])]


ROWS = "con.execute(\"CREATE OR REPLACE TABLE bronze.t AS SELECT range AS id, 'v' || range AS v FROM range({n})\")\n"
SUM = "print(con.execute('SELECT count(v), sum(id), count(DISTINCT id) FROM bronze.t').fetchone())"


class CommitTest(RecoveryCase):
    def setUp(self):
        super().setUp()
        self.ok(ROWS.format(n=5000))
        self.assertTrue(self.report()["ok"])

    def test_t2_lost_before_the_server_nothing_happened(self):
        self.proxy.arm("before")
        r = self.sql("con.execute(\"INSERT INTO bronze.t SELECT range + 5000, 'x' FROM range(5000)\")", self.through_proxy)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.proxy.lost, 1)
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.ok(SUM), "(5000, 12497500, 5000)")

    def test_t2_lost_after_the_server_the_check_sees_what_a_count_does_not(self):
        self.proxy.arm("after")
        r = self.sql("con.execute(\"INSERT INTO bronze.t SELECT range + 5000, 'x' FROM range(5000)\")", self.through_proxy)
        self.assertNotEqual(r.returncode, 0)  # the client was told that it failed
        self.assertEqual(self.proxy.lost, 1)
        report = self.report()
        self.assertEqual(report["missing"], {"bronze.t": 1})
        # the planted trap: the count comes from the catalog and hides the loss
        self.assertEqual(self.ok("print(con.execute('SELECT count(*) FROM bronze.t').fetchone()[0])"), "10000")
        self.assertNotEqual(self.sql(SUM).returncode, 0)
        # a table that is written whole is repaired by writing it again, with exact data
        self.ok(ROWS.format(n=10000))
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["missing_old_versions"], 1)  # the damaged version stays in the history
        self.assertEqual(self.ok(SUM), "(10000, 49995000, 10000)")

    def test_t1_a_file_removed_changed_or_unknown(self):
        key = next(k for k in self.keys())
        body = self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=body[:-1])
        self.assertEqual(self.report(False)["wrong_size"], {"bronze.t": 1})
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=body[:-8] + b"\0" * 8)  # the same size
        self.assertEqual(self.report()["wrong_footer"], ["bronze.t"])
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=body)
        self.s3.put_object(Bucket=self.bucket, Key="lake/bronze/t/left-over.parquet", Body=b"x")  # T11
        report = self.report()
        self.assertTrue(report["ok"])
        self.assertEqual(report["unreferenced"], ["bronze/t/left-over.parquet"])
        self.assertIn("lake/bronze/t/left-over.parquet", self.keys())  # reported, never deleted
        self.s3.delete_object(Bucket=self.bucket, Key=key)
        self.assertEqual(self.report()["missing"], {"bronze.t": 1})

    def test_t3_the_same_load_twice(self):
        self.ok(ROWS.format(n=5000))
        self.assertEqual(self.ok(SUM), "(5000, 12497500, 5000)")
        self.assertTrue(self.report()["ok"])

    def test_t4_killed_in_the_middle_then_again(self):
        code = PRELUDE + "print('ready', flush=True)\n" + ROWS.format(n=30_000_000)
        p = subprocess.Popen([sys.executable, "-c", code], cwd=UPSTREAM, env=self.env(), stdout=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline().strip(), "ready")
        time.sleep(0.7)
        p.send_signal(signal.SIGKILL)
        p.wait()
        p.stdout.close()
        self.assertEqual(p.returncode, -signal.SIGKILL, "it had already ended: make the load larger")
        self.assertTrue(self.report()["ok"])
        self.assertEqual(self.ok(SUM), "(5000, 12497500, 5000)")  # the version from before
        self.ok(ROWS.format(n=6000))
        self.assertEqual(self.ok(SUM), "(6000, 17997000, 6000)")

    def test_t8_two_writers_at_the_same_time(self):
        insert = "con.execute(\"INSERT INTO bronze.t SELECT range + {base}, 'x' FROM range(5000)\")"
        results = []
        ts = [threading.Thread(target=lambda b=b: results.append((b, self.sql(insert.format(base=b)).returncode))) for b in (10000, 20000)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        won = [b for b, code in results if code == 0]
        self.assertTrue(won, results)
        rows, _, distinct = ast.literal_eval(self.ok(SUM))
        self.assertEqual((rows, distinct), (5000 + 5000 * len(won),) * 2)  # each one whole, or not at all
        self.assertTrue(self.report()["ok"])

    def test_t6_a_large_first_write_goes_up_in_parts(self):
        """DuckDB sends one request up to 80 MB a file (800 GB in 10,000 parts, its default): smaller tests never see parts."""
        self.ok("con.execute(\"CREATE TABLE bronze.big AS SELECT range AS id, md5(range::VARCHAR) AS v FROM range(4000000)\")")
        report = self.report()
        self.assertTrue(report["ok"], report)
        big = [self.s3.head_object(Bucket=self.bucket, Key=k) for k in self.keys() if "/big/" in k]
        self.assertGreater(sum(b["ContentLength"] for b in big), 100 * 2**20)
        self.assertTrue(any("-" in b["ETag"] for b in big), "none went up in parts: the test shows nothing")
        self.assertEqual(self.ok("print(con.execute('SELECT count(v), count(DISTINCT v) FROM bronze.big').fetchone())"), "(4000000, 4000000)")

    def test_t7_t10_the_bucket_out_of_reach_during_a_write(self):
        from commit_proxy import CommitProxy
        host, port = self.endpoint.split(":")
        s3_proxy = CutProxy(host, int(port), after=100 * 2**20)
        self.addCleanup(s3_proxy.close)
        self.assertIsInstance(self.proxy, CommitProxy)
        r = self.sql("con.execute(\"CREATE TABLE bronze.big AS SELECT range AS id, md5(range::VARCHAR) AS v FROM range(4000000)\")",
                     LAKEHOUSE_S3_ENDPOINT=f"127.0.0.1:{s3_proxy.port}")
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(s3_proxy.was_cut)
        self.assertFalse([k for k in self.keys() if "/big/" in k], "an upload that did not end is not an object")
        self.assertTrue(self.report()["ok"])
        self.assertEqual(self.ok(SUM), "(5000, 12497500, 5000)")
        # What it leaves is only seen by another call, and is paid for: the bucket's rule removes it after a day (T12).
        self.assertTrue(self.s3.list_multipart_uploads(Bucket=self.bucket).get("Uploads"), "no upload was open: the test shows nothing")


class CutProxy:
    """Forwards bytes, until `after` of them went up; then nothing answers any more."""

    def __init__(self, host: str, port: int, after: int):
        import socket
        self.upstream, self.after, self.sent, self.was_cut = (host, port), after, 0, False
        self.socks: list = []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, args=(socket,), daemon=True).start()

    def _accept(self, socket) -> None:
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            up = socket.create_connection(self.upstream)
            self.socks += [client, up]
            for a, b, count in ((client, up, True), (up, client, False)):
                threading.Thread(target=self._pipe, args=(a, b, count), daemon=True).start()

    def _pipe(self, a, b, count) -> None:
        try:
            while data := a.recv(65536):
                if count:
                    self.sent += len(data)
                    if self.sent > self.after:
                        self.was_cut = True
                        self.close()
                        return
                b.sendall(data)
        except OSError:
            pass
        for s in (a, b):
            s.close()

    def close(self) -> None:
        import socket
        self.server.close()
        for s in self.socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class StepTest(RecoveryCase):
    """The same through `pdr-step`: what the state machine sees."""

    def setUp(self):
        super().setUp()
        self.up = self.tmp / "upstream"
        self.up.mkdir()
        (self.up / "ingestion").symlink_to(UPSTREAM / "ingestion")

    def step(self, name: str, body: str, dsn: str | None = None, **more):
        (self.up / "Makefile").write_text(f"{name}:\n\t@$(PY) -c '{body}'\n")
        r = subprocess.run([sys.executable, str(ROOT / "adapters/bin/pdr-step"), name], capture_output=True, text=True, timeout=120,
                           env=self.env(dsn, PDR_UPSTREAM_DIR=str(self.up), **more))
        return r, json.loads((self.tmp / "results" / f"{name}.json").read_text())

    LOAD = ('import sys; sys.path.insert(0, "ingestion"); from common import connect; '
            'connect().execute("CREATE OR REPLACE TABLE bronze.t AS SELECT range AS id FROM range(5000)")')

    def test_the_failure_and_its_repair_are_both_recorded(self):
        self.proxy.arm("after")
        r, first = self.step("dbt", self.LOAD, self.through_proxy)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(first["lakehouse"]["after"]["missing"], {"bronze.t": 1})
        self.assertIn("missing", r.stderr)
        r, second = self.step("dbt", self.LOAD, self.through_proxy)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(second["lakehouse"]["repaired"], ["bronze.t"])
        self.assertNotIn("error", second["lakehouse"]["after"])

    def test_a_step_that_ends_well_on_a_broken_lakehouse_fails(self):
        self.step("dbt", self.LOAD)
        self.s3.delete_object(Bucket=self.bucket, Key=self.keys()[0])
        r, record = self.step("dbt", "pass")
        self.assertEqual((r.returncode, record["upstream_exit_code"]), (1, 0))

    def test_t9_the_lock_connection_lost_stops_the_build(self):
        threading.Timer(2.5, self.proxy.cut).start()
        started = time.monotonic()
        r, record = self.step("dbt", "import time; time.sleep(60)", self.through_proxy, PDR_LOCK_CHECK_SECONDS="0.5")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("lock was lost", r.stderr)
        self.assertLess(time.monotonic() - started, 30)
        self.assertNotEqual(record["upstream_exit_code"], 0)


@unittest.skipUnless(ENABLED and os.environ.get("PDR_TEST_DRILL_LEGACY"), "set PDR_TEST_DRILL_LEGACY")
class ChangeCaptureTest(RecoveryCase):
    """T5: upstream's change capture, unchanged, through `pdr-step cdc-sync`."""

    def setUp(self):
        import psycopg
        super().setUp()
        server = os.environ["PDR_TEST_DRILL_LEGACY"]
        self.legacy_db = f"pdr_rec_{uuid.uuid4().hex[:8]}"
        own = psycopg.connect(server, autocommit=True)
        own.execute(f"CREATE DATABASE {self.legacy_db}")
        self.legacy_dsn = server.replace(f"dbname={params(server)['dbname']}", f"dbname={self.legacy_db}")
        self.legacy = psycopg.connect(self.legacy_dsn, autocommit=True)
        self.legacy.execute((UPSTREAM / "legacy_db/init/01_schema.sql").read_text())

        def drop():
            self.legacy.execute("SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots WHERE database = current_database()")
            self.legacy.close()
            own.execute(f"DROP DATABASE {self.legacy_db} WITH (FORCE)")
            own.close()
        self.addCleanup(drop)
        self.providers(0, 200)
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stderr[-800:])

    def providers(self, start: int, n: int) -> None:
        self.legacy.execute("INSERT INTO prv SELECT 'P' || i, i::text, 'n' || i, '1', 'NY', now() FROM generate_series(%s::int, %s::int) i",
                            [start, start + n - 1])

    def sync(self, dsn: str | None = None, step: str = "cdc-sync"):
        r = subprocess.run([sys.executable, str(ROOT / "adapters/bin/pdr-step"), step], capture_output=True, text=True, timeout=120,
                           env=self.env(dsn, LEGACY_PG_DSN=self.legacy_dsn))
        self.record = json.loads((self.tmp / "results" / f"{step}.json").read_text())
        return r

    def captured(self) -> tuple:
        return ast.literal_eval(self.ok("print(con.execute('SELECT count(prv_nm), count(DISTINCT prv_id) FROM bronze.legacy_prv_changes').fetchone())"))

    def test_repeating_and_conflicts_lose_nothing(self):
        self.providers(1000, 50)
        self.assertEqual(self.sync().returncode, 0)
        self.assertEqual(self.sync().returncode, 0)  # nothing new
        self.assertEqual(self.captured(), (250, 250))

    def test_lost_before_the_server_the_retry_brings_the_same_changes(self):
        self.providers(1000, 50)
        self.proxy.arm("before")
        self.assertNotEqual(self.sync(self.through_proxy).returncode, 0)
        self.assertEqual(self.proxy.lost, 1)
        self.assertEqual(self.sync().returncode, 0)
        self.assertEqual(self.captured(), (250, 250))

    def test_lost_after_the_server_stops_the_retry_and_a_new_initial_load_recovers(self):
        self.providers(1000, 50)
        self.proxy.arm("after")
        self.assertNotEqual(self.sync(self.through_proxy).returncode, 0)
        self.assertEqual(self.proxy.lost, 1)
        self.assertEqual(self.record["lakehouse"]["after"]["missing"], {"bronze.legacy_prv_changes": 1})
        self.providers(2000, 50)
        # Without the check: upstream's loader ends well, goes on from the new position, and the 50 changes stay lost.
        bare = subprocess.run([sys.executable, "ingestion/cdc_legacy.py", "sync"], cwd=UPSTREAM, capture_output=True, text=True,
                              timeout=60, env=self.env(LEGACY_PG_DSN=self.legacy_dsn))
        self.assertEqual(bare.returncode, 0, bare.stderr[-800:])
        self.assertEqual(self.report()["missing"], {"bronze.legacy_prv_changes": 1})
        r = self.sync()
        self.assertEqual(r.returncode, 1)
        self.assertIn("Run cdc-snapshot", r.stderr)
        self.assertNotIn("upstream_exit_code", self.record)  # it did not start
        self.assertEqual(self.sync(step="cdc-snapshot").returncode, 0)
        self.assertEqual(self.record["lakehouse"]["repaired"], ["bronze.legacy_prv_changes"])
        self.assertEqual(self.captured(), (300, 300))
        self.providers(3000, 20)
        self.assertEqual(self.sync().returncode, 0)
        self.assertEqual(self.captured(), (320, 320))


if __name__ == "__main__":
    unittest.main()
