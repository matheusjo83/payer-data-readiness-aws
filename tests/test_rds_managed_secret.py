"""The master secret RDS manages for an instance (C1 rc.3 cycle 1, run 49437070391).

RDS names it `rds!db-<uuid>` and copies the instance's tags to it, so the cleanup's name check
refused the whole deployment. It is accepted only when the association is proven both ways; it is
then left to RDS (a wait), never deleted here. Standard library only.
"""

from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import cleanup as C
from pdr_lifecycle import inventory
from pdr_lifecycle.tags import PROJECT

EXPIRES = dt.datetime(2026, 12, 15, 7, 19, 58, tzinfo=dt.UTC)
STAMP = EXPIRES.strftime("%Y-%m-%dT%H:%M:%SZ")
DEP, OTHER = "smoke-12150119-3eff", "smoke-12150119-0bad"
PREFIX = f"pdr-{DEP}"
ACCOUNT = "1" * 12
BUCKET = "pdr-tfstate-sim"
UUID = "b3f50063-5b02-4984-a09e-3d3f920f3968"
NAME = f"rds!db-{UUID}"


def arn(service: str, resource: str) -> str:
    """Built from parts, so no literal ARN with an account ID appears in the source."""
    parts = ("arn", "aws", service, "us-east-1", ACCOUNT, resource)
    return ":".join(parts)


SECRET_ARN = arn("secretsmanager", f"secret:{NAME}-EdpHmq")
PRIMARY = arn("rds", f"db:{PREFIX}-legacy")


def tags(dep=DEP, **extra):
    return {"pdr:project": PROJECT, "pdr:deployment-id": dep, "pdr:expires-at": STAMP, **extra}


def db(ident=f"{PREFIX}-legacy", master=SECRET_ARN, dep=DEP):
    db_arn = arn("rds", f"db:{ident}")
    return inventory.Resource("rds", "db-instance", ident, tags(dep), "available",
                              attrs={"arn": db_arn, "master_secret_arn": master})


def secret(name=NAME, owner="rds", reserved="rds", primary=PRIMARY,
           secret_arn=SECRET_ARN, dep=DEP, **extra):
    t = tags(dep, **extra)
    if reserved:
        t["aws:secretsmanager:owningService"] = reserved
    if primary:
        t["aws:rds:primaryDBInstanceArn"] = primary
    return inventory.Resource("secretsmanager", "secret", name, t, attrs={"arn": secret_arn, "owning_service": owner})


class RdsManagedSecretTest(unittest.TestCase):
    def assess(self, *resources):
        entry = C.Entry(DEP, "us-east-1", PREFIX, EXPIRES, "active")
        state = [C.StateItem(r.kind, r.id, f"aws_x.{r.kind}") for r in resources if r.kind == "db-instance"]
        return C.assess(entry, inventory.Inventory(list(resources), {}), state, ACCOUNT, set(), BUCKET,
                        lambda item: True, lambda arn: None)

    def outcome(self, a, name=NAME):
        if any(s["id"] == name for s, _ in a.waits):
            return "wait"
        if any(r.id == name for r in a.eligible):
            return "eligible"
        if any(s["id"] == name for s, _ in a.retained):
            return "retained"
        return "inconsistent" if any(name in i for i in a.inconsistencies) else "absent"

    def test_proven_secret_is_left_to_rds(self):
        a = self.assess(db(), secret())
        self.assertEqual(self.outcome(a), "wait")
        self.assertEqual(a.inconsistencies, [])
        self.assertEqual([r.id for r in a.eligible], [f"{PREFIX}-legacy"], "the instance itself stays eligible")

    def test_secret_of_another_deployments_instance(self):
        other = db(ident=f"pdr-{OTHER}-legacy", dep=DEP)  # listed for this deployment, named for another
        a = self.assess(other, secret(primary=other.attrs["arn"]))
        self.assertEqual(self.outcome(a), "inconsistent")

    def test_secret_tagged_for_another_deployment(self):
        a = self.assess(db(), secret(dep=OTHER))
        self.assertEqual(self.outcome(a), "inconsistent")
        self.assertTrue(any("ownership tags" in i for i in a.inconsistencies))

    def test_secret_without_a_proven_instance(self):
        cases = {
            "instance not in the deployment's inventory": (secret(primary=arn("rds", "db:x")),),
            "no primary instance tag": (db(), secret(primary=None)),
            "instance names another master secret": (db(master=SECRET_ARN + "x"), secret()),
            "instance has no managed master secret": (db(master=None), secret()),
            "secret ARN unknown": (db(), secret(secret_arn=None)),
        }
        for label, resources in cases.items():
            with self.subTest(label):
                self.assertEqual(self.outcome(self.assess(*resources)), "inconsistent")

    def test_permanent_secret_is_kept(self):
        a = self.assess(db(), secret(**{"pdr:lifecycle": "permanent"}))
        self.assertEqual(self.outcome(a), "retained")

    def test_similar_name_not_managed_by_rds(self):
        cases = {
            "owning service missing": secret(owner=None),
            "reserved tag missing": secret(reserved=None),
            "owned by another service": secret(owner="appflow", reserved="appflow"),
            "prefix only": secret(name="rds!db-backup"),
            "not the RDS name form": secret(name=f"rds-db-{UUID}"),
        }
        for label, s in cases.items():
            with self.subTest(label):
                self.assertEqual(self.outcome(self.assess(db(), s), s.id), "inconsistent")

    def test_other_names_are_still_checked(self):
        a = self.assess(db(), inventory.Resource("secretsmanager", "secret", "elsewhere/creds", tags(),
                                                 attrs={"arn": "x", "owning_service": None}))
        self.assertTrue(any("elsewhere/creds" in i for i in a.inconsistencies))


if __name__ == "__main__":
    unittest.main()
