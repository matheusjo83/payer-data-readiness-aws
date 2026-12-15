"""Campaign IAM roles left in the Terraform state are residual (0.8-70).

Cleanup execute 49459007598 (C1 rc.3 recovery): terraform destroy stopped in its plan, the sweep
removed what the inventory lists, and the inventory lists no IAM, so the campaign roles stayed while
the audit named only the network and RDS groups. Had the sweep removed those too, the deployment
would have been audited clean with its roles alive. A role leaves with terraform destroy only (from
AWS and the state together): one still in the state is residual. Standard library only.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import cleanup as C
from pdr_lifecycle import inventory

DEP = "smoke-12150119-3eff"
PREFIX = f"pdr-{DEP}"
EXPIRES = dt.datetime(2026, 12, 15, 7, 19, 58, tzinfo=dt.UTC)
ACCOUNT = "1" * 12


def state(*roles: str, others: bool = True) -> str:
    def res(t, name, attrs):
        return {"mode": "managed", "type": t, "name": name, "module": "module.iam", "instances": [{"attributes": a} for a in attrs]}
    resources = [res("aws_iam_role", "this", [{"id": r, "name": r} for r in roles])] if roles else []
    resources += [res("aws_iam_role_policy", "this", [{"id": f"{r}:inline"} for r in roles])] if roles else []
    if others:
        resources.append(res("aws_vpc", "this", [{"id": "vpc-1"}]))
    return json.dumps({"version": 4, "resources": resources})


class RolesLeftTest(unittest.TestCase):
    def test_roles_in_the_state_are_residual(self):
        left = C.roles_left(C.parse_state(state(f"{PREFIX}-states", f"{PREFIX}-exec-pipeline")))
        self.assertEqual([(r["kind"], r["id"]) for r in left], [("role", f"{PREFIX}-states"), ("role", f"{PREFIX}-exec-pipeline")])
        self.assertTrue(all(r["address"] == "module.iam.aws_iam_role.this" for r in left))

    def test_after_a_successful_destroy_nothing_is_left(self):
        self.assertEqual(C.roles_left(C.parse_state(state(others=False))), [])
        self.assertEqual(C.roles_left(None), [])  # no state at all (failed before apply)

    def test_other_state_items_are_not_counted_here(self):
        # the audit and the inventory judge them; a deleted VPC still in the state is not a role
        self.assertEqual(C.roles_left(C.parse_state(state())), [])

    def test_the_plan_leaves_roles_to_terraform_destroy(self):
        # roles are never listed by the inventory: the plan must not call them inconsistencies
        entry = C.Entry(DEP, "us-east-1", PREFIX, EXPIRES, "destroyed")
        items = C.parse_state(state(f"{PREFIX}-states", others=False))
        probed = []
        a = C.assess(entry, inventory.Inventory([], {}), items, ACCOUNT, set(), "pdr-tfstate-sim",
                     lambda item: probed.append(item) or True, lambda arn: None)
        self.assertEqual(a.inconsistencies, [])
        self.assertEqual(probed, [], "roles are not probed by the plan")


if __name__ == "__main__":
    unittest.main()
