"""ADR 0014: the authenticated matrix replay (tools/checks/iam_simulate.py), offline with a fake
simulator. It never runs against AWS here."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.checks import iam_matrix as M
from tools.checks import iam_simulate as S

REAL = "222222222222"  # the second documented placeholder stands for the real account


class Simulate(unittest.TestCase):
    def setUp(self):
        self.rows = M.all_rows()
        self.calls = []

    def fake(self, answer):
        def call(role_arn, action, resource, entries):
            self.calls.append((role_arn, action, resource, entries))
            return answer(role_arn, action, resource, entries)
        return call

    def test_offline_decisions_replayed_match(self):
        asserted = iter([r for r in self.rows if r.expected in ("allow", "deny")])  # the calls come in row order

        def answer(role_arn, action, resource, entries):
            r = next(asserted)
            self.assertEqual((action, resource), (r.action, M.ARN[r.resource].replace(M.A, REAL)))
            return {"allow": "allowed", "explicit-deny": "explicitDeny"}.get(r.decision, "implicitDeny")
        out = S.simulate(self.rows, REAL, self.fake(answer))
        self.assertTrue(all(r["ok"] for r in out))
        self.assertEqual(len(out), sum(r.expected in ("allow", "deny") for r in self.rows))
        self.assertTrue(all(REAL in c[0] and M.A not in c[0] for c in self.calls), "the real account replaces the placeholder")

    def test_context_values_carry_the_real_account(self):
        """Run on 2d31add: iam:CreateRole read as a deny because iam:PermissionsBoundary was sent
        with the placeholder account."""
        S.simulate(self.rows, REAL, self.fake(lambda *a: "allowed"))
        values = [v for c in self.calls for e in c[3] for v in e["ContextKeyValues"]]
        self.assertTrue(any(f":{REAL}:policy/pdr/pdr-boundary" in v for v in values))
        self.assertFalse([v for v in values if M.A in v])

    def test_a_denied_required_call_is_a_mismatch(self):
        out = S.simulate(self.rows, REAL, self.fake(lambda *a: "implicitDeny"))
        self.assertTrue(any(not r["ok"] and r["expected"] == "allow" for r in out))
        self.assertTrue(all(r["ok"] for r in out if r["expected"] == "deny"))

    def test_an_allowed_forbidden_call_is_a_mismatch(self):
        out = S.simulate(self.rows, REAL, self.fake(lambda *a: "allowed"))
        self.assertTrue(any(not r["ok"] and r["expected"] == "deny" for r in out))

    def test_errors_are_mismatches_and_carry_no_arn(self):
        def boom(*a):
            raise RuntimeError("aws iam simulate-principal-policy: AccessDenied")
        out = S.simulate(self.rows, REAL, self.fake(boom))
        self.assertFalse(any(r["ok"] for r in out))
        self.assertNotIn("arn:", " ".join(r["iam"] for r in out))

    def test_context_entries(self):
        e = S.context_entries({"aws:PrincipalArn": "x", "aws:TagKeys": ["b", "a"], "aws:RequestTag/pdr:project": "p", "f": True})
        self.assertEqual([x["ContextKeyName"] for x in e], ["aws:RequestTag/pdr:project", "aws:TagKeys", "f"])
        self.assertEqual(e[1]["ContextKeyType"], "stringList")
        self.assertEqual(e[2], {"ContextKeyName": "f", "ContextKeyValues": ["true"], "ContextKeyType": "boolean"})

    def test_output_never_carries_an_identifier(self):
        with self.assertRaises(SystemExit):
            S.sanitized("arn:aws:iam::" + "123456789" + "012:role/x")
        self.assertEqual(S.sanitized('{"role": "deploy"}'), '{"role": "deploy"}')

    def test_read_only_calls(self):
        src = (ROOT / "tools/checks/iam_simulate.py").read_text()
        verbs = {w for w in ("put-", "create-", "delete-", "update-", "attach-", "tag-") if f'"{w}' in src or f" {w}" in src}
        self.assertEqual(verbs, set())
        self.assertIn('"simulate-principal-policy"', src)


if __name__ == "__main__":
    unittest.main()


class RunGuards(unittest.TestCase):
    """D-101 rework: the report path is checked before any AWS call, and IAM throttling is retried."""

    def test_a_folder_or_a_missing_folder_as_out_stops_before_any_call(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        for out in (d, d / "missing" / "simulate.json"):
            with self.subTest(out=out), mock.patch.object(S.subprocess, "run") as run:
                self.assertEqual(S.main(["--profile", "p", "--out", str(out)]), 2)
                run.assert_not_called()
        self.assertIsNone(S.out_problem(d / "simulate.json"))

    def cli(self, *codes):
        """Fake CLI results: an error code, or None for success."""
        return [subprocess.CompletedProcess([], 0, stdout='{"ok": 1}', stderr="") if c is None else
                subprocess.CompletedProcess([], 254, stdout="", stderr=f"An error occurred ({c}) when calling ...")
                for c in codes]

    def test_throttling_is_retried_then_succeeds(self):
        waits = []
        with mock.patch.object(S.subprocess, "run", side_effect=self.cli("Throttling", "Throttling", None)), \
                mock.patch.object(S, "SLEEP", waits.append):
            self.assertEqual(S.aws("p", "iam", "simulate-principal-policy"), {"ok": 1})
        self.assertEqual(waits, [1, 2])

    def test_lasting_throttling_and_other_errors_stay_errors(self):
        n = len(S.THROTTLE_WAITS_S) + 1
        with mock.patch.object(S.subprocess, "run", side_effect=self.cli(*["Throttling"] * n)), \
                mock.patch.object(S, "SLEEP", lambda s: None), self.assertRaisesRegex(RuntimeError, "Throttling"):
            S.aws("p", "iam", "simulate-principal-policy")
        with mock.patch.object(S.subprocess, "run", side_effect=self.cli("AccessDenied")) as run, \
                self.assertRaisesRegex(RuntimeError, "AccessDenied"):
            S.aws("p", "iam", "simulate-principal-policy")
        self.assertEqual(run.call_count, 1, "only throttling is retried")

