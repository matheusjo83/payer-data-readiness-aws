"""Cost Explorer access for reconciliation (tools/lifecycle/billing.py, D-73 proposed): capped,
cached, never before billing data can settle, never a shutdown mechanism. A fake client only."""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.lifecycle import billing

END = dt.datetime(2026, 12, 12, 6, 0, tzinfo=dt.UTC)


class FakeCE:
    def __init__(self, pages: int = 1, amount: str = "1.25"):
        self.pages, self.amount, self.calls = pages, amount, []

    def get_cost_and_usage(self, **kw):
        self.calls.append(kw)
        n = len(self.calls)
        page = {"ResultsByTime": [{"TimePeriod": {"Start": f"2026-12-1{n}"},
                                   "Groups": [{"Keys": ["Amazon RDS"], "Metrics": {"UnblendedCost": {"Amount": self.amount, "Unit": "USD"}}}]}]}
        if n % self.pages:
            page["NextPageToken"] = f"t{n}"
        return page


class BillingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.req = billing.campaign_request("c1-0001", dt.date(2026, 12, 11), dt.date(2026, 12, 13))

    def test_request_filters_on_the_deployment_tag(self):
        self.assertEqual(self.req["Filter"]["Tags"], {"Key": "pdr:deployment-id", "Values": ["c1-0001"], "MatchOptions": ["EQUALS"]})
        self.assertEqual(self.req["Granularity"], "DAILY")
        with self.assertRaises(ValueError):
            billing.campaign_request("x", dt.date(2026, 12, 13), dt.date(2026, 12, 13))

    def test_too_early_makes_no_request(self):
        ce, q = FakeCE(), billing.CostQueries("C1-smoke", self.tmp)
        with self.assertRaises(billing.TooEarly):
            q.get_cost_and_usage(ce, self.req, END, END + dt.timedelta(hours=23))
        self.assertEqual(ce.calls, [])
        self.assertEqual(q.requests, 0)

    def test_every_page_is_charged_and_cached(self):
        ce, q = FakeCE(pages=3), billing.CostQueries("C1-smoke", self.tmp)
        a = q.get_cost_and_usage(ce, self.req, END, END + dt.timedelta(hours=30))
        self.assertEqual((len(ce.calls), q.requests, a["pages"]), (3, 3, 3))
        self.assertEqual(ce.calls[1]["NextPageToken"], "t1")
        self.assertTrue(a["provisional"])
        self.assertAlmostEqual(billing.total_usd(a), 3.75)
        self.assertEqual(q.estimated_usd, 0.03)
        again = billing.CostQueries("C1-smoke", self.tmp).get_cost_and_usage(ce, self.req, END, END + dt.timedelta(hours=80))
        self.assertEqual(len(ce.calls), 3, "a cached answer costs nothing")
        self.assertEqual(again["ResultsByTime"], a["ResultsByTime"])

    def test_final_figures_after_the_settling_period(self):
        a = billing.CostQueries("C1-smoke", self.tmp).get_cost_and_usage(FakeCE(), self.req, END, END + dt.timedelta(hours=73))
        self.assertFalse(a["provisional"])

    def test_cap_refuses_the_request_that_would_exceed_it(self):
        ce, q = FakeCE(pages=5), billing.CostQueries("C1-smoke", self.tmp, max_requests=4)
        with self.assertRaises(billing.QueryBudgetExceeded):
            q.get_cost_and_usage(ce, self.req, END, END + dt.timedelta(hours=30))
        self.assertEqual(len(ce.calls), 4)
        ledger = json.loads((self.tmp / "ledger.json").read_text())
        self.assertEqual((ledger["requests"], ledger["estimated_usd"]), (4, 0.04))
        self.assertEqual(list(self.tmp.glob("[0-9a-f]*.json")), [], "a partial answer is never cached")

    def test_cap_holds_across_processes(self):
        billing.CostQueries("C1-smoke", self.tmp, max_requests=2).get_cost_and_usage(FakeCE(), self.req, END, END + dt.timedelta(hours=30))
        other = billing.campaign_request("c1-0001", dt.date(2026, 12, 10), dt.date(2026, 12, 13))
        q = billing.CostQueries("C1-smoke", self.tmp, max_requests=2)
        q.get_cost_and_usage(FakeCE(), other, END, END + dt.timedelta(hours=30))
        with self.assertRaises(billing.QueryBudgetExceeded):
            q.get_cost_and_usage(FakeCE(), billing.campaign_request("c1-0001", dt.date(2026, 12, 9), dt.date(2026, 12, 13)),
                                 END, END + dt.timedelta(hours=30))

    def test_cache_is_per_campaign(self):
        billing.CostQueries("C1-smoke", self.tmp)._save()
        with self.assertRaises(ValueError):
            billing.CostQueries("C2-benchmark", self.tmp)

    def test_cap_cost_fits_the_c1_allocation_with_the_estimate(self):
        model = json.loads((ROOT / "cost/cost-model.json").read_text())
        estimate = json.loads((ROOT / "cost/estimate.json").read_text())
        c1 = next(c for c in estimate["campaigns"] if c["id"] == "C1-smoke")
        cap_usd = billing.MAX_REQUESTS_PER_CAMPAIGN * billing.PRICE_PER_REQUEST_USD
        self.assertLessEqual(c1["total_with_contingency_usd"] + cap_usd, model["budget"]["allocations_usd"]["smoke_test"])

    def test_never_a_shutdown_mechanism(self):
        for f in ("lifecycle/pdr_lifecycle/costmeter.py", "lifecycle/pdr_lifecycle/watchdog.py",
                  "lifecycle/pdr_lifecycle/teardown.py"):
            text = (ROOT / f).read_text()
            self.assertNotRegex(text, r"(?m)^\s*(from|import)\s+[\w.]*billing\b", f)
            self.assertNotIn("get_cost_and_usage", text, f)
            self.assertNotRegex(text, r"client\(\s*[\"']ce[\"']", f)


if __name__ == "__main__":
    unittest.main()
