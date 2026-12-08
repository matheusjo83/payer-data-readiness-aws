"""The dbt build lock (ADR 0003) against PostgreSQL: one build at a time, the other exits 3.

Needs PDR_INTEGRATION=1, PDR_TEST_CATALOG (libpq string) and psycopg.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters"))
ENABLED = os.environ.get("PDR_INTEGRATION") == "1"


@unittest.skipUnless(ENABLED, "set PDR_INTEGRATION=1 (needs PostgreSQL and psycopg)")
class DbtLockTest(unittest.TestCase):
    def setUp(self):
        from pdr_adapters.lock import DbtBuildLock, LockBusy
        self.Lock, self.Busy = DbtBuildLock, LockBusy
        self.dsn = os.environ["PDR_TEST_CATALOG"]

    def test_second_holder_waits_then_gives_up(self):
        with self.Lock(self.dsn, wait_seconds=0):
            with self.assertRaises(self.Busy):
                self.Lock(self.dsn, wait_seconds=1, poll=0.2).__enter__()
        with self.Lock(self.dsn, wait_seconds=0) as again:  # released with the session
            self.assertEqual(again.waited, 0.0)

    def test_waiter_gets_the_lock_when_released(self):
        first = self.Lock(self.dsn, wait_seconds=0).__enter__()
        threading.Timer(1.0, lambda: first.__exit__(None, None, None)).start()
        with self.Lock(self.dsn, wait_seconds=10, poll=0.2) as second:
            self.assertGreaterEqual(second.waited, 0.8)

    def test_pdr_step_exits_3_while_another_build_runs(self):
        with tempfile.TemporaryDirectory() as d:
            up = Path(d)
            (up / "Makefile").write_text("dbt:\n\t@echo built\n")
            env = {**os.environ, "PDR_UPSTREAM_DIR": d, "PDR_RESULTS_DIR": str(up / "r"),
                   "LAKEHOUSE_CATALOG": self.dsn, "PDR_LOCK_WAIT_SECONDS": "1", "PDR_PYTHON": sys.executable}
            env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env["PATH"]])
            step = [sys.executable, str(ROOT / "adapters" / "bin" / "pdr-step"), "dbt"]
            with self.Lock(self.dsn, wait_seconds=0):
                started = time.monotonic()
                r = subprocess.run(step, env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 3, r.stderr)
                self.assertIn("held by another step", r.stderr)
                self.assertGreaterEqual(time.monotonic() - started, 1)
            r = subprocess.run(step, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
