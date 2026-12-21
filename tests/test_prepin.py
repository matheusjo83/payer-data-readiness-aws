"""ADR 0014 D4 (0.8-44): the online pre-pin check, with a fake repository and a fake GitHub.

The O-2 resumption found, after the tag, that the lifecycle runs were outside candidate.py's
200-commit window. tools/release/prepin.py runs that condition before the pin; these tests hold it
to the same window and to runs on the exact commit for the four lifecycle scenarios.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import ClassVar

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.release import gate, prepin

X2 = "b" * 40
OLD = "c" * 40
# The pre-pin view of the gates: rc.2 proposed and unpinned, whatever the repository holds now. Reading
# the live file made the test fail as soon as the rc.2 records authorized it (#67), the same class
# of state-asserting test as #57.
# Later candidates did not exist then: their recorded spend (rc.3, USD 0.25) is not part of that view.
GATES = json.loads((ROOT / "release-gates.json").read_text())
GATES["candidates"] = [c for c in GATES["candidates"] if c["version"] in ("v0.8.0-rc.1", "v0.8.0-rc.2")]
_RC2 = next(c for c in GATES["candidates"] if c["version"] == "v0.8.0-rc.2")
_RC2.update(status="proposed", commit=None)
REQS = json.loads((ROOT / "tools/release/requirements.json").read_text())


class Repo:
    def __init__(self, gates=GATES, reqs=REQS):
        self.files = {"release-gates.json": json.dumps(gates).encode(), "tools/release/requirements.json": json.dumps(reqs).encode()}

    def show(self, commit, path):
        return self.files.get(path)


class GitHub:
    """Every required job succeeded on `sha`; lifecycle scenarios as given."""

    # A lifecycle run's own conclusion is the scenario's outcome, as on GitHub (runs 49176088892 to
    # 49176097578): only success ends "success"; the verify job is what passes or fails.
    OUTCOME: ClassVar[dict] = {"success": "success", "failure": "failure", "cancel": "cancelled", "timeout": "failure"}

    def __init__(self, sha=X2, lifecycle=prepin.LIFECYCLE, conclusion="success", ancestry=(X2,), verify="success"):
        self.verify = verify
        self.ancestry, self.sha = list(ancestry), sha
        self.runs = []
        for i, wf in enumerate(("ci", "images")):
            self.runs.append({"id": i, "path": f".github/workflows/{wf}.yml", "status": "completed", "head_sha": sha,
                              "run_started_at": "2026-12-14T00:00:00Z", "display_title": wf, "conclusion": "success"})
        for j, s in enumerate(lifecycle):
            self.runs.append({"id": 10 + j, "path": ".github/workflows/lifecycle.yml", "status": "completed", "head_sha": sha,
                              "run_started_at": "2026-12-14T00:00:00Z", "display_title": f"lifecycle ({s})",
                              "conclusion": self.OUTCOME[s] if conclusion == "success" else conclusion})

    def runs_for(self, sha):
        return [r for r in self.runs if r["head_sha"] == sha]

    latest_run = gate.GitHub.latest_run

    def jobs(self, run):
        names = {"ci": ["checks", "lint", "security", "terraform", "adapters"], "images": ["build"]}
        wf = run["path"].rsplit("/", 1)[-1][:-4]
        if wf == "lifecycle":
            jobs = [{"name": "simulate", "conclusion": run["conclusion"]}]
            return jobs + ([{"name": "verify", "conclusion": self.verify}] if self.verify else [])
        return [{"name": n, "conclusion": run["conclusion"]} for n in names[wf]]


def result(gh, gates=GATES):
    return {r["check"]: r for r in prepin.check("v0.8.0-rc.2", X2, Repo(gates), gh)}


class PrePin(unittest.TestCase):
    def test_ready_when_every_job_and_scenario_passed_on_the_commit(self):
        out = result(GitHub())
        self.assertTrue(all(r["ok"] for r in out.values()), [r for r in out.values() if not r["ok"]])
        self.assertIn("lifecycle timeout on the exact commit", out)

    def test_lifecycle_on_an_older_commit_is_not_enough(self):
        gh = GitHub(sha=OLD, ancestry=(X2, OLD))
        out = result(gh)
        self.assertFalse(out["lifecycle success on the exact commit"]["ok"])
        self.assertIn("dispatch lifecycle.yml", out["lifecycle success on the exact commit"]["detail"])

    def test_a_failed_scenario_blocks(self):
        out = result(GitHub(lifecycle=("success", "failure", "cancel")))
        self.assertFalse(out["lifecycle timeout on the exact commit"]["ok"])
        self.assertFalse(out["test lifecycle-simulation-timeout"]["ok"])

    def test_scenarios_that_fail_by_design_pass_on_their_verify_job(self):
        """X2 2d31add: failure, cancel and timeout ended failure/cancelled with verify success, and
        the pre-pin check read the run's conclusion, so no candidate could ever pass."""
        out = result(GitHub())
        for s in ("failure", "cancel", "timeout"):
            self.assertTrue(out[f"lifecycle {s} on the exact commit"]["ok"], out[f"lifecycle {s} on the exact commit"])

    def test_a_failed_or_missing_verify_job_blocks(self):
        for verify in ("failure", None):
            out = result(GitHub(verify=verify))
            for s in prepin.LIFECYCLE:
                with self.subTest(verify=verify, scenario=s):
                    self.assertFalse(out[f"lifecycle {s} on the exact commit"]["ok"])

    def test_the_window_is_the_candidate_window(self):
        self.assertEqual(prepin.WINDOW, 200)
        self.assertEqual(gate.GitHub.__init__.__defaults__, (200,))

    def test_offline_is_refused(self):
        out = {r["check"]: r for r in prepin.check("v0.8.0-rc.2", X2, Repo(), None)}
        self.assertFalse(out["CI results"]["ok"])

    def test_definition_rules(self):
        pinned = json.loads(json.dumps(GATES))
        next(c for c in pinned["candidates"] if c["version"] == "v0.8.0-rc.2")["commit"] = X2
        self.assertFalse(result(GitHub(), pinned)["proposed and unpinned"]["ok"])
        self.assertFalse({r["check"]: r for r in prepin.check("v0.8.0-rc.0", X2, Repo(), GitHub())}["candidate form"]["ok"])
        over = json.loads(json.dumps(GATES))
        alloc = json.loads((ROOT / "cost/cost-model.json").read_text())["budget"]["allocations_usd"]["smoke_test"]
        next(c for c in over["candidates"] if c["version"] == "v0.8.0-rc.2")["max_authorized_aws_spend_usd"] = alloc
        self.assertFalse(result(GitHub(), over)["spend cap cumulative"]["ok"], "rc.1's recorded spend counts")


if __name__ == "__main__":
    unittest.main()
