"""F-12: NAT gateways and VPC endpoints, whose removals carry no ec2:Vpc key (document 17, F-12).

IAM keeps them only by their tags (modules/iam-guardrails, tested by terraform test and the IAM
mutations); the code must keep everything else out, fail closed: the deployment and the project,
the VPC (known, of the deployment, not a default VPC), the registry's name prefix, the permanent
tag, the state, and every read. Standard library only; never AWS.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
import typing
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import cleanup as C
from pdr_lifecycle import inventory, watchdog
from pdr_lifecycle.tags import PROJECT, belongs

NOW = dt.datetime(2026, 12, 12, 12, 0, tzinfo=dt.UTC)
EXPIRES = NOW - dt.timedelta(hours=1)  # expired: the watchdog may select
DEP = "smoke-12121100-ab12"
PREFIX = f"pdr-smoke-{DEP.split('-', 1)[1]}"
ACCOUNT = "1" * 12
BUCKET = "pdr-tfstate-sim"
DEFAULT = "vpc-default0"
OWN_VPC = "vpc-own00001"
OTHER_VPC = "vpc-other0001"
STAMP = EXPIRES.strftime("%Y-%m-%dT%H:%M:%SZ")
TAGS = {"pdr:project": PROJECT, "pdr:deployment-id": DEP, "pdr:expires-at": STAMP}


def nat(tags=None, vpc=OWN_VPC, rid="nat-0001", name=f"{PREFIX}-nat", kind="nat-gateway"):
    t = dict(TAGS if tags is None else tags)
    if name is not None:
        t["Name"] = name
    attrs = {} if vpc is None else {"vpc_id": vpc}
    return inventory.Resource("ec2", kind, rid, t, "available", attrs=attrs)


def endpoint(**kw):
    return nat(**{"kind": "vpc-endpoint", "rid": "vpce-0001", "name": f"{PREFIX}-s3", **kw})


def own_vpc(vpc_id=OWN_VPC, tags=None):
    return inventory.Resource("ec2", "vpc", vpc_id, {**(TAGS if tags is None else tags), "Name": f"{PREFIX}-vpc"},
                              "available", attrs={"is_default": vpc_id == DEFAULT})


# Each case: what is wrong, the resource, and the inventory's VPCs (the watchdog lists only resources
# tagged for the deployment, so a VPC of another deployment is absent from its list).
NEGATIVE = {
    "project tag missing": lambda f: f(tags={k: v for k, v in TAGS.items() if k != "pdr:project"}),
    "project tag wrong": lambda f: f(tags={**TAGS, "pdr:project": "other-project"}),
    "deployment tag missing": lambda f: f(tags={k: v for k, v in TAGS.items() if k != "pdr:deployment-id"}),
    "deployment tag wrong (another deployment)": lambda f: f(tags={**TAGS, "pdr:deployment-id": "smoke-12121100-ff00"}),
    "both tags missing": lambda f: f(tags={"pdr:expires-at": STAMP}),
    "permanent": lambda f: f(tags={**TAGS, "pdr:lifecycle": "permanent"}),
    "in the default VPC": lambda f: f(vpc=DEFAULT),
    "in a VPC of another deployment": lambda f: f(vpc=OTHER_VPC),
    "VPC unknown": lambda f: f(vpc=None),
    "Name missing": lambda f: f(name=None),
    "Name of another deployment": lambda f: f(name="pdr-smoke-12121100-ff00-nat"),
}


class WatchdogTest(unittest.TestCase):
    """watchdog.select after the inventory's tag filter (inventory.belongs)."""

    def chosen(self, r, default_vpcs=frozenset({DEFAULT}), name_prefix=PREFIX, vpcs=None):
        resources = [r, *(own_vpc(v) for v in (vpcs if vpcs is not None else [OWN_VPC]))]
        listed = [x for x in resources if belongs(x.tags, DEP)]  # what inventory.collect keeps
        plan = watchdog.Plan("act", NOW.isoformat())
        out = watchdog.select(listed, NOW, plan, DEP, BUCKET, None if default_vpcs is None else set(default_vpcs),
                              name_prefix)
        return [x.id for x in out], plan

    def test_legitimate_resources_remain_eligible(self):
        for make in (nat, endpoint):
            with self.subTest(make.__name__):
                ids, plan = self.chosen(make())
                self.assertEqual((ids, plan.protected), ([make().id], []))

    def test_every_missing_or_wrong_identification_is_kept(self):
        for case, build in NEGATIVE.items():
            for make in (nat, endpoint):
                with self.subTest(case=case, kind=make.__name__):
                    ids, _ = self.chosen(build(make))
                    self.assertEqual(ids, [], f"{case}: the watchdog would act")

    def test_default_vpcs_unknown_keep_everything_vpc_bound(self):
        for make in (nat, endpoint):
            with self.subTest(make.__name__):
                ids, plan = self.chosen(make(), default_vpcs=None)
                self.assertEqual(ids, [])
                self.assertIn("unknown", plan.protected[0]["reason"])

    def test_name_equal_to_the_prefix_is_accepted_a_longer_prefix_is_not(self):
        ids, _ = self.chosen(nat(name=PREFIX))
        self.assertEqual(ids, ["nat-0001"])
        ids, _ = self.chosen(nat(name=PREFIX + "9-nat"))  # another deployment whose prefix extends ours
        self.assertEqual(ids, [])

    def test_registry_prefix_unknown_keeps_them(self):
        ids, plan = self.chosen(nat(), name_prefix=None)
        self.assertEqual(ids, [])
        self.assertIn("F-12", plan.protected[0]["reason"])

    def test_own_vpc_that_is_the_default_vpc_is_not_a_deployment_vpc(self):
        # a default VPC carrying the deployment's tags by mistake still protects what is inside it
        ids, _ = self.chosen(nat(vpc=DEFAULT), vpcs=[DEFAULT])
        self.assertEqual(ids, [])

    def test_a_protected_vpc_is_never_a_deployment_vpc(self):
        # only the VPC's own protection can keep these: the NAT's vpc_id is not in default_vpcs
        odd = inventory.Resource("ec2", "vpc", OWN_VPC, {**TAGS, "Name": f"{PREFIX}-vpc"}, "available",
                                 attrs={"is_default": True})  # the two reads disagree: fail closed
        permanent = own_vpc(tags={**TAGS, "pdr:lifecycle": "permanent"})
        for case, v in (("is_default but not listed as default", odd), ("permanent VPC", permanent)):
            with self.subTest(case):
                listed = [nat(), v]
                plan = watchdog.Plan("act", NOW.isoformat())
                self.assertEqual(watchdog.select(listed, NOW, plan, DEP, BUCKET, {DEFAULT}, PREFIX), [])
                self.assertIn("not inside a VPC of the deployment", plan.protected[0]["reason"])

    def test_no_deployment_vpc_listed_keeps_them(self):
        ids, plan = self.chosen(nat(), vpcs=[])
        self.assertEqual(ids, [])
        self.assertIn("not inside a VPC of the deployment", plan.protected[0]["reason"])

    def test_a_listing_error_blocks_the_deployment(self):
        # the tags could not be read: nothing is provably the deployment's
        class Session:
            pass

        dep = type("Dep", (), {"deployment_id": DEP, "region": "us-east-1", "name_prefix": PREFIX})()
        orig_vpcs, orig_collect = watchdog.default_vpcs, inventory.collect
        try:
            watchdog.default_vpcs = lambda *a: {DEFAULT}
            inventory.collect = lambda *a, **k: inventory.Inventory([nat(), own_vpc()], {"ec2": "AccessDenied"})
            a = watchdog.assess(Session(), dep, NOW, "act", state_bucket=BUCKET, window_s=900)
            self.assertEqual((a.chosen, a.blocked.startswith("read-failed")), ([], True))
            # the default VPCs could not be read
            watchdog.default_vpcs = lambda *a: (_ for _ in ()).throw(RuntimeError("throttled"))
            inventory.collect = lambda *a, **k: inventory.Inventory([nat(), own_vpc()], {})
            a = watchdog.assess(Session(), dep, NOW, "act", state_bucket=BUCKET, window_s=900)
            self.assertEqual((a.chosen, a.blocked.startswith("read-failed")), ([], True))
        finally:
            watchdog.default_vpcs, inventory.collect = orig_vpcs, orig_collect


POLICY = ROOT / "infra/terraform/modules/iam-guardrails/nat-endpoint-protection.json"


def _like(pattern: str, value: str) -> bool:
    # IAM's StringLike wildcards: * any run of characters, ? exactly one (no character classes)
    return re.fullmatch("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pattern),
                        value) is not None


def _matches(cond: dict, ctx: dict) -> bool:
    """IAM's documented semantics for the operators used (reference_policies_elements_condition_
    operators): a negated operator is true when the key is absent; Null tests presence."""
    for op, keys in cond.items():
        for key, want in keys.items():
            want = want if isinstance(want, list) else [want]
            have = ctx.get(key)
            if op == "Null":
                ok = (have is None) == (want == ["true"])
            elif op == "StringNotEquals":
                ok = have is None or have not in want
            elif op == "StringNotLike":
                ok = have is None or not any(_like(w, have) for w in want)
            else:
                raise AssertionError(f"operator {op} not modelled")
            if not ok:
                return False
    return True


def denies(tags: dict, action: str = "ec2:DeleteNatGateway") -> list[str]:
    ctx = {f"aws:ResourceTag/{k}": v for k, v in tags.items()}
    return [s["Sid"] for s in json.loads(POLICY.read_text())
            if s["Effect"] == "Deny" and action in s["Action"] and _matches(s["Condition"], ctx)]


class PolicyTest(unittest.TestCase):
    """The six statements Terraform deploys (the same file), evaluated per scenario. The policy
    text only: what AWS decides is shown by the M-pre simulation and, later, a real request."""

    LEGIT: typing.ClassVar[dict] = {"pdr:project": PROJECT, "pdr:deployment-id": DEP, "Name": f"{PREFIX}-nat"}

    def test_the_operator_semantics(self):
        self.assertTrue(_like("smoke-????????-*", "smoke-12121100-ab12"))
        self.assertFalse(_like("smoke-????????-*", "smoke-1212110-ab12"))
        self.assertTrue(_matches({"StringNotEquals": {"k": "v"}}, {}))  # absent key: negated is true
        self.assertTrue(_matches({"StringNotLike": {"k": ["v*"]}}, {}))
        self.assertTrue(_matches({"Null": {"k": "true"}}, {}))
        self.assertFalse(_matches({"Null": {"k": "true"}}, {"k": "x"}))

    def test_legitimate_resources_are_not_denied(self):
        for action in ("ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"):
            for profile in ("smoke", "standard", "benchmark", "ha", "local"):
                tags = {"pdr:project": PROJECT, "pdr:deployment-id": f"{profile}-12121100-ab12",
                        "Name": f"pdr-{profile}-12121100-ab12-s3"}
                with self.subTest(action=action, profile=profile):
                    self.assertEqual(denies(tags, action), [])

    def test_each_missing_or_wrong_identification_is_denied(self):
        L = self.LEGIT
        without = lambda *ks: {k: v for k, v in L.items() if k not in ks}
        cases = {
            "project tag missing": (without("pdr:project"), {"DenyNatEndpointWithoutProjectTag", "DenyNatEndpointOtherProject"}),
            "project tag wrong": ({**L, "pdr:project": "other-project"}, {"DenyNatEndpointOtherProject"}),
            "project tag differs only in case": ({**L, "pdr:project": PROJECT.upper()}, {"DenyNatEndpointOtherProject"}),
            "deployment tag missing": (without("pdr:deployment-id"),
                                       {"DenyNatEndpointWithoutDeploymentTag", "DenyNatEndpointMalformedDeployment"}),
            "deployment tag malformed": ({**L, "pdr:deployment-id": "c1-smoke-1211"}, {"DenyNatEndpointMalformedDeployment"}),
            "deployment tag of an unknown profile": ({**L, "pdr:deployment-id": "prod-12121100-ab12"},
                                                     {"DenyNatEndpointMalformedDeployment"}),
            "deployment tag empty": ({**L, "pdr:deployment-id": ""}, {"DenyNatEndpointMalformedDeployment"}),
            "both tags missing": (without("pdr:project", "pdr:deployment-id"),
                                  {"DenyNatEndpointWithoutProjectTag", "DenyNatEndpointOtherProject",
                                   "DenyNatEndpointWithoutDeploymentTag", "DenyNatEndpointMalformedDeployment"}),
            "Name missing": (without("Name"), {"DenyNatEndpointWithoutName", "DenyNatEndpointForeignName"}),
            "Name foreign": ({**L, "Name": "nat-gateway-1"}, {"DenyNatEndpointForeignName"}),
            "Name of a guardrail resource": ({**L, "Name": "pdr-guardrails-nat"}, {"DenyNatEndpointForeignName"}),
            "no tags at all": ({}, {"DenyNatEndpointWithoutProjectTag", "DenyNatEndpointOtherProject",
                                    "DenyNatEndpointWithoutDeploymentTag", "DenyNatEndpointMalformedDeployment",
                                    "DenyNatEndpointWithoutName", "DenyNatEndpointForeignName"}),
        }
        for action in ("ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"):
            for case, (tags, expected) in cases.items():
                with self.subTest(action=action, case=case):
                    self.assertEqual(set(denies(tags, action)), expected)

    def test_what_iam_cannot_tell_is_left_to_the_code(self):
        # a well-formed ID of another deployment and the default VPC are invisible to these
        # statements: WatchdogTest and CleanupTest show the code keeps those
        other = {**self.LEGIT, "pdr:deployment-id": "smoke-12121100-ff00", "Name": "pdr-smoke-12121100-ff00-nat"}
        self.assertEqual(denies(other), [])

    def test_only_the_two_actions(self):
        for s in json.loads(POLICY.read_text()):
            self.assertEqual((s["Action"], s["Resource"], len(s["Condition"])),
                             (["ec2:DeleteNatGateway", "ec2:DeleteVpcEndpoints"], "*", 1))
        self.assertEqual(denies({}, "ec2:DeleteSubnet"), [])


class ProtectedReasonTest(unittest.TestCase):
    def test_vpc_bound_kinds_need_a_known_vpc(self):
        for kind in sorted(C.VPC_BOUND):
            with self.subTest(kind):
                r = nat(kind=kind, vpc=None)
                self.assertIn("F-12", C.protected_reason(r, BUCKET, {DEFAULT}))
                self.assertIn("unknown", C.protected_reason(nat(kind=kind), BUCKET, None))
                self.assertIn("default VPC", C.protected_reason(nat(kind=kind, vpc=DEFAULT), BUCKET, {DEFAULT}))
                self.assertIsNone(C.protected_reason(nat(kind=kind), BUCKET, {DEFAULT}))

    def test_resources_without_a_vpc_are_unaffected_when_the_default_vpcs_are_known(self):
        eip = inventory.Resource("ec2", "elastic-ip", "eipalloc-1", dict(TAGS), "allocated")
        self.assertIsNone(C.protected_reason(eip, BUCKET, set()))


class CleanupTest(unittest.TestCase):
    """cleanup.assess: tags, registry, state, VPC and name together (section 5.3)."""

    def entry(self):
        return C.Entry(DEP, "us-east-1", PREFIX, EXPIRES, "destroyed")

    def assess(self, r, state="default", default_vpcs=frozenset({DEFAULT}), errors=None, vpcs=None):
        resources = [r, *(own_vpc(v) for v in (vpcs if vpcs is not None else [OWN_VPC]))]
        if state == "default":
            state = [C.StateItem("vpc", OWN_VPC, "aws_vpc.this"), C.StateItem(r.kind, r.id, f"aws_x.{r.kind}")]
        inv = inventory.Inventory(resources, dict(errors or {}))
        return C.assess(self.entry(), inv, state, ACCOUNT, set(default_vpcs), BUCKET, lambda item: False,
                        lambda arn: None)

    def eligible(self, a):
        return [r.id for r in a.eligible if r.kind in C.VPC_BOUND]

    def test_legitimate_resources_remain_eligible(self):
        for make in (nat, endpoint):
            with self.subTest(make.__name__):
                a = self.assess(make())
                self.assertEqual((self.eligible(a), a.inconsistencies), ([make().id], []))

    def test_every_missing_or_wrong_identification_is_kept(self):
        for case, build in NEGATIVE.items():
            for make in (nat, endpoint):
                with self.subTest(case=case, kind=make.__name__):
                    a = self.assess(build(make))
                    self.assertEqual(self.eligible(a), [], f"{case}: the cleanup would delete")
                    self.assertTrue(a.inconsistencies or a.retained, f"{case}: kept without a reason")

    def test_registry_and_state_diverge(self):
        # tagged for the deployment but absent from its state: not proof of ownership
        a = self.assess(nat(), state=[C.StateItem("vpc", OWN_VPC, "aws_vpc.this")])
        self.assertEqual(self.eligible(a), [])
        self.assertTrue(any("absent from the state" in i for i in a.inconsistencies))
        # in the state but tagged for another deployment: an inconsistency, never a deletion
        other = nat(tags={**TAGS, "pdr:deployment-id": "smoke-12121100-ff00"})
        a = self.assess(other)
        self.assertEqual(self.eligible(a), [])
        self.assertTrue(a.inconsistencies)

    def test_a_listing_error_is_an_inconsistency(self):
        a = self.assess(nat(), errors={"ec2": "AccessDenied"})
        self.assertTrue(any("listing error" in i for i in a.inconsistencies))


if __name__ == "__main__":
    unittest.main()
