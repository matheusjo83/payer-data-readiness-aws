"""ADR 0014 D2: the inventory's reads, fail closed, with stub clients (standard library only).

- the guardrails watchdog is recognised by its exact name and execution role and its tags are
  not read (the guardrail Deny refuses them); anything else in its name space is an error;
- a refused bucket tag read is an error, never "not ours" (D2b);
- buckets outside the campaign name space are counted, not read;
- an untagged bucket of the deployment's name prefix (partial apply) is a resource;
- log group tags come from ListTagsForResource with the ARN without ":*" (D2a).
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import inventory as I
from pdr_lifecycle import teardown

DEP, PFX, ACCT = "smoke-12131709-1158", "pdr-smoke-12131709-1158", "111111111111"
TAGS = {"pdr:project": "payer-data-readiness", "pdr:deployment-id": DEP}


class ClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class Stub:
    """A client: `can_paginate` is False, so the inventory calls each operation once."""

    def __init__(self, **ops):
        self.ops, self.calls = ops, []
        self.exceptions = types.SimpleNamespace(ClientError=ClientError)

    def can_paginate(self, op):
        return False

    def __getattr__(self, op):
        if op not in self.ops:
            raise AttributeError(op)

        def call(**kw):
            self.calls.append((op, kw))
            r = self.ops[op]
            return r(**kw) if callable(r) else r
        return call


class Session:
    def __init__(self, **clients):
        self.clients = clients

    def client(self, name, **kw):
        return self.clients[name]


def watchdog(name="pdr-watchdog", role="arn:aws:iam::111111111111:role/pdr/pdr-watchdog"):
    return {"FunctionName": name, "FunctionArn": f"arn:aws:lambda:us-east-1:111111111111:function:{name}", "Role": role}


def denied_tags(**kw):
    raise AssertionError("the watchdog's tags must not be read (the guardrail Deny refuses them)")


class Lambda(unittest.TestCase):
    def collect(self, functions, tags=lambda **kw: {"Tags": dict(TAGS)}):
        lam = Stub(list_functions={"Functions": functions}, list_tags=tags)
        return I.collect(Session(**{"lambda": lam}), "us-east-1", DEP, PFX, services=("awslambda",)), lam

    def test_watchdog_identified_and_not_read(self):
        own = {"FunctionName": f"{PFX}-step", "FunctionArn": f"arn:aws:lambda:us-east-1:111111111111:function:{PFX}-step",
               "Role": f"arn:aws:iam::111111111111:role/pdr/{PFX}-step"}
        inv, lam = self.collect([watchdog(), own], tags=lambda **kw: denied_tags() if "pdr-watchdog" in kw["Resource"]
                                else {"Tags": dict(TAGS)})
        self.assertEqual(inv.errors, {})
        self.assertEqual([r.id for r in inv.resources], [f"{PFX}-step"])
        self.assertEqual(inv.protected[0]["id"], "pdr-watchdog")
        self.assertEqual(inv.protected[0]["identified_by"], "exact name and execution role")
        self.assertNotIn("pdr-watchdog", str([c for c in lam.calls if c[0] == "list_tags"]))

    def test_impostors_in_the_name_space_are_errors(self):
        for f in (watchdog(role=f"arn:aws:iam::111111111111:role/pdr/{PFX}-step"),        # wrong role
                  watchdog(role="arn:aws:iam::222222222222:role/pdr/pdr-watchdog"),  # role of another account
                  watchdog(role="arn:aws:iam::111111111111:role/pdr-watchdog"),           # wrong path
                  watchdog(name="pdr-watchdog-copy",
                           role="arn:aws:iam::111111111111:role/pdr/pdr-watchdog"),       # not the known name
                  {**watchdog(), "Role": ""}):
            with self.subTest(f=f):
                inv, _ = self.collect([f], tags=denied_tags)
                self.assertIn("awslambda", inv.errors)
                self.assertIn("protected name space", inv.errors["awslambda"])
                self.assertFalse(teardown_clean(inv))


def teardown_clean(inv) -> bool:
    return not inv.errors and not inv.resources


class S3(unittest.TestCase):
    def collect(self, buckets, tagging):
        s3 = Stub(list_buckets={"Buckets": [{"Name": b} for b in buckets]}, get_bucket_tagging=tagging,
                  list_object_versions={"Versions": [{"Size": 5}]})
        return I.collect(Session(s3=s3), "us-east-1", DEP, PFX, services=("s3",)), s3

    def test_access_denied_is_an_error_not_absence(self):
        def tagging(Bucket):
            raise ClientError("AccessDenied")
        inv, _ = self.collect([f"{PFX}-in-1"], tagging)
        self.assertIn("s3", inv.errors)
        self.assertIn("AccessDenied", inv.errors["s3"])
        self.assertFalse(teardown_clean(inv))

    def test_other_errors_are_errors_too(self):
        for code in ("AccessDeniedException", "InternalError", "SlowDown", "403"):
            def tagging(Bucket, code=code):
                raise ClientError(code)
            inv, _ = self.collect(["pdr-standard-x-in-1"], tagging)
            self.assertIn("s3", inv.errors, code)

    def test_outside_the_campaign_space_counted_not_read(self):
        inv, s3 = self.collect(["pdr-tfstate-111111111111", "someone-elses", "pdr-guardrails-logs"],
                               lambda Bucket: (_ for _ in ()).throw(AssertionError("must not read " + Bucket)))
        self.assertEqual(inv.errors, {})
        self.assertEqual(inv.outside_campaign_space, {"s3": 3})
        self.assertEqual([c for c in s3.calls if c[0] == "get_bucket_tagging"], [])

    def test_untagged_bucket_of_the_prefix_is_a_resource(self):
        def tagging(Bucket):
            raise ClientError("NoSuchTagSet")
        inv, _ = self.collect([f"{PFX}-in-2026", "pdr-smoke-other-deployment-in-1"], tagging)
        self.assertEqual(inv.errors, {})
        self.assertEqual([r.id for r in inv.resources], [f"{PFX}-in-2026"])
        self.assertIn("partial apply", inv.resources[0].attrs["matched_by"])

    def test_tagged_bucket_of_another_deployment_is_not_ours(self):
        inv, _ = self.collect([f"{PFX}-in-1"], lambda Bucket: {"TagSet": [{"Key": "pdr:project", "Value": "payer-data-readiness"},
                                                                          {"Key": "pdr:deployment-id", "Value": "smoke-other"}]})
        self.assertEqual((inv.errors, inv.resources), ({}, []))

    def test_tagged_bucket_of_this_deployment(self):
        inv, _ = self.collect([f"{PFX}-ev-1"], lambda Bucket: {"TagSet": [{"Key": k, "Value": v} for k, v in TAGS.items()]})
        self.assertEqual([r.id for r in inv.resources], [f"{PFX}-ev-1"])
        self.assertNotIn("matched_by", inv.resources[0].attrs)


class Logs(unittest.TestCase):
    def test_list_tags_for_resource_with_the_bare_arn(self):
        arn = f"arn:aws:logs:us-east-1:111111111111:log-group:/pdr/{PFX}/pipeline"
        logs = Stub(describe_log_groups={"logGroups": [{"logGroupName": f"/pdr/{PFX}/pipeline", "arn": arn + ":*"},
                                                       {"logGroupName": "/aws/x", "arn": "arn:aws:logs:us-east-1:111111111111:log-group:/aws/x:*",
                                                        "logGroupArn": "arn:aws:logs:us-east-1:111111111111:log-group:/aws/x"}]},
                    list_tags_for_resource=lambda resourceArn: {"tags": dict(TAGS) if resourceArn == arn else {}})
        inv = I.collect(Session(logs=logs), "us-east-1", DEP, PFX, services=("logs",))
        self.assertEqual(inv.errors, {})
        self.assertEqual([r.id for r in inv.resources], [f"/pdr/{PFX}/pipeline"])
        self.assertEqual([kw["resourceArn"] for op, kw in logs.calls if op == "list_tags_for_resource"],
                         [arn, "arn:aws:logs:us-east-1:111111111111:log-group:/aws/x"])
        self.assertFalse(any(op == "list_tags_log_group" for op, _ in logs.calls))


class Sns(unittest.TestCase):
    """The authenticated cleanup plan (run 49165544900) failed on "listing error in messaging": the
    guardrails topic is the account's only topic and `DenyAlertTopicChanges` refuses its tag read."""

    GUARD = f"arn:aws:sns:us-east-1:111111111111:pdr-guardrails-alerts"
    OWN = f"arn:aws:sns:us-east-1:111111111111:{PFX}-alerts"

    def collect(self, topics):
        def tags(ResourceArn):
            if ":pdr-guardrails-" in ResourceArn:
                raise ClientError("AuthorizationError")  # what the guardrail Deny returns
            return {"Tags": [{"Key": k, "Value": v} for k, v in TAGS.items()]}
        sqs = Stub(list_queues={})
        sns = Stub(list_topics={"Topics": [{"TopicArn": t} for t in topics]}, list_tags_for_resource=tags)
        return I.collect(Session(sqs=sqs, sns=sns), "us-east-1", DEP, PFX, services=("messaging",)), sns

    def test_guardrails_topic_identified_and_not_read(self):
        inv, sns = self.collect([self.GUARD, self.OWN])
        self.assertEqual(inv.errors, {})
        self.assertEqual([r.id for r in inv.resources], [self.OWN])
        self.assertEqual(inv.protected, [{"service": "sns", "kind": "topic", "id": "pdr-guardrails-alerts",
                                          "class": "protected permanent",
                                          "identified_by": "exact name in the listed account and region",
                                          "tags_read": False}])
        self.assertNotIn("pdr-guardrails-", str([c for c in sns.calls if c[0] == "list_tags_for_resource"]))

    def test_the_run_49165544900_account_is_clean(self):
        inv, _ = self.collect([self.GUARD])
        self.assertEqual((inv.errors, inv.resources), ({}, []))

    def test_impostors_in_the_name_space_are_errors(self):
        for arn in (f"arn:aws:sns:us-east-1:111111111111:pdr-guardrails-alerts-copy",   # not the known name
                    f"arn:aws:sns:us-east-1:111111111111:pdr-guardrails-monthly",       # another name in the space
                    f"arn:aws:sns:us-west-2:111111111111:pdr-guardrails-alerts",        # not the listed region
                    f"arn:aws:sqs:us-east-1:111111111111:pdr-guardrails-alerts",        # not a topic
                    "pdr-guardrails-alerts"):                                      # not an ARN
            with self.subTest(arn=arn):
                inv, _ = self.collect([arn, self.OWN])
                self.assertIn("messaging", inv.errors)
                self.assertIn("protected name space", inv.errors["messaging"])
                self.assertFalse(teardown_clean(inv))

    def test_the_name_and_space_are_the_guardrails_ones(self):
        tf = (ROOT / "infra/terraform/modules/budget-guardrails/main.tf").read_text()
        self.assertIn('name = "pdr-guardrails"', tf)
        self.assertIn('name              = "${local.name}-alerts"', tf)
        self.assertEqual(I.PROTECTED_TOPICS, {"pdr-guardrails-alerts"})
        deny = (ROOT / "infra/terraform/modules/iam-guardrails/main.tf").read_text()
        self.assertIn(f'sns:*:${{local.acct}}:{I.PROTECTED_TOPIC_SPACE}*', deny)
        self.assertIn('Sid      = "DenyAlertTopicChanges"\n      Effect   = "Deny"\n      Action   = ["sns:*"]', deny)


class Audit(unittest.TestCase):
    def test_audit_records_what_was_not_read(self):
        lam = Stub(list_functions={"Functions": [watchdog()]}, list_tags=denied_tags)
        s3 = Stub(list_buckets={"Buckets": [{"Name": "pdr-tfstate-111111111111"}]})
        sess = Session(**{"lambda": lam, "s3": s3})
        orig = I.Lister.SERVICES
        try:
            I.Lister.SERVICES = ("awslambda", "s3")
            collect = I.collect
            I.collect = lambda s, r, d, p=None, services=("awslambda", "s3"): collect(s, r, d, p, services)
            out = teardown.audit(sess, "us-east-1", DEP, PFX)
        finally:
            I.Lister.SERVICES = orig
            I.collect = collect
        self.assertTrue(out["clean"])
        self.assertEqual(out["protected_not_read"][0]["id"], "pdr-watchdog")
        self.assertEqual(out["outside_campaign_space"], {"s3": 1})


if __name__ == "__main__":
    unittest.main()
