"""The keyed plan handoff of `cleanup.yml` (plan job -> execute job).

The recovery of `smoke-12131709-1158` (run 49171278579) found that an empty plan, the expected
plan for a deployment that created nothing, was refused as "cannot be checked without its salt":
an empty hash list was read as a missing one. No test covered the keyed path before.
"""
from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import cleanup as C

SALT, OTHER = "ab" * 32, "cd" * 32
TD = "arn:aws:ecs:us-east-1:111111111111:task-definition/pdr-smoke-12131709-1158-pipeline:1"


def plan(keys: list[str]) -> dict:
    return {"deployment_id": "smoke-12131709-1158", "generated_at": "2026-12-13T22:15:59+00:00",
            "eligible": keys, "digest": hashlib.sha256("\n".join(keys).encode()).hexdigest()}


def assessment(task_definitions: list[str]) -> C.Assessment:
    return C.Assessment(task_definitions=task_definitions)


class Handoff(unittest.TestCase):
    def test_empty_plan_is_valid_and_allows_nothing(self):
        h = C.handoff(plan([]), SALT)
        self.assertEqual((h["eligible_count"], h["hashes"]), (0, []))
        self.assertEqual(C.compare_with_plan(h, assessment([]), SALT), [])
        self.assertEqual(C.allowed_keys(h, assessment([]), SALT), set())

    def test_empty_plan_still_refuses_anything_found_since(self):
        h = C.handoff(plan([]), SALT)
        problems = C.compare_with_plan(h, assessment([TD]), SALT)
        self.assertEqual(problems, [f"not in the plan: ecs:task-definition:{TD}"])

    def test_empty_plan_with_another_salt_is_refused(self):
        h = C.handoff(plan([]), SALT)
        self.assertEqual(C.compare_with_plan(h, assessment([]), OTHER), ["the plan handoff was not made with this salt"])

    def test_missing_salt_or_hashes_is_refused(self):
        h = C.handoff(plan([]), SALT)
        for salt, doc in ((None, h), ("", h), ("zz" * 32, h), (SALT, {k: v for k, v in h.items() if k != "hashes"}),
                          (SALT, {**h, "hashes": None})):
            with self.subTest(salt=salt, keys=sorted(doc)):
                self.assertEqual(C.compare_with_plan(doc, assessment([]), salt),
                                 ["the plan handoff cannot be checked without its salt"])

    def test_count_must_match(self):
        h = C.handoff(plan([]), SALT)
        for doc in ({**h, "eligible_count": 1}, {k: v for k, v in h.items() if k != "eligible_count"}):
            with self.subTest(doc=doc):
                self.assertEqual(C.compare_with_plan(doc, assessment([]), SALT),
                                 ["the plan handoff does not match its eligible count"])

    def test_non_empty_plan_unchanged(self):
        keys = assessment([TD]).keys()
        h = C.handoff(plan(keys), SALT)
        self.assertEqual(C.compare_with_plan(h, assessment([TD]), SALT), [])
        self.assertEqual(C.allowed_keys(h, assessment([TD]), SALT), set(keys))
        self.assertEqual(C.compare_with_plan(h, assessment([TD]), OTHER), [f"not in the plan: {keys[0]}"])

    def test_the_handoff_carries_no_identifier(self):
        h = C.handoff(plan(assessment([TD]).keys()), SALT)
        self.assertNotIn("111111111111", str(h))
        self.assertNotIn("task-definition", str(h))

    def test_a_public_salt_does_not_reveal_the_account(self):
        """0.8-53: the salt is printed in the public step logs. With it, an attacker can test
        guesses against the published hashes; the account ID must not be one of them."""
        h = C.handoff(plan(assessment([TD]).keys()), SALT)
        guesses = {acct: C.handoff(plan(assessment([TD.replace("111111111111", acct)]).keys()), SALT)["hashes"]
                   for acct in ("111111111111", "222222222222", "9" * 12)}
        self.assertEqual(len({tuple(v) for v in guesses.values()}), 1)
        self.assertEqual(guesses["222222222222"], h["hashes"])
        # the deployment's own names still count: another task definition is not in the plan
        other = TD.replace("pipeline:1", "pipeline:2")
        self.assertEqual(C.compare_with_plan(h, assessment([other]), SALT), [f"not in the plan: ecs:task-definition:{other}"])


if __name__ == "__main__":
    unittest.main()
