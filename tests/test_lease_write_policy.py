"""W4: the state bucket's lease statements, evaluated against S3 requests (negative tests).

The statements are read from the same template Terraform uses
(infra/terraform/modules/budget-guardrails/lease-protection.json.tftpl). A small evaluator applies
IAM's documented semantics for the operators used: Null, StringEquals and StringNotEquals (a
negated operator matches when the key is absent). Condition keys: s3:if-match and
s3:if-none-match, both String, on s3:PutObject (Service Authorization Reference, checked
2026-12-11); CreateMultipartUpload, UploadPart, CompleteMultipartUpload and a CopyObject
destination are all authorized as s3:PutObject.

Two halves:
- the requests the lease protocol actually sends (acquire, renew, intent, release, takeover),
  captured from lifecycle/pdr_lifecycle/lease.py, are never denied;
- every way around the protocol that IAM can see is denied.

This evaluates the policy text, not AWS. The effective behaviour is shown only by A1 (document 25).
"""

from __future__ import annotations

import datetime as dt
import fnmatch
import json
import sys
import typing
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))
from pdr_lifecycle import lease as L

TEMPLATE = ROOT / "infra/terraform/modules/budget-guardrails/lease-protection.json.tftpl"
BUCKET = "pdr-tfstate-test"
LEASES = f"arn:aws:s3:::{BUCKET}/leases/*"
KEY = f"arn:aws:s3:::{BUCKET}/leases/smoke-12111540-ab12.json"


def statements() -> list[dict]:
    return json.loads(TEMPLATE.read_text().replace("${leases}", LEASES))


def _as_list(v):
    return v if isinstance(v, list) else [v]


def condition_matches(cond: dict, ctx: dict) -> bool:
    for op, keys in cond.items():
        for key, want in keys.items():
            want = [str(w) for w in _as_list(want)]
            have = ctx.get(key)
            if op == "Null":
                ok = (have is None) == (want == ["true"])
            elif op == "StringEquals":
                ok = have is not None and have in want
            elif op == "StringNotEquals":
                ok = have is None or have not in want
            else:
                raise AssertionError(f"operator {op} not modelled")
            if not ok:
                return False
    return True


def denied(action: str, resource: str, ctx: dict, stmts=None) -> list[str]:
    """The Sids of the Deny statements that match the request."""
    out = []
    for s in stmts or statements():
        if s["Effect"] != "Deny":
            continue
        if not any(fnmatch.fnmatchcase(action, a) for a in _as_list(s["Action"])):
            continue
        if not any(fnmatch.fnmatchcase(resource, r) for r in _as_list(s["Resource"])):
            continue
        if condition_matches(s.get("Condition", {}), ctx):
            out.append(s["Sid"])
    return out


class RecordingClient:
    """An S3 client stand-in that keeps one object per key with an ETag, honours If-Match and
    If-None-Match like S3, and records the request context IAM would see."""

    def __init__(self):
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.requests: list[dict] = []
        self.n = 0

    def _error(self, code, status):
        exc = Exception(code)
        exc.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}
        return exc

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise self._error("NoSuchKey", 404)
        body, etag = self.objects[Key]

        class B:
            def read(self_inner):
                return body
        return {"Body": B(), "ETag": etag}

    def put_object(self, Bucket, Key, Body, ContentType=None, IfMatch=None, IfNoneMatch=None):
        ctx = {k: v for k, v in (("s3:if-match", IfMatch), ("s3:if-none-match", IfNoneMatch)) if v is not None}
        self.requests.append({"action": "s3:PutObject", "key": Key, "ctx": ctx})
        cur = self.objects.get(Key)
        if IfNoneMatch == "*" and cur is not None:
            raise self._error("PreconditionFailed", 412)
        if IfMatch is not None and (cur is None or cur[1] != IfMatch):
            raise self._error("PreconditionFailed", 412)
        self.n += 1
        etag = f'"etag-{self.n}"'
        self.objects[Key] = (Body, etag)
        return {"ETag": etag}


class EvaluatorTest(unittest.TestCase):
    """The evaluator itself, on IAM's documented semantics."""

    def test_operators(self):
        self.assertTrue(condition_matches({"Null": {"k": "true"}}, {}))
        self.assertFalse(condition_matches({"Null": {"k": "true"}}, {"k": "x"}))
        self.assertTrue(condition_matches({"StringNotEquals": {"k": "*"}}, {}))  # absent key: negated op matches
        self.assertFalse(condition_matches({"StringEquals": {"k": "*"}}, {}))
        self.assertTrue(condition_matches({"Null": {"a": "true", "b": "true"}}, {}))
        self.assertFalse(condition_matches({"Null": {"a": "true", "b": "true"}}, {"b": "*"}))  # AND of keys


class ProtocolRequestsAllowedTest(unittest.TestCase):
    """Every request the lease code sends passes the W4 statements."""

    def test_the_whole_protocol(self):
        client = RecordingClient()
        store = L.S3Store(client, BUCKET)
        t = [dt.datetime(2026, 12, 11, 15, 0, tzinfo=dt.UTC)]
        clock = lambda: t[0]
        a = L.Lease(store, "smoke-12111540-ab12", L.Holder("campaign", "run-1", 600), 300, 60, clock=clock)
        a.acquire()
        a.renew()
        a.intent("terraform apply", 0)
        a.release("clean")
        b = L.Lease(store, "smoke-12111540-ab12", L.Holder("cleanup", "run-2", 600), 300, 60, clock=clock)
        b.acquire()  # over a released lease
        t[0] += dt.timedelta(hours=3)  # expired, and the holder's runtime bound has passed
        c = L.Lease(store, "smoke-12111540-ab12", L.Holder("watchdog", "req-3", 120), 300, 60, clock=clock)
        c.acquire()  # takeover
        self.assertGreaterEqual(len(client.requests), 6)
        for r in client.requests:
            with self.subTest(r=r):
                self.assertEqual(denied(r["action"], KEY, r["ctx"]), [])
        kinds = {next(iter(r["ctx"])) for r in client.requests}
        self.assertEqual(kinds, {"s3:if-none-match", "s3:if-match"})  # create-if-absent, then compare-and-swap

    def test_the_code_refuses_to_send_an_unconditional_write(self):
        store = L.S3Store(RecordingClient(), BUCKET)
        with self.assertRaises(ValueError):
            store.put("leases/x.json", b"{}")


class BypassDeniedTest(unittest.TestCase):
    """Each way around the protocol that IAM can see, denied for every principal."""

    CASES: typing.ClassVar[dict[str, tuple[str, dict, str]]] = {
        "blind overwrite (no header)": ("s3:PutObject", {}, "DenyUnconditionalLeaseWrites"),
        "overwrite whatever is there (If-Match: *)": ("s3:PutObject", {"s3:if-match": "*"}, "DenyWildcardLeaseOverwrite"),
        "If-None-Match with an ETag (write unless that version)": (
            "s3:PutObject", {"s3:if-none-match": '"etag-1"'}, "DenyLeaseCreateExceptIfAbsent"),
        "If-None-Match: * plus If-Match: * (the wildcard still denied)": (
            "s3:PutObject", {"s3:if-none-match": "*", "s3:if-match": "*"}, "DenyWildcardLeaseOverwrite"),
        "multipart upload start or part (no header possible)": ("s3:PutObject", {}, "DenyUnconditionalLeaseWrites"),
        "copy into a lease without a header": ("s3:PutObject", {}, "DenyUnconditionalLeaseWrites"),
        "delete (a delete marker would let If-None-Match: * succeed again)": ("s3:DeleteObject", {}, "DenyLeaseDeletion"),
        "conditional delete (If-Match on DeleteObject)": ("s3:DeleteObject", {"s3:if-match": '"etag-1"'}, "DenyLeaseDeletion"),
        "removing the current version (brings an older lease back)": ("s3:DeleteObjectVersion", {}, "DenyLeaseDeletion"),
    }

    def test_each_bypass_is_denied(self):
        for name, (action, ctx, sid) in self.CASES.items():
            with self.subTest(name):
                self.assertIn(sid, denied(action, KEY, ctx))

    def test_only_leases_are_in_scope(self):
        """The statements do not reach the registry or the Terraform state (their own controls apply)."""
        for key in ("registry/deployments.json", "campaigns/smoke-1.tfstate", "guardrails/terraform.tfstate"):
            self.assertEqual(denied("s3:PutObject", f"arn:aws:s3:::{BUCKET}/{key}", {}), [])

    def test_a_correct_etag_is_not_proof_of_ownership(self):
        """Documented limit: IAM sees that If-Match is present, not whose ETag it is. A principal
        that may read and write leases can overwrite another holder's lease with the current ETag.
        Only the lease code's holder checks prevent that; W4 does not."""
        self.assertEqual(denied("s3:PutObject", KEY, {"s3:if-match": '"etag-of-someone-else"'}), [])

    def test_every_statement_names_every_principal(self):
        for s in statements():
            self.assertEqual(s["Principal"], "*", s["Sid"])
            self.assertEqual(s["Effect"], "Deny", s["Sid"])


if __name__ == "__main__":
    unittest.main()
