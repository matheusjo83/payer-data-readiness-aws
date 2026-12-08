"""Memory facts kept apart (D-49): process peak, container limit, DuckDB's memory_limit."""

from __future__ import annotations

import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))
from pdr_adapters import memory  # noqa: E402

GIB = 1024 ** 3
# upstream v3.6.0's 30x release figures: peak 9,749 MiB; limit written as 10991MB on a ~15.7 GiB runner
BENCH = {"steps": [{"step": "seed", "peak_rss_mb": 300.0}, {"step": "dbt_full", "peak_rss_mb": 9749.0}],
         "machine": {"duckdb_memory_limit": "10991MB"}}


class ParseTest(unittest.TestCase):
    def test_duckdb_units(self):
        # measured with DuckDB 1.5.6: "10991MB" is 10.2 GiB, "11GiB" is 11.0 GiB
        self.assertEqual(memory.parse_size("10991MB"), 10_991_000_000)
        self.assertEqual(memory.parse_size("11GiB"), 11 * GIB)
        self.assertEqual(memory.parse_size("512KiB"), 512 * 1024)
        self.assertEqual(memory.parse_size("1024"), 1024)
        self.assertIsNone(memory.parse_size(None))
        self.assertIsNone(memory.parse_size("lots"))


class CgroupTest(unittest.TestCase):
    def test_v2_v1_and_none(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            self.assertEqual(memory.cgroup_limit(root), (None, "no cgroup memory file"))
            (root / "memory").mkdir()
            (root / "memory" / "memory.limit_in_bytes").write_text(str(2 ** 63 - 4096))
            self.assertEqual(memory.cgroup_limit(root)[0], None)
            (root / "memory" / "memory.limit_in_bytes").write_text(str(16 * GIB))
            self.assertEqual(memory.cgroup_limit(root), (16 * GIB, "cgroup v1 memory.limit_in_bytes"))
            (root / "memory.max").write_text("max\n")
            self.assertEqual(memory.cgroup_limit(root), (None, "cgroup v2 memory.max"))
            (root / "memory.max").write_text(f"{8 * GIB}\n")
            self.assertEqual(memory.cgroup_limit(root)[0], 8 * GIB)


class EcsTest(unittest.TestCase):
    def test_only_with_the_ecs_variable(self):
        self.assertIsNone(memory.ecs_limits({}))

    def test_task_and_container_limits(self):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({"Limits": {"Memory": 16384},
                                   "Containers": [{"Name": "pipeline", "Limits": {"Memory": 16000}}]}).encode()
                self.send_response(200 if self.path == "/v4/task" else 404)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            got = memory.ecs_limits({"ECS_CONTAINER_METADATA_URI_V4": f"http://127.0.0.1:{srv.server_port}/v4"})
        finally:
            srv.shutdown()
        self.assertEqual(got, {"task_memory_mib": 16384, "containers": {"pipeline": 16000}})


class FactsTest(unittest.TestCase):
    def test_three_numbers_apart_and_the_r22_checks(self):
        f = memory.facts(BENCH, cgroup=(None, "cgroup v2 memory.max"), machine_bytes=int(15.7 * GIB))
        self.assertEqual(f["process_peak"]["max_peak_rss"]["bytes"], 9749 * 1024 ** 2)
        self.assertEqual(f["process_peak"]["by_step_mb"]["dbt_full"], 9749.0)
        self.assertEqual(f["duckdb_memory_limit"]["value"]["bytes"], 10_991_000_000)
        self.assertEqual(f["duckdb_memory_limit"]["as_written"], "10991MB")
        self.assertEqual(f["container_limit"]["effective"]["bytes"], int(15.7 * GIB))
        # 9,749 MiB is 10.22 GB: under the 10.5 GB trigger; DuckDB's 10.99 GB is under 11 GB
        self.assertFalse(f["r22"]["evaluate_20gb"])
        self.assertTrue(f["r22"]["check_duckdb_configuration_first"])
        self.assertTrue(any("configuration" in n for n in f["r22"]["notes"]))

    def test_peak_over_the_trigger(self):
        bench = {"steps": [{"step": "dbt_full", "peak_rss_mb": 10.6e9 / 1024 ** 2}],
                 "machine": {"duckdb_memory_limit": "11GiB"}}
        f = memory.facts(bench, cgroup=(16 * GIB, "cgroup v2 memory.max"), machine_bytes=16 * GIB)
        self.assertTrue(f["r22"]["evaluate_20gb"])
        self.assertFalse(f["r22"]["check_duckdb_configuration_first"])

    def test_duckdb_limit_above_the_container_limit_is_named(self):
        f = memory.facts(BENCH, cgroup=(8 * GIB, "cgroup v2 memory.max"), machine_bytes=int(15.7 * GIB))
        self.assertEqual(f["container_limit"]["effective"]["bytes"], 8 * GIB)
        self.assertTrue(any("exceeds the container" in n for n in f["r22"]["notes"]))

    def test_ecs_task_limit_counts(self):
        f = memory.facts(BENCH, cgroup=(None, "cgroup v2 memory.max"), ecs={"task_memory_mib": 16384},
                         machine_bytes=32 * GIB)
        self.assertEqual(f["container_limit"]["effective"]["bytes"], 16 * GIB)


if __name__ == "__main__":
    unittest.main()
