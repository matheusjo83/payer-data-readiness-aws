"""Lifecycle simulation (0.4-06, 0.4-07, 0.4-09; D-38, D-39): every path reaches Export,
Destroy, Audit and Reconcile; preflight blocks each failing condition; deploy is blocked by
default. Moto in process; skipped without moto (the `adapters` CI job installs it)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

try:
    from moto import mock_aws
except ImportError:  # pragma: no cover
    mock_aws = None

AFTER = ("export", "destroy", "watchdog", "cleanup", "audit", "reconcile", "report")
REAL_LOOKING_ACCOUNT = "4" * 4 + "5" * 4 + "6" * 4  # built so this file holds no literal account ID


@unittest.skipIf(mock_aws is None, "moto not installed")
class SimulationTest(unittest.TestCase):
    def setUp(self):
        self.saved = dict(os.environ)
        os.environ.update({k: "testing" for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")})
        os.environ.update(AWS_DEFAULT_REGION="us-east-1",
                          PDR_FAKE_CLOUD="moto-in-process")
        for k in ("AWS_ENDPOINT_URL", "GITHUB_ACTIONS"):
            os.environ.pop(k, None)
        self.mock = mock_aws()
        self.mock.start()
        self.tmp = tempfile.TemporaryDirectory()
        from tools.lifecycle import simulate
        self.sim = simulate

    def tearDown(self):
        self.mock.stop()
        self.tmp.cleanup()
        os.environ.clear()
        os.environ.update(self.saved)

    def stage(self, name, *extra, scenario="success"):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.sim.main([name, "--dir", self.tmp.name, "--scenario", scenario, "--timeout-sleep", "0", *extra])

    def run_path(self, scenario):
        codes = {s: self.stage(s, scenario=scenario) for s in ("preflight", "deploy", "smoke", "benchmark")}
        codes.update({s: self.stage(s, scenario=scenario) for s in AFTER})  # if: always()
        return codes, json.loads((Path(self.tmp.name) / "state.json").read_text())

    def test_paths_reach_export_destroy_audit(self):
        expected = {"success": 0, "failure": 1, "cancel": 130, "timeout": 124, "cost-shutdown": 3, "interrupted": 1,
                    "watchdog": 1}
        for scenario, code in expected.items():
            with self.subTest(scenario=scenario):
                self.tearDown()
                self.setUp()
                codes, state = self.run_path(scenario)
                self.assertEqual(codes["benchmark"], code)
                self.assertTrue(all(codes[s] == 0 for s in AFTER), codes)
                self.assertEqual(self.sim.verify_path(state, scenario), [])
                self.assertEqual(self.stage("verify"), 0)
                audit = json.loads((Path(self.tmp.name) / "audit.json").read_text())
                self.assertTrue(audit["clean"] and audit["foreign_resources_intact"])
                if scenario == "interrupted":  # 0.8-04: the emergency cleanup took over the abandoned lease
                    self.assertEqual(state["stages"]["destroy"]["outcome"], "not-run")
                    self.assertEqual(state["stages"]["cleanup"]["lease"], {"status": "released", "generation": 2})

    def test_20_watchdog_on_an_abandoned_campaign(self):
        """Test 20 (document 21, D-80): false-positive protections, takeover only after the runtime bound,
        lease loss during recovery, recovery of the hourly charges, residuals to the emergency cleanup,
        and audited-clean only from the cleanup's verify and the audit."""
        codes, state = self.run_path("watchdog")
        self.assertTrue(all(codes[s] == 0 for s in AFTER), codes)
        self.assertEqual(self.sim.verify_path(state, "watchdog"), [])
        wd = json.loads((Path(self.tmp.name) / "watchdog.json").read_text())
        p = wd["probes"]
        for name in ("p1-not-expired", "p2-owner-not-proven-gone", "p3-running-execution", "p3-undated-task",
                     "p3-unreadable-signal", "p6-idempotent"):
            with self.subTest(probe=name):
                self.assertEqual(p[name]["calls"], 0)
                self.assertEqual(p[name]["generation"][0], p[name]["generation"][1], "no lease write")
        self.assertIn("stale-lease", p["p2-owner-not-proven-gone"]["alerts"])
        self.assertIn("expired-but-active", p["p3-running-execution"]["alerts"])
        self.assertIn("read-failed", p["p3-unreadable-signal"]["alerts"])
        self.assertIn("expired-but-active", p["p3-undated-task"]["alerts"])
        lost = p["p4-lease-lost-during-recovery"]
        self.assertEqual(lost["calls"], 1)
        self.assertIn("lease-lost", lost["alerts"])
        self.assertIn("takeover from campaign (runtime bound elapsed)", lost["lease"])
        self.assertGreater(p["p5-recovery"]["calls"], 0)
        self.assertTrue(p["p5-recovery"]["lease"].endswith("released"))
        self.assertEqual(wd["exposure_after"]["watchdog_kinds_usd_per_hour"], 0)
        self.assertGreater(wd["exposure_before"]["watchdog_kinds_usd_per_hour"], 0)
        self.assertTrue(wd["residual_kinds"])
        self.assertTrue(all(x["registry_status"] == "active" for x in p.values()), "never clean from the watchdog")
        self.assertEqual(state["stages"]["destroy"]["outcome"], "not-run")
        self.assertEqual(state["stages"]["cleanup"]["outcome"], "success")
        audit = json.loads((Path(self.tmp.name) / "audit.json").read_text())
        self.assertTrue(audit["clean"] and audit["foreign_resources_intact"])
        self.assertTrue(all(wd["checks"].values()), wd["checks"])
        self.assertEqual(state["stages"]["watchdog"]["registry_status"], "active")  # after the watchdog
        final = next(d for d in self.sim.read_registry(self.sim.Campaign(Path(self.tmp.name), "watchdog").session()
                                                       ).deployments if d.deployment_id == state["deployment_id"])
        self.assertEqual(final.status, "audited-clean")  # by the emergency cleanup's verify; the audit agreed

    def test_cost_shutdown_crosses_both_thresholds(self):
        self.run_path("cost-shutdown")
        states = [json.loads(x)["state"] for x in (Path(self.tmp.name) / "meter.jsonl").read_text().splitlines()]
        self.assertIn("restricted", states)
        self.assertEqual(states[states.index("restricted") + 1:][:1], ["shutdown"])

    def test_verify_fails_when_destroy_did_not_run(self):
        self.run_path("failure")
        state = json.loads((Path(self.tmp.name) / "state.json").read_text())
        del state["stages"]["destroy"]
        self.assertIn("destroy: not run", self.sim.verify_path(state, "failure"))

    def test_deploy_blocked_by_default(self):
        # The aws backend: refused by the release gate and the USD 0 authorization; no session made.
        os.environ.pop("PDR_FAKE_CLOUD")
        self.assertEqual(self.stage("preflight", "--backend", "aws", "--account", REAL_LOOKING_ACCOUNT), 1)
        pre = json.loads((Path(self.tmp.name) / "preflight.json").read_text())
        failed = {c["condition"] for c in pre["conditions"] if not c["ok"]}
        self.assertEqual(failed, {"release gate", "estimate within authorization"})
        with self.assertRaises(RuntimeError):  # no stage after preflight talks to anything but the fake cloud
            self.stage("deploy")
        os.environ["PDR_FAKE_CLOUD"] = "moto-in-process"
        self.assertEqual(self.stage("deploy"), 1)  # and on the fake cloud: preflight did not pass

    def test_preflight_blocks_each_condition(self):
        self.assertEqual(self.stage("preflight", "--tamper-inputs"), 1)
        pre = json.loads((Path(self.tmp.name) / "preflight.json").read_text())
        self.assertEqual([c["condition"] for c in pre["conditions"] if not c["ok"]], ["inputs verified"])
        self.assertEqual(self.stage("preflight", "--account", REAL_LOOKING_ACCOUNT), 1)  # a real account on fake
        self.assertEqual(self.stage("preflight"), 0)
        self.assertEqual(self.stage("deploy"), 0)
        self.assertEqual(self.stage("preflight"), 1)  # a campaign is now active
        pre = json.loads((Path(self.tmp.name) / "preflight.json").read_text())
        self.assertEqual([c["condition"] for c in pre["conditions"] if not c["ok"]], ["no active campaign"])


class PreflightUnitTest(unittest.TestCase):
    def test_aws_preflight_reports_blocked_release_with_no_spend_ceiling(self):
        from types import SimpleNamespace

        from tools.lifecycle import preflight

        gates = json.loads((ROOT / "release-gates.json").read_text())
        estimate = {"campaigns": [{"id": "C1-smoke", "total_with_contingency_usd": 2.16, "allocation_usd": 3}]}
        for version in ("v0.8.0", "v999.0.0"):
            with self.subTest(version=version):
                report = preflight.run(version, "aws", REAL_LOOKING_ACCOUNT, "us-east-1", "C1-smoke",
                                       ROOT / ".inputs", {}, SimpleNamespace(active=list),
                                       gates=gates, estimate=estimate)
                self.assertFalse(report["ok"])
                failed = {c["condition"]: c["message"] for c in report["conditions"] if not c["ok"]}
                self.assertEqual(set(failed), {"release gate", "estimate within authorization"})
                self.assertIn("no recorded AWS spend authorization", failed["estimate within authorization"])

    def test_estimate_over_allocation_and_unknown_campaign(self):
        from tools.lifecycle import preflight
        gates = json.loads((ROOT / "release-gates.json").read_text())
        est = {"campaigns": [{"id": "C1-smoke", "total_with_contingency_usd": 3.5, "allocation_usd": 3}]}
        ok, msg = preflight.estimate_condition(est, "C1-smoke", gates, "v0.4.0", "fake")
        self.assertFalse(ok)
        self.assertIn("exceeds its allocation", msg)
        self.assertFalse(preflight.estimate_condition(est, "C9", gates, "v0.4.0", "fake")[0])

    def test_gate_refuses_blocked_and_unpermitted_releases(self):
        from tools.lifecycle import preflight
        gates = json.loads((ROOT / "release-gates.json").read_text())
        for v in ("v0.4.0", "v0.8.0", "v1.0.0"):
            self.assertFalse(preflight.gate_condition(gates, v, "aws")[0], v)
        self.assertTrue(preflight.gate_condition(gates, "v0.4.0", "fake")[0])


if __name__ == "__main__":
    unittest.main()
