"""Scan gates (0.4-03, 0.4-04, D-37): blocking thresholds, waivers by ID, expiry."""

from __future__ import annotations

import datetime as dt
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.security import scan

TODAY = dt.date(2026, 12, 8)
WAIVER = {"scope": "image:dashboard", "package": "pillow", "version": "11.3.0", "ids": ["CVE-1"],
          "reason": "r", "owner": "o", "expires": "2027-01-01"}


def grype(*matches):
    return {"matches": [{"vulnerability": {"id": i, "severity": sev, "fix": {"versions": ["9"], "state": "fixed"}},
                         "artifact": {"name": pkg, "version": ver, "type": "python"}} for pkg, ver, i, sev in matches]}


def osv(*groups):
    return {"results": [{"source": {"path": "requirements.txt"}, "packages": [
        {"package": {"name": pkg, "version": ver}, "groups": [{"ids": [i], "aliases": [], "max_severity": sc}]}
        for pkg, ver, i, sc in groups]}]}


def judge_image(report, waivers=(WAIVER,), today=TODAY):
    return scan.judge(scan.grype_findings(report), lambda f: "image:dashboard", scan.image_blocking, list(waivers), today)


class ScanTest(unittest.TestCase):
    def test_image_critical_blocks_unless_waived_by_id(self):
        self.assertTrue(judge_image(grype(("pillow", "11.3.0", "CVE-1", "Critical")))["ok"])
        r = judge_image(grype(("pillow", "11.3.0", "CVE-2", "Critical")))  # new ID, same package
        self.assertFalse(r["ok"])
        self.assertEqual(r["blocking"][0]["ids"], ["CVE-2"])
        self.assertFalse(judge_image(grype(("pillow", "12.0.0", "CVE-1", "Critical")))["ok"])  # other version
        self.assertTrue(judge_image(grype(("x", "1", "CVE-3", "High")))["ok"])  # High does not block images

    def test_expired_waiver_fails(self):
        r = judge_image(grype(("pillow", "11.3.0", "CVE-1", "Critical")), today=dt.date(2027, 1, 2))
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["expired_waivers"]), 1)

    def test_unused_waiver_reported(self):
        r = judge_image(grype(("x", "1", "CVE-3", "Low")))
        self.assertTrue(r["ok"])
        self.assertEqual(r["unused_waivers_in_scope"][0]["package"], "pillow")

    def test_deps_threshold_and_unknown_score(self):
        def j(*g):
            return scan.judge(scan.osv_findings(osv(*g)), lambda f: "deps", scan.deps_blocking, [], TODAY)
        self.assertTrue(j(("a", "1", "PYSEC-1", "6.9"))["ok"])
        self.assertFalse(j(("a", "1", "PYSEC-1", "7.0"))["ok"])
        self.assertFalse(j(("a", "1", "PYSEC-1", ""))["ok"])  # unknown score blocks

    def test_repository_waivers_are_complete(self):
        for w in json.loads(scan.WAIVERS.read_text())["waivers"]:
            self.assertTrue(w["reason"] and w["owner"] and w["ids"], w)
            self.assertRegex(w["scope"], r"^(deps|image:[a-z-]+)$")
            dt.date.fromisoformat(w["expires"])


if __name__ == "__main__":
    unittest.main()
