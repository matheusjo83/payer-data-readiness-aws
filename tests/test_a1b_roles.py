"""A1b script (D-85, option B): the plan, the key guard, where it may run, the identity checks and
the scrubbing, offline. The full
flows run against moto in tools/validation/a1b_rehearsal.py. Needs boto3 (the `adapters` CI job)."""

from __future__ import annotations

import datetime as dt
import importlib.util
import sys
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

    def test_plan_holds_only_a_token_and_keys(self):
        plan = self.B.make_plan("0a1b2c3d", dt.date(2026, 12, 13))
        self.assertEqual(set(plan), {"schema", "date", "token", "keys"})
        self.assertEqual(self.B.check_plan(plan), plan["keys"])

    def test_plan_refuses_bad_inputs(self):
        for token in ("0a1b2c3", "0A1B2C3D", "", "0a1b2c3d0"):
            with self.assertRaises(self.B.A.Stop):
                self.B.make_plan(token, dt.date(2026, 12, 13))
        plan = self.B.make_plan("0a1b2c3d", dt.date(2026, 12, 13))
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

    def test_main_and_the_workflow_file_only(self):
        good = {"GITHUB_REF": "refs/heads/main",
                "GITHUB_WORKFLOW_REF": "owner/repo/.github/workflows/campaign.yml@refs/heads/main"}
        self.B.check_where(good)
        for bad in ({**good, "GITHUB_REF": "refs/heads/a1b-option-b"}, {**good, "GITHUB_REF": "refs/tags/v0.8.0"},
                    {**good, "GITHUB_WORKFLOW_REF": "owner/repo/.github/workflows/other.yml@refs/heads/main"},
                    {**good, "GITHUB_WORKFLOW_REF": "owner/repo/.github/workflows/campaign.yml@refs/heads/x"}, {}):
            with self.assertRaises(self.B.A.Stop):
                self.B.check_where(bad)

    def test_identity_needs_the_role_arn_of_its_own_role(self):
        for arn in ("", "arn:aws:iam::111111111111:role/pdr-github-deploy", "arn:aws:iam::111111111111:role/pdr/pdr-github-run",
                    "arn:aws:iam::111111111111:role/pdr/pdr-github-publish"):
            with self.assertRaises(self.B.A.Stop):
                self.B.check_identity(None, "deploy", arn)  # refused before any AWS call

    def test_nothing_identifying_leaves_the_script(self):
        acct, bucket = "1" * 12, "pdr-tfstate-example-1"
        arn = "arn:aws:iam::111111111111:role/pdr/pdr-github-run"
        text = self.B.safe(f"x {acct} {arn} {bucket} s3://{bucket}/leases/a AKIA" + "A" * 16 + " secret-value",
                           "secret-value")
        for v in (acct, arn, bucket, "AKIA", "secret-value"):
            self.assertNotIn(v, text)
        self.assertFalse(hasattr(self.B, "account_sha256") or hasattr(self.B, "bucket_hmac"),
                         "no hash of an identifier is computed")

    def test_run_proves_the_bucket_only_with_a_200_on_the_registry(self):
        keys = self.B.keys_for("20261213", "0a1b2c3d")

        class G:
            def __init__(self, status):
                self.status, self.calls = status, []

            def head_registry(self):
                return {"status": self.status, "code": str(self.status)}

            def call(self, op, key, **kw):  # pragma: no cover - must not be reached
                self.calls.append(op)
                raise AssertionError("a lease call before the bucket was shown")

        for status in (403, 404, 301, None):
            g = G(status)
            with self.assertRaises(self.B.A.Stop):
                self.B.run_has_no_lease_access(g, keys, {"final": {}})
            self.assertEqual(g.calls, [])

    def test_no_client_retries(self):
        """Identity and listing clients make one attempt (the lease client already does, a1a_lease)."""
        seen = []

        class Session:
            def client(self, name, **kw):
                seen.append((name, kw.get("config")))
                raise self.Done

            class Done(Exception):
                pass

        sess = Session()
        for call in (lambda: self.B.check_identity(sess, "deploy", "arn:aws:iam::111111111111:role/pdr/pdr-github-deploy"),
                     lambda: self.B.find_bucket(sess)):
            with self.assertRaises(Session.Done):
                call()
        self.assertEqual([n for n, _ in seen], ["sts", "s3"])
        for _, cfg in seen:
            self.assertEqual(cfg.retries, {"total_max_attempts": 1})

    def test_every_aws_client_of_the_scripts_has_no_retry(self):
        """Static: every client the A1b path creates passes a one-attempt config (a1b_roles.py in full;
        from a1a_lease.py only Guarded.client, the S3 client A1b uses; A1a's own identity call is not
        on the A1b path and stays as recorded). A mutation that drops the config is caught."""
        import inspect
        import re as _re
        rx = _re.compile(r"session\.client\(([^()]*(?:\([^()]*\))?[^()]*)\)")

        def missing(text):
            return [m.group(0) for m in rx.finditer(text) if "config=" not in m.group(1)]

        for name, text in (("a1b_roles.py", (ROOT / "tools/validation/a1b_roles.py").read_text()),
                           ("a1a_lease.Guarded.client", inspect.getsource(self.B.A.Guarded.client))):
            self.assertTrue(rx.search(text), name)
            self.assertEqual(missing(text), [], name)
        self.assertIs(self.B.Guarded.client, self.B.A.Guarded.client, "A1b's guard keeps the one-attempt client")
        roles = (ROOT / "tools/validation/a1b_roles.py").read_text()
        self.assertTrue(missing(roles.replace(", config=NO_RETRY)", ")", 1)), "mutation: a client without config")
        self.assertIn('NO_RETRY = Config(retries={"total_max_attempts": 1})', roles)
        lease = (ROOT / "tools/validation/a1a_lease.py").read_text()
        self.assertIn('Config(retries={"total_max_attempts": 1}', lease)

if __name__ == "__main__":
    unittest.main()
