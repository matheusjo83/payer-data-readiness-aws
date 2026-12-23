"""Sanitizer (0.4-14, D-44): planted values are removed, counted and replaced stably; what
check_repo.py refuses is what the sanitizer removes."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.security import patterns
from tools.security.sanitize import Sanitizer, main

ACCOUNT = "4" * 4 + "5" * 4 + "6" * 4  # built so this file holds no literal account ID
PLANTED = (
    f"task arn:aws:ecs:us-east-1:{ACCOUNT}:task/pdr-x/0123456789abcdef started\n"
    f"account {ACCOUNT} again {ACCOUNT}\n"
    "db pdr-x-legacy.c1abcdefgh.us-east-1.rds.amazonaws.com:5432\n"
    "key " + "AKIA" + "ABCDEFGHIJKLMNOP" + " used\n"
    "aws_secret_access_key = " + "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY" + "\n"
    "Authorization: Bearer " + "abc.def-ghi_jkl" * 3 + "\n"
    "jwt " + "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJlLXZhbHVl" + "\n"
    "gh " + "ghs_" + "a" * 36 + "\n"
    "session " + "AROA" + "QWERTYUIOPASDFGHJ" + ":pdr-cleanup-1 user " + "AIDA" + "ZXCVBNMQWERTYUIOP" + "\n"
)


BODY = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC" + "A" * 56 + "\n" + "b3BlbnNzaC1rZXktdjEAAAAA" * 2 + "==\n"


def pem(kind: str, body: str = BODY, newline: str = "\n") -> str:
    """A PEM block of the given kind ('' for PKCS#8), built so no file holds a literal key."""
    label = f"{kind}PRIVATE KEY"
    return f"-----BEGIN {label}-----{newline}{body.replace(chr(10), newline)}-----END {label}-----"


# The formats the project's code writes (A-60, D-68): PKCS#8 from upstream's cryptography calls
# (store.py, clients.py) and from openssl (the equivalence TLS key); and the other common ones.
KEY_KINDS = ("", "RSA ", "EC ", "ENCRYPTED ", "OPENSSH ")


class PrivateKeyTest(unittest.TestCase):
    def test_every_format_detected(self):
        for kind in KEY_KINDS:
            with self.subTest(kind=kind or "PKCS#8"):
                self.assertTrue(patterns.DETECT["PEM private key"].search(pem(kind)))

    def test_whole_block_removed_from_a_log_line(self):
        for kind in KEY_KINDS:
            with self.subTest(kind=kind or "PKCS#8"):
                s = Sanitizer()
                out = s.text(f"before\n{pem(kind)}\nafter\n")
                self.assertEqual(out, "before\n<private-key-1>\nafter\n")
                self.assertEqual(s.report()["replacements"], {"private-key": 1})

    def test_block_inside_json_removed(self):
        s = Sanitizer()
        out = s.text('{"private_pem": "' + pem("", newline="\\n") + '", "kid": "k1"}')
        self.assertEqual(out, '{"private_pem": "<private-key-1>", "kid": "k1"}')

    def test_truncated_block_loses_its_base64(self):
        out = Sanitizer().text("x " + pem("")[:80] + "\nnext line")
        self.assertNotIn("MIIEvQ", out)
        self.assertNotIn("PRIVATE KEY", out)

    def test_repository_check_refuses_a_key(self):
        sys.path.insert(0, str(ROOT / "tools" / "checks"))
        import check_repo

        self.assertEqual(check_repo.sensitive_findings("f.txt", "a\n" + pem("RSA ") + "\n"),
                         ["f.txt:2: PEM private key"])
        self.assertEqual(check_repo.sensitive_findings("snapshot.py", "LIKE '-----BEGIN %PRIVATE KEY-----%'"), [])


class RealKeyTest(unittest.TestCase):
    """Keys made the way the project makes them, when the tools are present (skipped otherwise)."""

    def check(self, text: str) -> None:
        self.assertTrue(patterns.DETECT["PEM private key"].search(text))
        out = Sanitizer().text(text)
        self.assertNotIn("PRIVATE KEY", out)
        self.assertLess(len(out), 40, out)

    def test_upstream_pkcs8_from_cryptography(self):
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
        except ImportError:
            self.skipTest("cryptography not installed")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        # As upstream's fhir/auth/store.py and clients.py write them.
        self.check(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()).decode())

    def test_openssl_key_of_the_equivalence_tls(self):
        import shutil
        import subprocess

        if not shutil.which("openssl"):
            self.skipTest("openssl not installed")
        with tempfile.TemporaryDirectory() as t:
            key = Path(t) / "k.pem"
            # As tools/equivalence/bootstrap.sh makes the server key.
            subprocess.run(["openssl", "req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=t", "-keyout", str(key),
                            "-out", str(Path(t) / "c.csr")], check=True, capture_output=True)
            self.check(key.read_text())


class SanitizeTest(unittest.TestCase):
    def test_planted_values_removed_and_counted(self):
        s = Sanitizer()
        out = s.text(PLANTED)
        for rx in patterns.DETECT.values():
            self.assertIsNone(rx.search(out), rx.pattern)
        self.assertNotIn(ACCOUNT, out)
        self.assertNotIn("eyJhbGci", out)
        self.assertNotIn("ghs_aaaa", out)
        self.assertNotIn("abc.def-ghi", out)
        self.assertIn("<arn-1> started", out)
        self.assertIn("account <account-1> again <account-1>", out)  # stable placeholder
        self.assertIn("<secret-1>", out)
        counts = s.report()["replacements"]
        self.assertEqual(counts["account"], 2)
        self.assertEqual((counts["arn"], counts["endpoint"], counts["access-key"], counts["secret"]), (1, 1, 1, 1))
        self.assertEqual(counts["token"], 3)
        self.assertEqual(counts["unique-id"], 2)
        self.assertIn(":pdr-cleanup-1 user", out)  # the session name stays; the role's ID goes (A-69)

    def test_every_detected_kind_has_a_replacement(self):
        covered = {label for _, label in patterns.REPLACE.values() if label}
        self.assertEqual(covered, set(patterns.DETECT))

    def test_clean_text_unchanged(self):
        text = "s3 arn arn:aws:s3:::bucket/key, placeholder 111111111111, 2026-12-08 10:00:00, id 12345678901\n"
        s = Sanitizer()
        self.assertEqual(s.text(text.replace("111111111111", "x")), text.replace("111111111111", "x"))
        self.assertEqual(s.report()["replacements"], {})

    def test_directory_in_place_with_report(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "p").mkdir()
            (d / "p" / "a.log").write_text(PLANTED)
            (d / "c.log").write_text(PLANTED)
            rep = d / "p" / "rep.json"
            self.assertEqual(main([str(d / "p"), str(d / "c.log"), "--report", str(rep)]), 0)
            self.assertNotIn(ACCOUNT, (d / "p" / "a.log").read_text() + (d / "c.log").read_text())
            self.assertIn("account", json.loads(rep.read_text())["replacements"])


class JsonTest(unittest.TestCase):
    """0.8-103: sanitized JSON is still JSON, nothing in it escapes the mask, and nothing else changes."""

    ARN = f"arn:aws:secretsmanager:us-east-1:{ACCOUNT}:secret:pdr/x-AbCdEf"
    KEY = "AKIA" + "ABCDEFGHIJKLMNOP"
    SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    TOKEN = "ghs_" + "a" * 36

    def nested(self, value, depth: int) -> str:
        """The value inside `depth` levels of JSON kept as a string, as in a rendered task definition."""
        for _ in range(depth):
            value = json.dumps({"value": value, "next": 1})
        return value

    def test_every_kind_at_every_depth_is_masked_and_parses(self):
        for sample in (self.ARN, ACCOUNT, self.KEY, self.TOKEN, f"aws_secret_access_key={self.SECRET}",
                       f'aws_secret_access_key="{self.SECRET}"', pem(""), "db.c1abcdefgh.us-east-1.rds.amazonaws.com",
                       "AROA" + "QWERTYUIOPASDFGHJ"):
            for around in ("{}", "x\n{}", "x\t{}\n", '"{}"'):
                for depth in (1, 2, 3):
                    with self.subTest(sample[:12], around=around, depth=depth):
                        out = Sanitizer().text(self.nested(around.replace("{}", sample), depth))
                        value = out
                        for _ in range(depth):
                            value = json.loads(value)
                            self.assertEqual(value["next"], 1)
                            value = value["value"]
                        self.assertRegex(value, r"<[a-z-]+-1>")
                        for secret in (ACCOUNT, self.KEY, self.SECRET, self.TOKEN, "MIIEvQ", "c1abcdefgh", "QWERTYUIOP"):
                            self.assertNotIn(secret, out)

    def test_the_defect_as_found(self):
        inner = json.dumps({"admin": self.ARN, "failure-check": self.ARN + "2"})
        doc = json.dumps([{"name": "PDR_SMART_SECRETS", "value": inner}], indent=1)
        s = Sanitizer()
        out = json.loads(s.text(doc))
        self.assertEqual(json.loads(out[0]["value"]), {"admin": "<arn-1>", "failure-check": "<arn-2>"})
        self.assertEqual(s.report()["replacements"], {"arn": 2})

    def test_an_account_as_a_number_becomes_a_string_and_measurements_stay(self):
        doc = f'{{"account": {ACCOUNT}, "seconds": 0.123456789012, "ms": 1797983227252, "x": 1e5}}'
        self.assertEqual(Sanitizer().text(doc), '{"account": "<account-1>", "seconds": 0.123456789012, "ms": 1797983227252, "x": 1e5}')

    def test_a_secret_is_known_by_its_name(self):
        for name in ("aws_secret_access_key", "SecretAccessKey", "SessionToken", "AWS_SESSION_TOKEN"):
            with self.subTest(name):
                self.assertEqual(Sanitizer().text(json.dumps({name: self.SECRET, "b": self.SECRET[:5]})),
                                 json.dumps({name: "<secret-1>", "b": self.SECRET[:5]}))

    def test_layout_and_clean_documents_do_not_change(self):
        for text in ('{ "a" :1.50,\n\t"b":["\\u00e9","\\/", "é"] }\n', '{"a": 1}\n{"b": "x\\ny"}\n', "[]", "{broken\n", ""):
            with self.subTest(text):
                s = Sanitizer()
                self.assertEqual(s.text(text), text)
                self.assertEqual(s.report()["replacements"], {})
        self.assertEqual(Sanitizer().text(f'{{ "a" :1.50,\n\t"é":"{ACCOUNT}" }}\n'), '{ "a" :1.50,\n\t"é":"<account-1>" }\n')

    def test_json_lines_among_plain_lines(self):
        text = f"start {ACCOUNT}\n" + json.dumps({"message": f"x\n{ACCOUNT}"}) + "\n" + pem("") + "\nend\n"
        self.assertEqual(Sanitizer().text(text),
                         "start <account-1>\n" + json.dumps({"message": "x\n<account-1>"}) + "\n<private-key-1>\nend\n")

    def test_escaped_text_that_is_not_json(self):
        for value in (ACCOUNT, self.KEY, self.TOKEN):
            with self.subTest(value[:4]):
                self.assertNotIn(value, Sanitizer().text(f'cut {{"message": "x\\n{value}'))
        self.assertEqual(Sanitizer().text(f'cut {{"a": "{{\\"b\\":\\"{self.ARN}\\"'), 'cut {"a": "{\\"b\\":\\"<arn-1>\\"')

    def test_a_second_pass_changes_nothing(self):
        once = Sanitizer().text(self.nested(PLANTED, 2) + "\n" + PLANTED)
        s = Sanitizer()
        self.assertEqual(s.text(once), once)
        self.assertEqual(s.report()["replacements"], {})

    def test_the_repository_check_sees_a_value_after_an_escape(self):
        for value in (ACCOUNT, self.KEY, "AROA" + "QWERTYUIOPASDFGHJ"):
            self.assertTrue(any(rx.search(f'"x\\n{value}"') for rx in patterns.DETECT.values()), value[:4])


if __name__ == "__main__":
    unittest.main()
