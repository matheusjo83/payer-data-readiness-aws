"""A1b script (D-85, option B): the plan, the key guard and the identity hashes, offline. The full
flows run against moto in tools/validation/a1b_rehearsal.py. Needs boto3 (the `adapters` CI job)."""

from __future__ import annotations

import datetime as dt
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    import boto3
except ImportError:  # pragma: no cover
    boto3 = None


def load():
    sys.path.insert(0, str(ROOT / "tools/validation"))
    spec = importlib.util.spec_from_file_location("a1b_roles", ROOT / "tools/validation/a1b_roles.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@unittest.skipIf(boto3 is None, "boto3 not installed")
class A1bPlanTest(unittest.TestCase):
    def setUp(self):
        self.B = load()

    def test_keys_are_never_deployment_leases(self):
        keys = self.B.keys_for("20261213", "0a1b2c3d")
        self.assertEqual(set(keys), {"deploy", "cleanup", "run"})
        for k in keys.values():
            self.assertRegex(k, self.B.KEY_RE)
            self.assertTrue(k.startswith("leases/a1b-validation-"))

    def test_plan_has_no_account_and_no_account_hash(self):
        account = "1" * 12
        plan = self.B.make_plan("0a1b2c3d", account, dt.date(2026, 12, 13))
        text = str(plan)
        self.assertNotIn(account, text)
        self.assertNotIn(self.B.account_sha256(account), text)
        self.assertEqual(self.B.check_plan(plan), plan["keys"])

    def test_plan_refuses_bad_inputs(self):
        for token, account in (("0a1b2c3", "1" * 12), ("0a1b2c3d", "12345"), ("0a1b2c3d", "")):
            with self.assertRaises(self.B.A.Stop):
                self.B.make_plan(token, account, dt.date(2026, 12, 13))
        plan = self.B.make_plan("0a1b2c3d", "1" * 12, dt.date(2026, 12, 13))
        plan["keys"]["deploy"] = "leases/other.json"
        with self.assertRaises(self.B.A.Stop):
            self.B.check_plan(plan)

    def test_guard_refuses_everything_outside_the_plan(self):
        keys = set(self.B.keys_for("20261213", "0a1b2c3d").values())
        g = self.B.Guarded.__new__(self.B.Guarded)
        g.keys = keys
        for k in ("leases/other.json", "registry/deployments.json", "guardrails/terraform.tfstate",
                  "leases/a1b-validation-20261213-0a1b2c3d-audit.json",
                  "leases/a1a-validation-20261212-4a559e8d.json"):
            with self.assertRaises(self.B.A.Stop):
                g.guard(k)
        for k in keys:
            self.assertEqual(g.guard(k), k)

    def test_identity_needs_the_preflight_hash(self):
        with self.assertRaises(self.B.A.Stop):
            self.B.check_identity(None, "deploy", "")

    def test_bucket_hmac_needs_the_salt_and_matches_only_the_same_name(self):
        salt = "ab" * 32
        self.assertEqual(self.B.bucket_hmac(salt, "pdr-tfstate-x"), self.B.bucket_hmac(salt, "pdr-tfstate-x"))
        self.assertNotEqual(self.B.bucket_hmac(salt, "pdr-tfstate-x"), self.B.bucket_hmac(salt, "pdr-tfstate-y"))
        self.assertNotEqual(self.B.bucket_hmac(salt, "pdr-tfstate-x"), self.B.bucket_hmac("cd" * 32, "pdr-tfstate-x"))
        with tempfile.NamedTemporaryFile("r") as f:
            old = os.environ.get("GITHUB_OUTPUT")
            os.environ["GITHUB_OUTPUT"] = f.name
            try:
                with self.assertRaises(self.B.A.Stop):
                    self.B.publish_bucket_hmac("short", "pdr-tfstate-x")
                self.B.publish_bucket_hmac(salt, "pdr-tfstate-x")
                self.assertEqual(f.read().strip(), "bucket_hmac=" + self.B.bucket_hmac(salt, "pdr-tfstate-x"))
            finally:
                if old is None:
                    os.environ.pop("GITHUB_OUTPUT")
                else:
                    os.environ["GITHUB_OUTPUT"] = old


if __name__ == "__main__":
    unittest.main()
