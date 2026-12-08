"""Reconciliation record and evidence sums (0.4-10, D-41): schema, arithmetic, tampering."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.lifecycle import evidence, reconcile, schema

PRICES = json.loads((ROOT / "cost/prices.us-east-1.json").read_text())["prices"]
LINES = {"fargate.arm.vcpu_hour": 0.4, "rds.pg.db.t4g.medium.single-az.hour": 0.13}


def record():
    return reconcile.build("C1-smoke", "d-1", "v0.8.0", "us-east-1", LINES, PRICES, "2026-12-01")


def reconciled():
    r = record()
    for x in r["lines"]:
        x.update(actual_gross_usd=x["estimated_usd"] + 0.05, free_tier_discount_usd=0.0, credits_usd=0.01,
                 net_billed_usd=x["estimated_usd"] + 0.04)
    for a in reconcile.ACTUALS:
        r["totals"][a] = round(sum(x[a] for x in r["lines"]), 6)
    r["billing"].update(status="reconciled", cost_explorer=True, retrieved_at="2026-12-10T08:00:00+00:00")
    return r


class ReconcileTest(unittest.TestCase):
    def test_pending_and_reconciled_records_validate(self):
        self.assertEqual(reconcile.check(record()), [])
        self.assertEqual(reconcile.check(reconciled()), [])
        self.assertEqual(record()["lines"][0]["sku"], PRICES["fargate.arm.vcpu_hour"]["sku"])

    def test_inconsistencies_are_reported(self):
        r = reconciled()
        r["lines"][0]["net_billed_usd"] += 1
        self.assertTrue(any("net_billed_usd" in e for e in reconcile.check(r)))
        r = reconciled()
        r["totals"]["estimated_usd"] += 1
        self.assertIn("totals.estimated_usd is not the sum of the lines", reconcile.check(r))
        r = reconciled()
        r["lines"][1]["credits_usd"] = None
        self.assertIn("lines[1]: reconciled record with a missing actual figure", reconcile.check(r))
        r = record()
        r["billing"]["status"] = "reconciled"
        self.assertTrue(reconcile.check(r))

    def test_schema_rejects_shape_errors(self):
        for mutate, needle in ((lambda r: r.pop("region"), "missing region"),
                               (lambda r: r.update(currency="EUR"), "must be 'USD'"),
                               (lambda r: r.update(extra=1), "unexpected property extra"),
                               (lambda r: r["lines"][0].update(estimated_usd=-1), "below 0"),
                               (lambda r: r.update(pricing_reference_date="Dec 1"), "not a valid date"),
                               (lambda r: r.update(lines=[]), "at least 1")):
            r = copy.deepcopy(record())
            mutate(r)
            self.assertTrue(any(needle in e for e in reconcile.check(r)), (needle, reconcile.check(r)))

    def test_validator_refuses_unknown_keywords(self):
        self.assertIn("unsupported keywords", schema.validate(1, {"type": "number", "multipleOf": 2})[0])


class EvidenceTest(unittest.TestCase):
    def test_package_sanitizes_then_verify_detects_tampering(self):
        account = "4" * 4 + "5" * 4 + "6" * 4
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "pkg"
            m, problems = evidence.package(
                d, {"aws.region": evidence.fact("us-east-1", "recorded")},
                {"sub/facts.json": "{}\n"}, {"log.txt": "task arn:aws:ecs:us-east-1:" + account + ":task/c/abc\n"},
                {}, "run it", ["a limitation"])
            self.assertEqual(problems, [])
            self.assertEqual(m["sanitized"]["replacements"], {"arn": 1})
            self.assertNotIn(account, (d / "logs" / "log.txt").read_text())
            self.assertEqual(evidence.verify(d), [])
            (d / "results" / "sub" / "facts.json").write_text('{"changed": true}\n')
            (d / "added.txt").write_text("x")
            problems = evidence.verify(d)
            self.assertIn("checksum mismatch: results/sub/facts.json", problems)
            self.assertIn("not in SHA256SUMS: added.txt", problems)

    def test_facts_hold_digests_not_arns(self):
        class R:
            kind, id, attrs = "task", "arn:aws:ecs:us-east-1:" + "7" * 12 + ":task/c/1", {"cpu": 1024}
        facts = evidence.aws_facts([R()], "v0.8.0", {}, "us-east-1", "d", {})
        self.assertNotIn("arn:", json.dumps(facts))
        self.assertTrue(facts["tasks"][0]["task_digest"].startswith("sha256:"))


if __name__ == "__main__":
    unittest.main()
