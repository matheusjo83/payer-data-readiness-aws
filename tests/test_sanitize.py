"""Sanitizer (0.4-14, D-44): planted values are removed, counted and replaced stably; what
check_repo.py refuses is what the sanitizer removes."""

from __future__ import annotations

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
)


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
            (d / "a.log").write_text(PLANTED)
            (d / "b.bin").write_bytes(b"\xff\xfe\x00")
            rep = d / "rep.json"
            self.assertEqual(main([str(d / "a.log"), str(d / "b.bin"), "--report", str(rep)]), 0)
            self.assertNotIn(ACCOUNT, (d / "a.log").read_text())
            self.assertIn("b.bin", rep.read_text())


if __name__ == "__main__":
    unittest.main()
