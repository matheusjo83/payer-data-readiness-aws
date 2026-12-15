"""ADR 0014 D2: every AWS call of the lifecycle code and every campaign resource type against the
rendered IAM policies, offline (tools/checks/iam_matrix.py, tools/checks/iam_eval.py).

The C1 attempt of 2026-12-13 failed on calls the roles did not allow; moto accepts any IAM, so no
test related the code to the policies. These tests do, on the policies Terraform renders
(rendered-policies.json, kept in step with the module by `iam_render.py --check` in
tools/terraform/check.sh). They cannot prove IAM's own decision (iam_eval.py docstring): the
authenticated read-only validation after the guardrails apply covers that.
"""

from __future__ import annotations

import copy
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import inventory

from tools.checks import iam_eval as E
from tools.checks import iam_matrix as M

RENDERED = json.loads(M.RENDERED.read_text())
ROLES = ("deploy", "cleanup", "run", "audit", "publish")


def ctx_for(role: str, **extra) -> dict:
    return {"aws:PrincipalArn": M.ROLE_ARN.format(role=role), "aws:RequestedRegion": M.R, **extra}


def decide(role: str, action: str, arn: str, rendered: dict = RENDERED, **ctx) -> str:
    return E.evaluate(E.role_policies(rendered, role), action, arn, ctx_for(role, **ctx)).result


class Snapshot(unittest.TestCase):
    def test_placeholder_account_and_roles(self):
        self.assertEqual(RENDERED["account"], "111111111111")
        self.assertEqual(set(RENDERED["roles"]), set(ROLES))
        self.assertEqual(RENDERED["roles_with_boundary"], [], "GitHub roles carry no boundary: their own policy is the limit")

    def test_permanent_bucket_prefixes_are_the_guardrails_ones(self):
        self.assertEqual(inventory.PERMANENT_BUCKET_PREFIXES, ("pdr-tfstate-", "pdr-guardrails-"))


class Matrix(unittest.TestCase):
    rows = M.all_rows(RENDERED)

    def test_every_row_meets_its_expectation(self):
        bad = [f"{r.path}: {r.action} as {r.role} on {r.resource}: expected {r.expected}, got {r.decision}"
               for r in self.rows if not r.ok]
        self.assertEqual(bad, [])

    def test_every_call_in_the_code_has_a_row(self):
        # code_rows raises KeyError for a call without a mapping; here, no mapping is stale either.
        calls = M.code_calls()
        used_ops = calls["inventory"] | calls["probe"] | {c for c in calls["sweep"] if c in M.OPS}
        self.assertEqual(sorted(set(M.OPS) - used_ops), [], "OPS entries no code calls")
        self.assertEqual(sorted(set(M.DELETES) - calls["sweep"]), [], "DELETES entries no code calls")
        self.assertEqual(sorted(set(M.RUN_OPS) - (calls["run"] | calls["collector"])), [], "RUN_OPS entries no code calls")
        self.assertGreaterEqual(len(calls["inventory"]), 45, "the extraction found the inventory's calls")

    def test_inventory_lists_all_thirteen_services(self):
        self.assertEqual(len(inventory.Lister.SERVICES), 13)
        listed = {s for s, _ in M.code_calls()["inventory"]}
        self.assertEqual(listed, {"ec2", "elbv2", "rds", "ecs", "ecr", "lambda", "s3", "logs", "secretsmanager",
                                  "stepfunctions", "scheduler", "sqs", "sns", "kms"})

    def test_terraform_rows_cover_every_resource_type_of_the_campaign_root(self):
        tf = ROOT / "infra/terraform"
        root = (tf / "roots/campaign/main.tf").read_text()
        modules = set(re.findall(r'source\s*=\s*"\.\./\.\./modules/([a-z0-9-]+)"', root))
        files = [*(tf / "roots/campaign").glob("*.tf"), *[f for m in modules for f in (tf / "modules" / m).glob("*.tf")]]
        types = {t for f in files for t in re.findall(r'^resource "([a-z0-9_]+)"', f.read_text(), re.MULTILINE)}
        self.assertEqual(types, {t for t, *_ in M.TERRAFORM})
        self.assertGreaterEqual(len(types), 37)

    def test_c1_types_are_all_required(self):
        c1 = [r for r in self.rows if r.path.startswith("terraform") and r.c1]
        self.assertTrue(all(r.expected == "allow" for r in c1))
        self.assertGreater(len(c1), 150)

    def test_main_policies_fail_the_matrix(self):
        # Negative control: removing one of the ADR 0014 statements makes the matrix fail where expected.
        for role, sid, path in (("cleanup", "InventoryListings", "inventory kms.list_keys"),
                                ("audit", "CampaignBucketReads", "inventory s3.get_bucket_tagging"),
                                ("deploy", "AlertTopicCreate", "terraform create aws_sns_topic"),
                                ("deploy", "AlertTopicChange", "terraform update aws_sns_topic"),
                                ("deploy", "DatabaseSecretKey", "terraform create aws_db_instance"),
                                ("cleanup", "BucketConfigurationRemoval", "terraform delete aws_s3_bucket_versioning")):
            with self.subTest(sid=sid):
                weak = copy.deepcopy(RENDERED)
                weak["roles"][role]["Statement"] = [s for s in weak["roles"][role]["Statement"] if s.get("Sid") != sid]
                bad = [r for r in M.all_rows(weak) if not r.ok and r.role == role]
                self.assertTrue(any(r.path == path for r in bad), f"{sid} removed but {path} still passes")


class WhyTheCodeSkips(unittest.TestCase):
    """The inventory does not read two kinds (ADR 0014 D2): the policies show why that is safe."""

    def test_no_github_role_may_create_a_bucket_outside_the_campaign_space(self):
        for role in ROLES:
            for name in ("other-bucket", "pdr-tfstate-111111111111", "pdr-guardrails-x", "pdrsmoke-x"):
                self.assertNotEqual(decide(role, "s3:CreateBucket", f"arn:aws:s3:::{name}"), E.ALLOW, (role, name))
        self.assertEqual(decide("deploy", "s3:CreateBucket", M.ARN["bucket"]), E.ALLOW)
        # nor may a campaign's workload role (the permissions boundary is their ceiling)
        for name in ("other-bucket", "pdr-tfstate-111111111111", M.ARN["bucket"].split(":::")[1]):
            self.assertNotEqual(E.evaluate([RENDERED["boundary"]], "s3:CreateBucket", f"arn:aws:s3:::{name}",
                                           {"aws:RequestedRegion": M.R}).result, E.ALLOW, name)

    def test_no_github_role_may_touch_the_watchdog_name_space(self):
        for role in ROLES:
            for action in ("lambda:CreateFunction", "lambda:ListTags", "lambda:UpdateFunctionCode", "lambda:TagResource"):
                for name in ("pdr-watchdog", "pdr-watchdog-copy"):
                    self.assertEqual(decide(role, action, f"arn:aws:lambda:{M.R}:{M.A}:function:{name}"), E.EXPLICIT_DENY,
                                     (role, action, name))
            self.assertNotEqual(decide(role, "iam:PassRole", "arn:aws:iam::111111111111:role/pdr/pdr-watchdog",
                                       **{"iam:PassedToService": "lambda.amazonaws.com"}), E.ALLOW, role)

    def test_deprecated_logs_tag_api_is_not_granted(self):
        for role in ("cleanup", "audit"):
            self.assertNotEqual(decide(role, "logs:ListTagsLogGroup", M.ARN["loggroup"]), E.ALLOW)
            self.assertEqual(decide(role, "logs:ListTagsForResource", M.ARN["loggroup"]), E.ALLOW)

    def test_new_permissions_keep_the_existing_denies(self):
        # The guardrails topic, the state bucket and permanent resources stay protected.
        self.assertEqual(decide("deploy", "sns:CreateTopic", M.ARN["guard_topic"]), E.EXPLICIT_DENY)
        self.assertEqual(decide("cleanup", "sns:DeleteTopic", M.ARN["topic"],
                                **{"aws:ResourceTag/pdr:project": M.PROJECT, "aws:ResourceTag/pdr:deployment-id": M.DEP,
                                   "aws:ResourceTag/pdr:lifecycle": "permanent"}), E.EXPLICIT_DENY)
        self.assertEqual(decide("cleanup", "ecs:PutClusterCapacityProviders", M.ARN["cluster"],
                                **{"aws:ResourceTag/pdr:project": M.PROJECT, "aws:ResourceTag/pdr:deployment-id": M.DEP,
                                   "aws:ResourceTag/pdr:lifecycle": "permanent"}), E.EXPLICIT_DENY)
        for action in ("s3:PutBucketVersioning", "s3:PutBucketPublicAccessBlock", "s3:PutLifecycleConfiguration"):
            self.assertNotEqual(decide("cleanup", action, f"arn:aws:s3:::pdr-tfstate-{M.A}"), E.ALLOW, action)
        self.assertNotEqual(decide("cleanup", "ecs:PutClusterCapacityProviders", M.ARN["cluster"]), E.ALLOW,
                            "untagged cluster: no change (G1)")
        self.assertNotEqual(decide("cleanup", "s3:PutBucketPolicy", M.ARN["bucket"]), E.ALLOW)
        self.assertNotEqual(decide("audit", "s3:GetBucketTagging", f"arn:aws:s3:::pdr-tfstate-{M.A}"), E.ALLOW)
        self.assertNotEqual(decide("audit", "s3:GetObject", M.ARN["objects"]), E.ALLOW, "tags and versions, not data")
        self.assertNotEqual(decide("deploy", "kms:DescribeKey", "arn:aws:kms:eu-west-1:111111111111:key/x"), E.ALLOW, "region-scoped")


class Evaluator(unittest.TestCase):
    def test_semantics(self):
        pol = {"Statement": [
            {"Sid": "A", "Effect": "Allow", "Action": ["s3:Get*"], "Resource": "arn:aws:s3:::b/*"},
            {"Sid": "D", "Effect": "Deny", "Action": "s3:GetObject", "Resource": "arn:aws:s3:::b/secret*"},
            {"Sid": "N", "Effect": "Deny", "Action": "s3:*", "NotResource": ["arn:aws:s3:::b", "arn:aws:s3:::b/*"]},
            {"Sid": "C", "Effect": "Allow", "Action": "ec2:DeleteVpc", "Resource": "*",
             "Condition": {"StringEquals": {"aws:ResourceTag/p": "x"}, "Null": {"aws:ResourceTag/d": "false"}}},
            {"Sid": "X", "Effect": "Deny", "Action": "ec2:DeleteVpc", "Resource": "*",
             "Condition": {"StringNotLike": {"aws:ResourceTag/d": ["ok-*"]}}},
        ]}
        ev = lambda a, r, c=None: E.evaluate([pol], a, r, c).result
        self.assertEqual(ev("s3:GetObject", "arn:aws:s3:::b/k"), E.ALLOW)
        self.assertEqual(ev("S3:getobject", "arn:aws:s3:::b/k"), E.ALLOW, "actions are case-insensitive")
        self.assertEqual(ev("s3:GetObject", "arn:aws:s3:::b/secret1"), E.EXPLICIT_DENY)
        self.assertEqual(ev("s3:GetObject", "arn:aws:s3:::other/k"), E.EXPLICIT_DENY)
        self.assertEqual(ev("s3:PutObject", "arn:aws:s3:::b/k"), E.IMPLICIT_DENY)
        self.assertEqual(ev("ec2:DeleteVpc", "*", {"aws:ResourceTag/p": "x", "aws:ResourceTag/d": "ok-1"}), E.ALLOW)
        self.assertEqual(ev("ec2:DeleteVpc", "*", {"aws:ResourceTag/p": "x", "aws:ResourceTag/d": "bad"}), E.EXPLICIT_DENY)
        # a negated operator holds when the key is absent: the deny applies
        self.assertEqual(ev("ec2:DeleteVpc", "*", {"aws:ResourceTag/p": "x"}), E.EXPLICIT_DENY)
        self.assertEqual(ev("ec2:DeleteVpc", "*", {}), E.EXPLICIT_DENY)

    def test_qualifiers_and_ifexists(self):
        st = lambda cond: {"Statement": [{"Effect": "Allow", "Action": "x:Y", "Resource": "*", "Condition": cond}]}
        self.assertTrue(E.evaluate([st({"StringEqualsIfExists": {"k": "v"}})], "x:Y", "*", {}).allowed)
        self.assertFalse(E.evaluate([st({"StringEquals": {"k": "v"}})], "x:Y", "*", {}).allowed)
        self.assertTrue(E.evaluate([st({"ForAnyValue:StringEquals": {"k": ["a", "b"]}})], "x:Y", "*", {"k": ["b", "c"]}).allowed)
        self.assertFalse(E.evaluate([st({"ForAllValues:StringEquals": {"k": ["a"]}})], "x:Y", "*", {"k": ["a", "c"]}).allowed)
        self.assertTrue(E.evaluate([st({"ForAllValues:StringEquals": {"k": ["a"]}})], "x:Y", "*", {}).allowed)
        self.assertTrue(E.evaluate([st({"ArnLike": {"k": "arn:aws:ecs:*:111111111111:cluster/pdr-*"}})], "x:Y", "*",
                                   {"k": "arn:aws:ecs:us-east-1:111111111111:cluster/pdr-a"}).allowed)

    def test_policy_variables(self):
        # ADR 0015: ${key} and ${key, 'default'} in condition values (the simulator agrees, 7c).
        st = {"Effect": "Deny", "Action": "x:Tag", "Resource": "*",
              "Condition": {"Null": {"aws:ResourceTag/k": "false"},
                            "StringNotEquals": {"aws:ResourceTag/k": "${aws:RequestTag/k, 'absent'}"}}}
        allow = {"Effect": "Allow", "Action": "x:Tag", "Resource": "*"}
        doc = [{"Statement": [st, allow]}]
        self.assertEqual(E.evaluate(doc, "x:Tag", "*", {"aws:ResourceTag/k": "a", "aws:RequestTag/k": "a"}).result, E.ALLOW)
        self.assertEqual(E.evaluate(doc, "x:Tag", "*", {"aws:ResourceTag/k": "a", "aws:RequestTag/k": "b"}).result, E.EXPLICIT_DENY)
        self.assertEqual(E.evaluate(doc, "x:Tag", "*", {"aws:ResourceTag/k": "a"}).result, E.EXPLICIT_DENY)
        self.assertEqual(E.evaluate(doc, "x:Tag", "*", {"aws:ResourceTag/k": "absent"}).result, E.ALLOW)
        self.assertEqual(E.evaluate(doc, "x:Tag", "*", {"aws:RequestTag/k": "b"}).result, E.ALLOW)  # untagged
        self.assertEqual(E.resolve("${aws:RequestTag/k}", {}), None)
        self.assertEqual(E.resolve("p-${aws:RequestTag/k}", {"aws:RequestTag/k": "v"}), "p-v")
        with self.assertRaises(ValueError):
            E.resolve("${aws:TagKeys}", {"aws:TagKeys": ["a", "b"]})

    def test_old_control_tag_deny_fails_tagging_at_creation(self):
        # Negative control (ADR 0015): the pre-D-97 shared statement makes every tag-on-create row fail.
        weak = copy.deepcopy(RENDERED)
        weak["shared"]["guardrails"]["Statement"].append({
            "Sid": "DenyControlTagRewrite", "Effect": "Deny", "Action": RENDERED["deploy_only"]["tag_control"]["Statement"][0]["Action"], "Resource": "*",
            "Condition": {"ForAnyValue:StringEquals": {"aws:TagKeys": ["pdr:project", "pdr:deployment-id", "pdr:expires-at", "pdr:lifecycle"]},
                          "Null": {"aws:ResourceTag/pdr:deployment-id": "false"}}})
        bad = {r.path for r in M.all_rows(weak) if not r.ok and r.role == "deploy"}
        for svc in M.TAG_ON_CREATE_MEASURED:
            with self.subTest(svc=svc):
                self.assertIn(f"ADR 0015: {svc} tag at creation allowed", bad)
        self.assertIn("terraform create aws_iam_role", bad)

    def test_rc3_policies_fail_state_machine_validation(self):
        # Negative control (0.8-66): without ValidateStateMachines the matrix reproduces what CloudTrail
        # recorded: the deploy role's plan in C1 rc.3 cycle 1 (run 49437070391) and the cleanup role's
        # destroy plan in cleanup execute 49459007598 were both refused (implicit deny).
        weak = copy.deepcopy(RENDERED)
        for role in ("deploy", "cleanup"):
            statements = weak["roles"][role]["Statement"]
            weak["roles"][role]["Statement"] = [s for s in statements if s.get("Sid") != "ValidateStateMachines"]
            self.assertEqual(len(statements) - 1, len(weak["roles"][role]["Statement"]))
        bad = sorted((r.path, r.action, r.role, r.decision) for r in M.all_rows(weak) if not r.ok)
        self.assertEqual(bad, [("terraform plan aws_sfn_state_machine", "states:ValidateStateMachineDefinition", role, "implicit-deny")
                               for role in ("cleanup", "deploy")])

    def test_unknown_constructs_raise(self):
        for cond in ({"NumericLessThan": {"k": "1"}}, {"Foo:StringEquals": {"k": "v"}}):
            with self.assertRaises(ValueError):
                E.evaluate([{"Statement": [{"Effect": "Allow", "Action": "x:Y", "Resource": "*", "Condition": cond}]}],
                           "x:Y", "*", {"k": "1"})
        with self.assertRaises(ValueError):
            E.evaluate([{"Statement": [{"Effect": "Allow", "Action": "x:Y", "Resource": "*", "Principal": "*"}]}], "x:Y", "*")


if __name__ == "__main__":
    unittest.main()
