"""Unit tests of tools/checks/check_repo.py: each check must fire on a planted example."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_repo", ROOT / "tools" / "checks" / "check_repo.py")
check_repo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_repo)


class LinkTest(unittest.TestCase):
    def test_existing_and_external_links_pass(self):
        text = ("[a](05-approvals.md) [b](adr/README.md#section) [c](https://example.org/x) "
                "[d](#local) [e](mailto:x@example.org) [f](adr/)")
        self.assertEqual(check_repo.broken_links("docs/status.md", text), [])

    def test_broken_link_found(self):
        errs = check_repo.broken_links("docs/status.md", "line\nsee [x](no-such-file.md#a)")
        self.assertEqual(len(errs), 1)
        self.assertIn("docs/status.md:2", errs[0])

    def test_code_blocks_ignored(self):
        self.assertEqual(check_repo.broken_links("README.md", "```\n[x](missing.md)\n```"), [])


class SensitiveTest(unittest.TestCase):
    def test_planted_values_found(self):
        planted = {
            "account": "account " + "1234" * 3,
            "arn": "arn:" + "aws:iam::role/x",
            "key": "AKIA" + "ABCDEFGHIJKLMNOP",
            "secret": "aws_secret_access_key" + " = x",
            "rds": "db1.abc123." + "us-east-1.rds.amazonaws.com",
            "api": "abcd.execute-api." + "us-east-1.amazonaws.com",
        }
        for name, line in planted.items():
            with self.subTest(name=name):
                self.assertEqual(len(check_repo.sensitive_findings("f.md", line)), 1, line)

    def test_ordinary_text_passes(self):
        text = ("Price 0.04048 per vCPU-hour; SKU 8VCNEHQMSCQS4P39; 1234567890123 is 13 digits; "
                "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json; "
                "commit fb4d00535af4422fb8297bc9f24aa3a24bcc0dd8")
        self.assertEqual(check_repo.sensitive_findings("f.md", text), [])


class TreeTest(unittest.TestCase):
    def test_repository_is_clean(self):
        files = check_repo.tracked_files()
        self.assertGreater(len(files), 0)
        self.assertEqual(check_repo.check_json(files) + check_repo.check_links(files)
                         + check_repo.check_sensitive(files), [])


if __name__ == "__main__":
    unittest.main()
