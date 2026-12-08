"""Release gate check (0.4-08, D-40): each failing condition blocks with its own message."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.release import gate

UP = {"version": "v3.5.0", "commit": "f" * 40}
LOCK = json.dumps({"pinned": {"tag": "v3.5.0", "commit": "f" * 40}})
GATES = {"releases": [
    {"version": "v0.3.0", "status": "released", "recorded_aws_spend_usd": 0},
    {"version": "v0.4.0", "status": "in_progress", "required_upstream": UP, "required_previous_release": "v0.3.0",
     "required_tests": ["ci-green"], "required_evidence": ["scan reports", "notes"],
     "max_authorized_aws_spend_usd": 0, "recorded_aws_spend_usd": 0,
     "cloud_deployment_permitted": False, "human_approval_required": True},
]}
REQ = {"v0.4.0": {"tests": {"ci-green": ["ci/checks"]},
                  "evidence": {"scan reports": ["artifact:security/scan-"], "notes": ["file:docs/releases/v0.4.0.md"]}}}
APPROVED = "| D-99 | Release v0.4.0 | Approved by the owner, 2026-12-09 |\n"


class FakeGitHub:
    def __init__(self, jobs=None, artifacts=None):
        self._jobs = jobs if jobs is not None else {"ci": [{"name": "checks", "conclusion": "success"}]}
        self._artifacts = artifacts if artifacts is not None else {"security": ["scan-reports"]}

    def latest_run(self, workflow):
        if workflow not in self._jobs and workflow not in self._artifacts:
            return None
        return {"id": 1, "head_sha": "a" * 40, "workflow": workflow}

    def jobs(self, run):
        return self._jobs.get(run["workflow"], [])

    def artifacts(self, run):
        return [{"name": n} for n in self._artifacts.get(run["workflow"], [])]


def run(gates=GATES, req=REQ, approvals=APPROVED, gh=None, lock=LOCK, files=("docs/releases/v0.4.0.md",), tags=("v0.3.0",)):
    def file_at(commit, path):
        if path == "upstream.lock":
            return lock
        return "x" if path in files else None
    with mock.patch.object(gate, "file_at", file_at):
        return gate.check("v0.4.0", "c" * 40, gh or FakeGitHub(), gates, req, approvals, set(tags))


def failed(out):
    return {r["condition"]: r["detail"] for r in out["results"] if not r["ok"]}


class ReleaseGateTest(unittest.TestCase):
    def test_all_conditions_met(self):
        out = run()
        self.assertTrue(out["ok"], failed(out))

    def test_wrong_upstream_sha(self):
        out = run(lock=json.dumps({"pinned": {"tag": "v3.5.0", "commit": "e" * 40}}))
        self.assertEqual(list(failed(out)), ["upstream pin"])

    def test_spend_before_v080(self):
        g = copy.deepcopy(GATES)
        g["releases"][1]["recorded_aws_spend_usd"] = 0.01
        g["releases"][1]["max_authorized_aws_spend_usd"] = 5
        self.assertEqual(list(failed(run(gates=g))), ["AWS spend"])
        g["releases"][1]["recorded_aws_spend_usd"] = None
        self.assertEqual(list(failed(run(gates=g))), ["AWS spend"])
        g["releases"][1].update(recorded_aws_spend_usd=0, cloud_deployment_permitted=True)
        self.assertEqual(list(failed(run(gates=g))), ["AWS spend"])

    def test_missing_evidence(self):
        self.assertEqual(list(failed(run(files=()))), ["evidence notes"])
        self.assertEqual(list(failed(run(gh=FakeGitHub(artifacts={"security": []})))), ["evidence scan reports"])

    def test_failed_or_missing_tests(self):
        bad = FakeGitHub(jobs={"ci": [{"name": "checks", "conclusion": "failure"}]})
        self.assertIn("failure", failed(run(gh=bad))["test ci-green"])
        self.assertIn("no completed ci run", failed(run(gh=FakeGitHub(jobs={})))["test ci-green"])
        r = copy.deepcopy(REQ)
        r["v0.4.0"]["tests"] = {}
        self.assertEqual(failed(run(req=r))["test ci-green"], "not mapped to a CI job")

    def test_own_output_is_not_required_before_it_is_written(self):
        ok, detail = gate.evidence_ok(None, "0" * 40, "output:docs/evidence/vX/release-gate.txt")
        self.assertTrue(ok)
        self.assertIn("this check's output", detail)

    def test_matrix_jobs_count(self):
        gh = FakeGitHub(jobs={"ci": [{"name": "checks (a)", "conclusion": "success"},
                                     {"name": "checks (b)", "conclusion": "cancelled"}]})
        self.assertIn("checks (b): cancelled", failed(run(gh=gh))["test ci-green"])

    def test_released_status_does_not_replace_the_approval_row(self):
        gates = json.loads(json.dumps(GATES))
        next(r for r in gates["releases"] if r["version"] == "v0.4.0")["status"] = "released"
        out = failed(run(gates=gates, approvals=""))
        self.assertEqual(list(out), ["human approval recorded"])
        self.assertIn("marked released", out["human approval recorded"])

    def test_only_a_decision_row_approves(self):
        for text in ("Release v0.4.0 was Approved by nobody yet\n",                          # not a table row
                     "| A-99 | Release v0.4.0 | Approved by the owner, 2026-12-09 |\n",           # an open question
                     "| D-99 | Release v0.4.0.1 | Approved by the owner, 2026-12-09 |\n",         # another version
                     "| D-99 | Release v0.4.0 | Approved by the owner |\n"):                       # no date
            with self.subTest(text=text):
                self.assertIsNone(gate.approval_row(text, "v0.4.0"))
        self.assertEqual(gate.approval_row(APPROVED, "v0.4.0"), "D-99")

    def test_approval_previous_release_and_blocked(self):
        self.assertEqual(list(failed(run(approvals=""))), ["human approval recorded"])
        self.assertEqual(list(failed(run(tags=()))), ["previous release released"])
        g = copy.deepcopy(GATES)
        g["releases"][1]["status"] = "blocked"
        self.assertIn("release not blocked", failed(run(gates=g)))
        self.assertFalse(gate.check("v9.9.9", "c" * 40, None, GATES, REQ, "", set())["ok"])

    def test_repository_gates_are_mapped(self):
        gates = json.loads((ROOT / "release-gates.json").read_text())
        req = json.loads((ROOT / "tools/release/requirements.json").read_text())
        for r in gates["releases"]:
            if r["status"] in ("released", "in_progress") and r["version"] in req:
                self.assertEqual(set(r["required_tests"]), set(req[r["version"]]["tests"]), r["version"])
                self.assertEqual(set(r["required_evidence"]), set(req[r["version"]]["evidence"]), r["version"])
            if r["status"] == "released":
                self.assertIn(r["version"], req)
                self.assertEqual(r.get("recorded_aws_spend_usd"), 0, r["version"])


if __name__ == "__main__":
    unittest.main()
