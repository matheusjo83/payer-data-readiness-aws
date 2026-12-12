"""tools/validation/f12_dryrun.py against moto (the fake cloud), never AWS. The authorization
decision of the temporary role is simulated with the offline evaluator of tests/test_f12_nat_endpoint.py
(the cleanup role's tag allow and the F-12 denies); moto creates and removes the resources.
Checks: every case decided as the policies say; teardown removes exactly what the run created on
every failure path, never a default or foreign VPC; the NAT lifetime limit; the CLI refusals; one
attempt per AWS call. Needs moto and boto3 (tools/requirements-dev.txt)."""

from __future__ import annotations

import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "validation"))
sys.path.insert(0, str(ROOT / "tests"))

try:
    import boto3
    from botocore.exceptions import ClientError
    from moto import mock_aws
except ImportError:  # pragma: no cover
    boto3 = None

import f12_dryrun as F

if boto3 is not None:
    from test_f12_nat_endpoint import denies  # the offline F-12 evaluator

PROJECT = "payer-data-readiness"


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


def allowed(tags: dict, action: str) -> bool:
    """The cleanup role's NetworkRemove allow (project tag, deployment tag present) minus the F-12 denies."""
    return tags.get("pdr:project") == PROJECT and "pdr:deployment-id" in tags and not denies(tags, action)


class RoleEc2:
    """The temporary role's EC2 client: DryRun decided by the offline evaluator, real calls by moto."""

    def __init__(self, ec2, permissive=False):
        self.ec2, self.permissive = ec2, permissive

    def _tags(self, rid):
        r = self.ec2.describe_tags(Filters=[{"Name": "resource-id", "Values": [rid]}])["Tags"]
        return {t["Key"]: t["Value"] for t in r}

    def _decide(self, rid, action):
        ok = self.permissive or allowed(self._tags(rid), action)
        code = "DryRunOperation" if ok else "UnauthorizedOperation"
        raise ClientError({"Error": {"Code": code, "Message": code}}, action)

    def delete_vpc_endpoints(self, VpcEndpointIds, DryRun=False):
        if DryRun:
            self._decide(VpcEndpointIds[0], "ec2:DeleteVpcEndpoints")
        return self.ec2.delete_vpc_endpoints(VpcEndpointIds=VpcEndpointIds)

    def delete_nat_gateway(self, NatGatewayId, DryRun=False):
        if DryRun:
            self._decide(NatGatewayId, "ec2:DeleteNatGateway")
        return self.ec2.delete_nat_gateway(NatGatewayId=NatGatewayId)


@unittest.skipIf(boto3 is None, "moto or boto3 not installed")
class F12DryRunTest(unittest.TestCase):
    def setUp(self):
        env = {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing", "AWS_DEFAULT_REGION": "us-east-1"}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        self.moto = mock_aws()
        self.moto.start()
        base = boto3.Session(region_name="us-east-1")
        iam = base.client("iam")
        trust = json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"AWS": "*"}, "Action": "sts:AssumeRole"}]})
        iam.create_role(RoleName="AWSReservedSSO_Admin_test", AssumeRolePolicyDocument=trust)
        iam.create_role(RoleName="pdr-github-cleanup", Path="/pdr/", AssumeRolePolicyDocument=trust)
        iam.put_role_policy(RoleName="pdr-github-cleanup", PolicyName="pdr-github-cleanup-policy",
                            PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "ec2:Describe*", "Resource": "*"}]}))
        pol = iam.create_policy(PolicyName="pdr-github-network-guardrails", Path="/pdr/",
                                PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Deny", "Action": "ec2:DeleteNatGateway", "Resource": "*", "Condition": {"Null": {"aws:ResourceTag/Name": "true"}}}]}))
        iam.attach_role_policy(RoleName="pdr-github-cleanup", PolicyArn=pol["Policy"]["Arn"])
        c = base.client("sts").assume_role(RoleArn=iam.get_role(RoleName="AWSReservedSSO_Admin_test")["Role"]["Arn"], RoleSessionName="operator")["Credentials"]
        names = (("access_key_id", "AccessKeyId"), ("secret_access_key", "SecretAccessKey"), ("session_token", "SessionToken"))
        self.op = boto3.Session(region_name="us-east-1", **{f"aws_{k}": c[v] for k, v in names})
        self.ec2 = base.client("ec2")
        self.default_vpc = next(v["VpcId"] for v in self.ec2.describe_vpcs()["Vpcs"] if v.get("IsDefault"))
        self.foreign = self.ec2.create_vpc(CidrBlock="10.9.0.0/24")["Vpc"]["VpcId"]

    def tearDown(self):
        self.moto.stop()
        self.env.stop()

    def run_f12(self, permissive=False, fail=None, max_nat_s=1800, cls=None, only="all"):
        ec2 = self.ec2

        class T(cls or F.Run):
            def assume(self):
                if fail == "assume":
                    raise RuntimeError("injected: assume")
                return "role-session"

            def client(self, svc, session=None):
                if session == "role-session":
                    return RoleEc2(ec2, permissive)
                return super().client(svc, session)

            def create(self):
                if fail == "create":
                    self.ledger.vpc = None
                    ec2c = self.client("ec2")
                    self.ledger.vpc = ec2c.create_vpc(CidrBlock=F.VPC_CIDR, TagSpecifications=[{"ResourceType": "vpc", "Tags": F.tag_list(F.legit_tags(self.i, "vpc"))}])["Vpc"]["VpcId"]
                    raise RuntimeError("injected: create")
                super().create()

            def run_cases(self, role):
                if fail == "cases":
                    raise RuntimeError("injected: cases")
                super().run_cases(role)

        run = T(self.op, "0a1b2c3d", "12122300", clock=Clock(), max_nat_s=max_nat_s, poll_s=1, only=only)
        return run.execute(), run

    def assert_clean(self, run):
        inv = run.report["inventory_after"]
        self.assertEqual({k: v for k, v in inv.items() if v}, {}, inv)
        vpcs = {v["VpcId"] for v in self.ec2.describe_vpcs()["Vpcs"]}
        self.assertIn(self.default_vpc, vpcs, "the default VPC is never touched")
        self.assertIn(self.foreign, vpcs, "a VPC this run did not create is never touched")

    def test_every_case_as_the_policies_say_and_nothing_left(self):
        code, run = self.run_f12()
        self.assertEqual(code, 0, run.report)
        cases = run.report["cases"]
        self.assertEqual(len(cases), 15)
        self.assertTrue(all(c["pass"] for c in cases), cases)
        self.assertEqual(sorted({c["case"] for c in cases if c["decision"] == "allow"}), ["legitimate", "legitimate, real delete"])
        self.assertFalse(run.report["critical"])
        self.assert_clean(run)
        text = json.dumps(run.report)
        self.assertIsNone(re.search(r"\d{12}|arn:aws", text), "no account ID or ARN in the report")

    def test_an_unexpected_allow_fails_the_run_and_still_tears_down(self):
        code, run = self.run_f12(permissive=True)
        self.assertEqual(code, 2)
        self.assertTrue(any(not c["pass"] for c in run.report["cases"]))
        self.assert_clean(run)

    def test_teardown_on_every_failure_path(self):
        for fail in ("create", "assume", "cases"):
            with self.subTest(fail):
                code, run = self.run_f12(fail=fail)
                self.assertEqual(code, 2, run.report)
                self.assertIn("injected", run.report["stopped"])
                self.assertFalse(run.report["critical"], run.report["teardown"])
                self.assert_clean(run)

    def throttling(self, times, code="RequestLimitExceeded"):
        """A Run whose operator EC2 client rejects the first `times` endpoint creations with `code`."""
        from botocore.exceptions import ClientError
        state = {"left": times, "calls": 0}

        class Throttled:
            def __init__(self, inner):
                self.inner = inner

            def __getattr__(self, name):
                attr = getattr(self.inner, name)
                if name != "create_vpc_endpoint":
                    return attr

                def call(**kw):
                    state["calls"] += 1
                    if state["left"] > 0:
                        state["left"] -= 1
                        raise ClientError({"Error": {"Code": code, "Message": "rate"}}, "CreateVpcEndpoint")
                    assert kw.get("ClientToken"), "an endpoint creation always carries a ClientToken"
                    return attr(**kw)
                return call

        class Run(F.Run):
            def client(self, svc, session=None):
                c = super().client(svc, session)
                return Throttled(c) if svc == "ec2" and session is None else c
        return Run, state

    def test_o1_throttled_creation_is_retried_with_backoff_and_completes(self):
        # The first O-1 run (2026-12-12) stopped on RequestLimitExceeded during creation.
        cls, _state = self.throttling(2)
        code, run = self.run_f12(cls=cls)
        self.assertEqual(code, 0, run.report)
        self.assertEqual(run.report["throttle_retries"], 2)
        self.assertEqual(len(run.report["cases"]), 15)
        self.assert_clean(run)

    def test_persistent_throttling_stops_after_the_bounded_attempts_and_tears_down(self):
        cls, state = self.throttling(99)
        code, run = self.run_f12(cls=cls)
        self.assertEqual(code, 2)
        self.assertIn("RequestLimitExceeded", run.report["stopped"])
        self.assertEqual(state["calls"], F.THROTTLE_ATTEMPTS)
        self.assert_clean(run)

    def test_other_errors_are_never_retried(self):
        cls, state = self.throttling(1, code="InvalidParameterValue")
        code, run = self.run_f12(cls=cls)
        self.assertEqual(code, 2)
        self.assertEqual(state["calls"], 1)
        self.assertNotIn("throttle_retries", run.report)
        self.assert_clean(run)

    def test_endpoints_only_scope_creates_no_nat_gateway(self):
        # Third F-12 run, if authorized: the two inconclusive endpoint cases, without NAT cost.
        code, run = self.run_f12(only="endpoints")
        self.assertEqual(code, 0, run.report)
        self.assertEqual([c["resource"] for c in run.report["cases"]], ["vpc-endpoint"] * 8)
        self.assertTrue(all(c["pass"] for c in run.report["cases"]))
        self.assertIsNone(run.ledger.nat)
        self.assertEqual(self.ec2.describe_nat_gateways()["NatGateways"], [])
        self.assert_clean(run)

    def test_dryrun_calls_are_spaced_and_never_retried(self):
        from botocore.exceptions import ClientError
        calls = []

        class Once(RoleEc2):
            def delete_vpc_endpoints(self, **kw):
                if kw.get("DryRun"):
                    calls.append(kw["VpcEndpointIds"][0])
                    if len(calls) == 2:
                        raise ClientError({"Error": {"Code": "RequestLimitExceeded", "Message": "rate"}}, "DeleteVpcEndpoints")
                return super().delete_vpc_endpoints(**kw)

        class T(F.Run):
            def client(self, svc, session=None):
                return Once(self_ec2, False) if session == "role-session" else super().client(svc, session)

            def assume(self):
                return "role-session"
        self_ec2 = self.ec2
        clock = Clock()
        run = T(self.op, "0a1b2c3d", "12122300", clock=clock, poll_s=1, only="endpoints")
        code = run.execute()
        self.assertEqual(code, 2)
        self.assertEqual(len(calls), 7, "one DryRun per case: a throttled DryRun is not retried")
        self.assertEqual(sum(c["decision"] == "error" for c in run.report["cases"]), 1)
        self.assertGreaterEqual(clock.t, 7 * F.DRYRUN_PACE_S)
        self.assert_clean(run)

    def test_nat_lifetime_limit_stops_and_tears_down(self):
        code, run = self.run_f12(max_nat_s=1)
        self.assertEqual(code, 2)
        self.assertIn("maximum lifetime", run.report["stopped"])
        self.assert_clean(run)

    def test_a_guard_refusal_in_teardown_is_recorded_and_teardown_continues(self):
        class Tampered(F.Run):
            def teardown(self):
                self.ledger.endpoints["planted"] = "vpce-not-ours"
                self.guard.ledger = F.Ledger(vpc=self.ledger.vpc, subnet=self.ledger.subnet, nat=self.ledger.nat,
                                             endpoints={k: v for k, v in self.ledger.endpoints.items() if k != "planted"},
                                             role=self.ledger.role, deleted=self.ledger.deleted)
                super().teardown()
        code, run = self.run_f12(cls=Tampered)
        self.assertEqual(code, 3, "an incomplete teardown is critical")
        self.assertTrue(any("refused" in x for x in run.report["teardown"]), run.report["teardown"])
        self.assertTrue(any(x["what"] == "temporary role" and x["ok"] for x in run.report["teardown"]))

    def test_guard_refuses_default_foreign_and_unknown(self):
        ledger = F.Ledger(vpc="vpc-own", subnet="subnet-own", nat="nat-own", endpoints={"x": "vpce-own"})
        g = F.Guard(frozenset({"vpc-default"}), ledger)
        g.check("nat", "nat-own", "vpc-own")
        for kind, rid, vpc in (("nat", "nat-other", "vpc-own"), ("endpoint", "vpce-own", "vpc-default"),
                               ("endpoint", "vpce-own", None), ("endpoint", "vpce-own", "vpc-other"), ("vpc", None, "vpc-own")):
            with self.subTest((kind, rid, vpc)), self.assertRaises(F.Refused):
                g.check(kind, rid, vpc)
        own_default = F.Guard(frozenset({"vpc-own"}), ledger)
        with self.assertRaises(F.Refused):
            own_default.check("vpc", "vpc-own", "vpc-own")

    def test_preflight_refuses_a_non_operator_identity(self):
        run = F.Run(boto3.Session(region_name="us-east-1"), "0a1b2c3d", "12122300", clock=Clock())
        self.assertEqual(run.execute(), 4)
        self.assertIn("Identity Center", run.report["stopped"])
        self.assertEqual(run.report["teardown"], [], "nothing created, nothing to tear down")
        self.assertIsNone(run.report["inventory_after"])


class F12CliTest(unittest.TestCase):
    def test_refusals_before_any_aws_call(self):
        with mock.patch.dict(sys.modules, {"boto3": None}):
            for argv in (["--profile", "p", "--confirm", "yes", "--out", "o"],
                         ["--profile", "p", "--confirm", "F12", "--out", "o", "--token", "XYZ"],
                         ["--profile", "p", "--confirm", "F12", "--out", "o", "--max-nat-minutes", "60"]):
                self.assertEqual(F.main(argv), 4, argv)

    def test_custom_endpoint_refused(self):
        with mock.patch.dict(os.environ, {"AWS_ENDPOINT_URL": "http://h:1"}), mock.patch.dict(sys.modules, {"boto3": None}):
            self.assertEqual(F.main(["--profile", "p", "--confirm", "F12", "--out", "o"]), 4)

    def test_one_attempt_per_call_and_no_other_client(self):
        src = (ROOT / "tools/validation/f12_dryrun.py").read_text()
        self.assertEqual(len(re.findall(r"\.client\(", src)), len(re.findall(r"self\.client\(", src)) + 1,
                         "every AWS client comes from Run.client")
        self.assertIn('retries={"total_max_attempts": 1}', src)

    def test_cases_cover_the_record(self):
        c = F.cases(F.ids("0a1b2c3d", "12122300"), "nat")
        self.assertEqual(sum(1 for _t, e in c.values() if e == "allow"), 1)
        self.assertEqual(len(c), 7)


if __name__ == "__main__":
    unittest.main()
