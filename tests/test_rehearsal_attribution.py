"""Regression (D-85): the A1a and A1b rehearsals inject S3 errors as XML bodies. A message with an
angle bracket made the XML invalid, botocore lost the error code and message, and the A1a rerun
counted a step 7 "403 W4" as passing with its attribution lost. This test parses every injected
message through a real botocore client (no network: the response is returned before sending) and
requires the code and the attribution to survive; the mutation shows the test would catch the defect.
Needs boto3 (the `adapters` CI job)."""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
try:
    import botocore.session
    from botocore.awsrequest import AWSResponse
    from botocore.exceptions import ClientError
except ImportError:  # pragma: no cover
    botocore = None


def constants(path: Path, names: tuple[str, ...]) -> dict[str, str]:
    out = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], "id", None) in names:
            out[node.targets[0].id] = ast.literal_eval(node.value)
    return out


class Raw:
    def __init__(self, data: bytes):
        self.data = data

    def stream(self, **_):
        yield self.data


@unittest.skipIf(botocore is None, "boto3 not installed")
class InjectedErrorsKeepTheirAttribution(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "tools/validation"))
        import a1a_lease
        self.A = a1a_lease

    def through_botocore(self, message: str) -> tuple[str, str]:
        s3 = botocore.session.get_session().create_client(
            "s3", region_name="us-east-1", **{f"aws_{k}": "testing" for k in ("access_key_id", "secret_access_key")})
        body = (f'<?xml version="1.0" encoding="UTF-8"?><Error><Code>AccessDenied</Code><Message>{message}</Message>'
                "</Error>").encode()
        s3.meta.events.register_first("before-send.s3", lambda **_: AWSResponse("https://x", 403, {}, Raw(body)))
        try:
            s3.put_object(Bucket="rehearsal", Key="leases/x.json", Body=b"{}")
        except ClientError as exc:
            _, code, _cls, attr = self.A.classify(exc)
            return code, attr
        self.fail("no error")

    def test_every_injected_message_keeps_code_and_attribution(self):
        a1a = constants(ROOT / "tools/validation/a1a_rehearsal.py", ("DENY",))
        a1b = constants(ROOT / "tools/validation/a1b_rehearsal.py", ("NO_ALLOW", "DENY_RES"))
        cases = [(a1a["DENY"], self.A.W4_SHOWN), (a1b["DENY_RES"], self.A.W4_SHOWN),
                 (a1b["NO_ALLOW"], "no identity-based policy allows")]
        for message, want in cases:
            with self.subTest(message[:40]):
                self.assertEqual(self.through_botocore(message), ("AccessDenied", want))

    def test_mutation_angle_brackets_lose_the_attribution(self):
        """The defect itself: with placeholders in angle brackets the attribution is lost."""
        code, attr = self.through_botocore("User: <principal> is not authorized to perform: <action> "
                                           "with an explicit deny in a resource-based policy")
        self.assertNotEqual((code, attr), ("AccessDenied", self.A.W4_SHOWN))

    def test_the_a1a_rehearsal_checks_the_attribution(self):
        text = (ROOT / "tools/validation/a1a_rehearsal.py").read_text()
        self.assertIn('want7 in s7["shows"]', text)
        self.assertIn('"W4 shown" in s.get("shows", "")', text)


if __name__ == "__main__":
    unittest.main()
