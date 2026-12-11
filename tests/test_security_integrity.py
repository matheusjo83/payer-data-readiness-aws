"""tools/checks/security_integrity.py: a dropped scenario fails, a recorded retirement passes."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("security_integrity", ROOT / "tools" / "checks" / "security_integrity.py")
S = importlib.util.module_from_spec(spec)
sys.modules["security_integrity"] = S
spec.loader.exec_module(S)


class IntegrityTest(unittest.TestCase):
    def setUp(self):
        self.real_runner = S.load_runner

    def problems(self):
        return S.check()[0]

    def test_the_repository_is_intact(self):
        self.assertEqual(self.problems(), [])

    def test_a_merge_that_drops_a_block_of_mutations_fails(self):
        """386a968 kept one side of a conflict and lost the watchdog's mutations; the suites passed."""
        def runner(kind):
            ms = self.real_runner(kind)
            return [m for m in ms if not m.name.startswith("watchdog-")] if kind == "lease_mutations" else ms
        with mock.patch.object(S, "load_runner", side_effect=runner):
            problems = self.problems()
        dropped = [p for p in problems if "watchdog-" in p and "required but missing" in p]
        self.assertEqual(len(dropped), 18, problems)

    def test_the_count_alone_would_not_have_caught_it(self):
        """Same size, different content: one mutation dropped and an unregistered one added."""
        def runner(kind):
            ms = self.real_runner(kind)
            if kind != "lease_mutations":
                return ms
            extra = dataclasses.replace(ms[0], name="something-new")
            return [*ms[1:], extra]
        with mock.patch.object(S, "load_runner", side_effect=runner):
            problems = self.problems()
        self.assertTrue(any("required but missing" in p for p in problems), problems)
        self.assertTrue(any("something-new is in the runner but registered by no file" in p for p in problems))

    def test_a_control_removed_from_the_code_fails(self):
        """The mutation is still listed, but the text it weakens is gone: the control was removed."""
        def runner(kind):
            ms = self.real_runner(kind)
            if kind != "lease_mutations":
                return ms
            return [dataclasses.replace(m, old=m.old + "\n# no longer in the code") if m.name == "watchdog-no-action-limit"
                    else m for m in ms]
        with mock.patch.object(S, "load_runner", side_effect=runner):
            problems = self.problems()
        self.assertTrue(any("watchdog-no-action-limit: the code it mutates occurs 0 times" in p for p in problems),
                        problems)

    def test_a_removed_test_fails(self):
        real = S.unit_tests()
        victim = min(t for t in real if t.startswith("tests.test_lease."))
        with mock.patch.object(S, "unit_tests", return_value=real - {victim}):
            problems = self.problems()
        self.assertEqual(len([p for p in problems if victim in p and "required but missing" in p]), 1, problems)

    def test_a_removed_terraform_run_fails(self):
        real = S.terraform_tests()
        victim = min(t for t in real if "iam-guardrails" in t)
        with mock.patch.object(S, "terraform_tests", return_value=real - {victim}):
            self.assertTrue(any(victim in p for p in self.problems()))


class RegisterFileTest(unittest.TestCase):
    """Retirements need a reason and a decision; duplicates and malformed files fail."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for p in S.REQUIRED.glob("*.json"):
            shutil.copy(p, self.tmp / p.name)
        patcher = mock.patch.object(S, "REQUIRED", self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)

    def edit(self, name, fn):
        p = self.tmp / name
        doc = json.loads(p.read_text())
        fn(doc)
        p.write_text(json.dumps(doc))

    def test_retiring_with_a_reason_and_a_decision_passes(self):
        def retire(doc):
            victim = doc["required"]["unittest"].pop(0)
            doc["retired"].append({"id": victim, "kind": "unittest", "reason": "replaced by a stronger test",
                                   "decision": "pull request #99"})
        self.edit("lease.json", retire)
        self.assertEqual(S.check()[0], [])

    def test_retiring_without_a_decision_fails(self):
        def retire(doc):
            victim = doc["required"]["unittest"].pop(0)
            doc["retired"].append({"id": victim, "kind": "unittest", "reason": "no longer needed"})
        self.edit("lease.json", retire)
        self.assertTrue(any("needs id, kind, reason and decision" in p for p in S.check()[0]))

    def test_registering_twice_fails(self):
        first = json.loads((self.tmp / "lease.json").read_text())["required"]["unittest"][0]
        self.edit("cleanup.json", lambda doc: doc["required"]["unittest"].append(first))
        self.assertTrue(any("is also registered by" in p for p in S.check()[0]))

    def test_an_unreadable_register_fails(self):
        (self.tmp / "broken.json").write_text("{")
        self.assertTrue(any("broken.json: not JSON" in p for p in S.check()[0]))

    def test_no_registers_fails(self):
        for p in self.tmp.glob("*.json"):
            p.unlink()
        self.assertTrue(any("no register" in p for p in S.check()[0]))


if __name__ == "__main__":
    unittest.main()
