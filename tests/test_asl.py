"""The committed state machine definitions run by the local ASL harness (0.3-07, ADR 0003):
order, retries, timeouts, the single-run guard, the slot monitor and the benchmark input."""

from __future__ import annotations

import importlib.util
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFS = ROOT / "infra" / "state-machines"
spec = importlib.util.spec_from_file_location("asl_harness_t", ROOT / "tools" / "asl" / "harness.py")
H = importlib.util.module_from_spec(spec)
sys.modules["asl_harness_t"] = H
spec.loader.exec_module(H)

VALUES = {"cluster": "local", "pipeline_task_definition": "pipeline", "task_subnet_id": "subnet-local",
          "tasks_security_group_id": "sg-local", "slot_check_function": "slot-check",
          "smart_clients_task_definition": "smart-clients"}


def load(name: str) -> dict:
    return H.load(DEFS / f"{name}.asl.json", VALUES)


class Recorder:
    def __init__(self, outcomes: dict[str, list[int]] | None = None):
        self.calls: list[tuple[list[str], float]] = []
        self.sleeps: list[float] = []
        self.outcomes = {k: list(v) for k, v in (outcomes or {}).items()}

    def run_task(self, command, timeout):
        self.calls.append((command, timeout))
        queue = self.outcomes.get(command[0])
        return queue.pop(0) if queue else 0

    def backends(self, **kw):
        return H.Backends(run_task=self.run_task, sleep=self.sleeps.append, **kw)


class DefinitionsTest(unittest.TestCase):
    def test_all_definitions_inside_the_subset_with_known_placeholders(self):
        files = sorted(DEFS.glob("*.asl.json"))
        self.assertEqual([f.name for f in files], ["cdc-slot-monitor.asl.json", "lakehouse-full-refresh.asl.json",
                                                   "legacy-cdc-refresh.asl.json", "prepare.asl.json",
                                                   "scale-benchmark.asl.json", "smart-key-writer.asl.json"])
        for f in files:
            self.assertEqual(H.subset_findings(H.load(f, VALUES)), [], f.name)

    def test_missing_placeholder_is_refused(self):
        with self.assertRaises(KeyError):
            H.load(DEFS / "legacy-cdc-refresh.asl.json", {})

    def test_subset_refuses_what_the_harness_does_not_implement(self):
        d = {"StartAt": "A", "TimeoutSeconds": 10, "States": {
            "A": {"Type": "Parallel", "Branches": [], "End": True},
            "B": {"Type": "Task", "Resource": "arn:aws:states:::glue:startJobRun.sync", "TimeoutSeconds": 1, "End": True},
            "C": {"Type": "Task", "Resource": "arn:aws:states:::lambda:invoke", "TimeoutSeconds": 1,
                  "Parameters": {"x.$": "States.UUID()"}, "HeartbeatSeconds": 1, "End": True}}}
        found = " ".join(H.subset_findings(d))
        for text in ("Parallel", "glue", "States.UUID", "HeartbeatSeconds"):
            self.assertIn(text, found)


class RefreshTest(unittest.TestCase):
    def test_cdc_refresh_order_and_timeouts(self):
        r = Recorder()
        ex = H.Harness(r.backends()).start("legacy-cdc-refresh", load("legacy-cdc-refresh"))
        self.assertEqual(ex.status, "SUCCEEDED")
        self.assertEqual(r.calls, [(["cdc-sync"], 1800), (["dbt-build"], 4500)])

    def test_full_refresh_follows_the_dag(self):
        r = Recorder()
        ex = H.Harness(r.backends()).start("lakehouse-full-refresh", load("lakehouse-full-refresh"))
        self.assertEqual(ex.status, "SUCCEEDED")
        self.assertEqual([c[0][0] for c in r.calls], ["cdc-sync", "load-fhir", "load-pbm", "load-terminology",
                                                      "views-check", "dbt-build", "dbt-coverage"])

    def test_prepare_respects_the_upstream_dependencies(self):
        # B2 (D-89): seed before pbm (pbm reads the legacy members); synthea is independent.
        r = Recorder()
        ex = H.Harness(r.backends()).start("prepare", load("prepare"))
        self.assertEqual(ex.status, "SUCCEEDED")
        self.assertEqual(r.calls, [(["seed"], 1800), (["pbm"], 1800), (["synthea"], 3600)])
        d = load("prepare")
        self.assertEqual({s["Parameters"]["TaskDefinition"] for s in d["States"].values()}, {"pipeline"})

    def test_prepare_stops_at_a_failed_seed_and_never_runs_pbm(self):
        r = Recorder({"seed": [1, 1, 1]})
        ex = H.Harness(r.backends()).start("prepare", load("prepare"))
        self.assertEqual(ex.status, "FAILED")
        self.assertEqual([c[0][0] for c in r.calls], ["seed"] * 3)

    def test_smart_key_writer_runs_in_its_own_family(self):
        r = Recorder()
        ex = H.Harness(r.backends()).start("smart-key-writer", load("smart-key-writer"))
        self.assertEqual(ex.status, "SUCCEEDED")
        self.assertEqual(r.calls, [(["fhir-clients"], 1800)])
        params = load("smart-key-writer")["States"]["FhirClients"]["Parameters"]
        self.assertEqual(params["TaskDefinition"], "smart-clients")
        self.assertEqual(params["Overrides"]["ContainerOverrides"][0]["Name"], "smart-clients")

    def test_two_retries_one_minute_apart_like_airflow(self):
        r = Recorder({"cdc-sync": [1, 3]})  # fails, lock busy (exit 3), then succeeds
        ex = H.Harness(r.backends()).start("legacy-cdc-refresh", load("legacy-cdc-refresh"))
        self.assertEqual(ex.status, "SUCCEEDED")
        self.assertEqual([c[0][0] for c in r.calls], ["cdc-sync"] * 3 + ["dbt-build"])
        self.assertEqual(r.sleeps, [60, 60])

    def test_third_failure_fails_the_execution_and_stops(self):
        r = Recorder({"cdc-sync": [1, 1, 1]})
        ex = H.Harness(r.backends()).start("legacy-cdc-refresh", load("legacy-cdc-refresh"))
        self.assertEqual((ex.status, ex.error), ("FAILED", "States.TaskFailed"))
        self.assertNotIn(["dbt-build"], [c[0] for c in r.calls])

    def test_task_timeout_is_retried_then_fails(self):
        r = Recorder({"dbt-build": [124, 124, 124]})
        ex = H.Harness(r.backends()).start("legacy-cdc-refresh", load("legacy-cdc-refresh"))
        self.assertEqual((ex.status, ex.error), ("FAILED", "States.Timeout"))
        self.assertEqual(len([c for c in r.calls if c[0] == ["dbt-build"]]), 3)

    def test_only_one_run_at_a_time(self):
        entered, release = threading.Event(), threading.Event()
        calls = []

        def slow(command, timeout):
            calls.append(command)
            if command == ["cdc-sync"] and not entered.is_set():
                entered.set()
                release.wait(10)
            return 0

        harness = H.Harness(H.Backends(run_task=slow, sleep=lambda s: None))
        first = {}
        t = threading.Thread(target=lambda: first.setdefault("ex", harness.start("m", load("legacy-cdc-refresh"))))
        t.start()
        self.assertTrue(entered.wait(10))
        second = harness.start("m", load("legacy-cdc-refresh"))
        release.set()
        t.join(10)
        self.assertEqual(second.status, "SUCCEEDED")
        self.assertIn({"state": "SkippedAnotherRunActive", "type": "Succeed"}, second.history)
        self.assertEqual(first["ex"].status, "SUCCEEDED")
        self.assertEqual(calls, [["cdc-sync"], ["dbt-build"]], "the second run started no task")
        third = harness.start("m", load("legacy-cdc-refresh"))  # after both: runs normally
        self.assertNotIn({"state": "SkippedAnotherRunActive", "type": "Succeed"}, third.history)


class MonitorAndBenchmarkTest(unittest.TestCase):
    def test_slot_alert_fails_the_execution_without_retry(self):
        calls = []

        def invoke(function, payload, timeout):
            calls.append((function, timeout))
            raise RuntimeError("retained WAL above 512 MB")

        ex = H.Harness(H.Backends(run_task=lambda c, t: 0, invoke=invoke)).start("m", load("cdc-slot-monitor"))
        self.assertEqual((ex.status, ex.error), ("FAILED", "States.TaskFailed"))
        self.assertEqual(calls, [("slot-check", 60)])

    def test_healthy_slot_succeeds(self):
        ex = H.Harness(H.Backends(run_task=lambda c, t: 0, invoke=lambda f, p, t: {"exit_code": 0})).start(
            "m", load("cdc-slot-monitor"))
        self.assertEqual(ex.status, "SUCCEEDED")
        self.assertEqual(ex.output, {"slot": {"exit_code": 0}})

    def test_benchmark_passes_the_factors_and_does_not_retry(self):
        r = Recorder()
        ex = H.Harness(r.backends()).start("b", load("scale-benchmark"), {"factors": "1 10"})
        self.assertEqual(ex.status, "SUCCEEDED")
        self.assertEqual([c[0] for c in r.calls], [["synthea"], ["scale", "SCALE=1 10"]])
        r = Recorder({"scale": [1]})
        ex = H.Harness(r.backends()).start("b", load("scale-benchmark"), {"factors": "1"})
        self.assertEqual(ex.status, "FAILED")
        self.assertEqual(len([c for c in r.calls if c[0][0] == "scale"]), 1)


class IntrinsicsTest(unittest.TestCase):
    def test_expressions(self):
        ctx = {"StateMachine": {"Id": "m"}}
        self.assertEqual(H.evaluate("States.ArrayLength($.a)", {"a": [1, 2]}, ctx), 2)
        self.assertEqual(H.evaluate("States.Array('x', States.Format('S={}', $.f))", {"f": "1 2"}, ctx), ["x", "S=1 2"])
        self.assertEqual(H.evaluate("$$.StateMachine.Id", {}, ctx), "m")


if __name__ == "__main__":
    unittest.main()
