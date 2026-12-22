"""The C1 requirements check counts a permission only when the role's policy and the permissions
boundary both allow it (0.8-95: v0.8.0-rc.6 failed on AWS where only the policy did). No Terraform."""

import copy
import json
import unittest
from pathlib import Path

from tools.contract import requirements as R

ROOT = Path(__file__).resolve().parents[1]
MACHINES = ("lakehouse-full-refresh", "legacy-cdc-refresh", "scale-benchmark")
SM = "arn:aws:states:us-east-1:111111111111:stateMachine:"


def contract(actions=("states:ListExecutions",), resource=SM + "pdr-smoke-r1-*") -> dict:
    return {"region": "us-east-1", "account": "111111111111", "name_prefix": "pdr-smoke-r1",
            "boundary": copy.deepcopy(R.boundary()),
            "machines": {m: {"States": {"OneRunAtATime": json.loads(
                (ROOT / f"infra/state-machines/{m}.asl.json").read_text())["States"]["OneRunAtATime"]}} for m in MACHINES},
            "policies": {"states": {"Statement": [
                {"Sid": "OneRunAtATime", "Effect": "Allow", "Action": list(actions), "Resource": [resource]}]}}}


def without(c: dict, action: str) -> dict:
    for s in c["boundary"]["Statement"]:
        if s["Sid"] == "WorkloadCeiling":
            s["Action"].remove(action)
    return c


class BoundaryTest(unittest.TestCase):
    def test_c95_the_state_machines_may_list_their_own_runs(self):
        self.assertEqual(R.call_problems(contract()) + R.ceiling_problems(contract()), [])

    def test_c95_the_rc6_boundary_is_refused_for_every_machine_that_lists_runs(self):
        c = without(contract(), "states:ListExecutions")
        self.assertEqual([p[0] for p in R.call_problems(c)], list(MACHINES))
        self.assertEqual([(r, s) for r, s, _ in R.ceiling_problems(c)], [("states", "OneRunAtATime")])

    def test_c95_a_missing_role_policy_is_still_refused(self):
        self.assertEqual(len(R.call_problems(contract(actions=("states:StartExecution",)))), 3)

    def test_c95_the_boundary_keeps_listing_to_campaign_state_machines(self):
        c = contract(resource="*")
        self.assertFalse(R.allowed(c, "states", "states:ListExecutions", SM + "other"))
        self.assertTrue(R.allowed(c, "states", "states:ListExecutions", SM + "pdr-smoke-r1-prepare"))

    def test_c95_a_call_the_check_does_not_know_is_reported(self):
        c = contract()
        c["machines"]["legacy-cdc-refresh"]["States"]["New"] = {"Type": "Task", "Resource": "arn:aws:states:::sns:publish", "Parameters": {}}
        self.assertEqual([p[1] for p in R.call_problems(c)], ["New"])


if __name__ == "__main__":
    unittest.main()
