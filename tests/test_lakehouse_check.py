"""The check of the catalog against the bucket (0.8-111), without a database: what is compared, decided and recorded.
The real engine and the failures of communication are in tests/integration/test_lakehouse_recovery.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))
from pdr_adapters import lakehouse_check as L
from pdr_adapters import step
from pdr_adapters.common import ConfigError


def ref(key: str, table="bronze.t", size=10, current=True) -> dict:
    return {"table": table, "kind": "data", "size": size, "footer": 1, "current": current, "key": "lake/" + key}


CLEAN = {"ok": True, "missing": {}, "wrong_size": {}}
LOST = {"ok": False, "missing": {"bronze.legacy_prv_changes": 1}, "wrong_size": {}}
ENV = {"LAKEHOUSE_DATA_PATH": "s3://b/lake", "LAKEHOUSE_CATALOG": "x"}


class CompareTest(unittest.TestCase):
    def test_what_is_a_problem_and_what_is_only_reported(self):
        refs = [ref("a"), ref("b"), ref("c", "gold.u"), ref("old", current=False)]
        self.assertTrue(L.compare(refs[:1], {"lake/a": 10}, "lake/")["ok"])
        out = L.compare(refs, {"lake/a": 10, "lake/c": 9, "lake/z": 1}, "lake/")
        self.assertEqual((out["ok"], out["missing"], out["wrong_size"]), (False, {"bronze.t": 1}, {"gold.u": 1}))
        self.assertEqual((out["missing_old_versions"], out["unreferenced"]), (1, ["z"]))
        self.assertTrue(L.compare([ref("old", current=False)], {"lake/z": 1}, "lake/")["ok"])

    def test_keys_from_relative_and_absolute_paths(self):
        parts = [("f.parquet", True), ("t/", True), ("bronze/", True)]
        self.assertEqual(L._key("b", "lake/", parts), "lake/bronze/t/f.parquet")
        self.assertEqual(L._key("b", "lake/", [("s3://b/x/f.parquet", False), *parts[1:]]), "x/f.parquet")
        for bad in ([("s3://other/f", False)], [("f", True), (None, None)]):  # outside the bucket; without its table
            with self.assertRaises(ConfigError):
                L._key("b", "lake/", bad)

    def test_only_steps_that_write_and_only_object_storage(self):
        self.assertTrue(L.applies("dbt-build", ENV))
        self.assertFalse(L.applies("seed", ENV))
        self.assertFalse(L.applies("dbt-build", ENV | {"LAKEHOUSE_DATA_PATH": "/data"}))
        self.assertLessEqual(L.WRITERS, step.STEPS)
        machines = " ".join(p.read_text() for p in (ROOT / "infra/state-machines").glob("*.json"))
        for name in step.TASKS:  # a loader or a build of a state machine that is not checked would be a gap
            if name.startswith(("load-", "cdc-", "dbt-build")) and f'"{name}"' in machines:
                self.assertIn(name, L.WRITERS)


class DecisionTest(unittest.TestCase):
    def test_changes_are_never_appended_to_tables_that_lost_files(self):
        self.assertIn("cdc-snapshot", L.refusal("cdc-sync", LOST))
        self.assertTrue(L.refusal("cdc-sync", {"ok": False, "error": "x"}))
        self.assertEqual(L.refusal("cdc-sync", CLEAN), "")
        self.assertEqual(L.refusal("cdc-sync", {"ok": False, "missing": {"gold.t": 1}}), "")  # its own check after it still fails
        self.assertEqual(L.refusal("cdc-snapshot", LOST), "")  # the way out
        self.assertEqual(L.refusal("load-fhir", LOST), "")

    def test_a_check_that_did_not_run_is_not_a_success(self):
        self.assertTrue(L.verdict(CLEAN, {"ok": False, "error": "not checked: X"})[1])
        with mock.patch.object(L, "inspect", side_effect=RuntimeError("arn:secret")):
            self.assertEqual(L.checked(ENV), {"ok": False, "error": "not checked: RuntimeError"})

    def test_a_repair_stays_visible(self):
        record, why = L.verdict(LOST, CLEAN)
        self.assertEqual((record["repaired"], why), (["bronze.legacy_prv_changes"], ""))
        self.assertTrue(L.verdict(CLEAN, LOST)[1])


class StepTest(unittest.TestCase):
    """`pdr-step` with a check that answers what the test says."""

    def run_step(self, name: str, reports: list[dict], code: int = 0):
        with tempfile.TemporaryDirectory() as tmp:
            up = Path(tmp)
            (up / "Makefile").write_text("x:\n")
            env = ENV | {"PDR_UPSTREAM_DIR": tmp, "PDR_RESULTS_DIR": str(up / "r"), "PDR_DBT_LOCK": "off", "PATH": os.environ["PATH"]}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(L, "checked", side_effect=reports), \
                    mock.patch.dict(step.TASKS, {name: f"touch ran; exit {code}"}), mock.patch("sys.stderr"), mock.patch("builtins.print"):
                rc = step.run(name, [])
            return rc, json.loads((up / "r" / f"{name}.json").read_text()), (up / "ran").exists()

    def test_the_exit_code_follows_the_check(self):
        self.assertEqual(self.run_step("load-pbm", [CLEAN, CLEAN])[0], 0)
        self.assertEqual(self.run_step("load-pbm", [CLEAN, LOST])[0], 1)
        rc, record, _ = self.run_step("load-pbm", [CLEAN, CLEAN], code=7)
        self.assertEqual((rc, record["upstream_exit_code"]), (1, 7))
        self.assertIn("after", record["lakehouse"])  # recorded also when the step failed by itself

    def test_a_refused_step_does_not_start(self):
        rc, record, ran = self.run_step("cdc-sync", [LOST])
        self.assertEqual((rc, ran), (1, False))
        self.assertEqual(record["lakehouse"]["before"], LOST)

    def test_a_lost_lock_stops_the_step(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"PDR_LOCK_CHECK_SECONDS": "0.1"}):
            lock = mock.Mock()
            lock.lost.side_effect = [False] + [True] * 9
            seen = []
            code = step.execute("dbt", ["sleep", "30"], dict(os.environ), Path(tmp), None, [], Path(tmp) / "f", "local",
                                lambda c, **extra: seen.append(extra) or c, lock)
            self.assertEqual(code, 1)
            self.assertIn("lock was lost", seen[0]["error"])
            lock.lost.side_effect = [True]  # it was lost in the last instant
            self.assertEqual(step.execute("dbt", ["true"], dict(os.environ) | {}, Path(tmp), None, [], Path(tmp) / "f", "local",
                                          lambda c, **extra: c, lock), 1)

    def test_the_module_runs_without_duckdb(self):
        code = "import sys; sys.modules['duckdb'] = None; import pdr_adapters.lakehouse_check"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=ROOT / "adapters").returncode, 0)


if __name__ == "__main__":
    unittest.main()
