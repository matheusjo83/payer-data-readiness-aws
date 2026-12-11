"""Cost Explorer queries for cost reconciliation (D-73 proposed; docs/17-oidc-iam-roles.md section 9).

Cost Explorer is charged per paginated API request (list price USD 0.01 per request on the primary
billing view, read 2026-12-10; an estimate until re-read before each campaign), and its data lags:
AWS documents a refresh at least once every 24 hours, with some data later. So this module:

- caps the paginated requests of one campaign (MAX_REQUESTS_PER_CAMPAIGN) and refuses the request
  that would exceed the cap before sending it;
- caches every complete answer by the hash of its request, so a repeated query costs nothing;
- refuses to query before SETTLE_HOURS after the campaign window ends, and marks figures read
  before FINAL_HOURS as provisional;
- records each charged request in a ledger, whose estimated cost is part of the campaign's spend.

It is never a shutdown mechanism: the cost meter (lifecycle/pdr_lifecycle/costmeter.py), the
watchdog and the budget act on the running inventory and do not import this module (tested).
Only the audit role may call ce:GetCostAndUsage (modules/iam-guardrails). The client is supplied by
the caller and must target the Cost Explorer endpoint in us-east-1.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

PRICE_PER_REQUEST_USD = 0.01
MAX_REQUESTS_PER_CAMPAIGN = 10
SETTLE_HOURS = 24
FINAL_HOURS = 72
TAG_KEY = "pdr:deployment-id"


class QueryBudgetExceeded(RuntimeError):
    """The next paginated request would exceed the campaign's cap."""


class TooEarly(RuntimeError):
    """Billing data for the window cannot have settled yet."""


def campaign_request(deployment_id: str, start: dt.date, end: dt.date) -> dict:
    """GetCostAndUsage request for one deployment: daily unblended cost by service, filtered on the
    deployment tag (an activated cost allocation tag). `end` is exclusive, as in the API."""
    if not deployment_id or end <= start:
        raise ValueError("a deployment ID and a non-empty period are required")
    return {
        "TimePeriod": {"Start": start.isoformat(), "End": end.isoformat()},
        "Granularity": "DAILY",
        "Metrics": ["UnblendedCost"],
        "Filter": {"Tags": {"Key": TAG_KEY, "Values": [deployment_id], "MatchOptions": ["EQUALS"]}},
        "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}],
    }


def _key(request: dict) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class CostQueries:
    """Capped, cached Cost Explorer access for one campaign; state lives in `cache_dir`."""

    def __init__(self, campaign: str, cache_dir: Path, max_requests: int = MAX_REQUESTS_PER_CAMPAIGN):
        if max_requests < 1:
            raise ValueError("max_requests must be positive")
        self.campaign = campaign
        self.dir = Path(cache_dir)
        self.max_requests = max_requests
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.dir / "ledger.json"
        if self.ledger_path.exists():
            self.ledger = json.loads(self.ledger_path.read_text())
            if self.ledger.get("campaign") != campaign:
                raise ValueError(f"cache belongs to {self.ledger.get('campaign')}, not {campaign}")
        else:
            self.ledger = {"campaign": campaign, "price_per_request_usd": PRICE_PER_REQUEST_USD,
                           "max_requests": max_requests, "requests": 0, "estimated_usd": 0.0, "queries": []}

    @property
    def requests(self) -> int:
        return self.ledger["requests"]

    @property
    def estimated_usd(self) -> float:
        return round(self.ledger["requests"] * PRICE_PER_REQUEST_USD, 2)

    def _save(self) -> None:
        self.ledger["estimated_usd"] = self.estimated_usd
        self.ledger_path.write_text(json.dumps(self.ledger, indent=2, sort_keys=True) + "\n")

    def get_cost_and_usage(self, client, request: dict, window_end: dt.datetime, now: dt.datetime) -> dict:
        """The merged answer to `request` (every page), from the cache when it is there."""
        age_hours = (now - window_end).total_seconds() / 3600
        if age_hours < SETTLE_HOURS:
            raise TooEarly(f"billing data lags up to {SETTLE_HOURS} h; window ended {age_hours:.1f} h ago")
        key = _key(request)
        cached = self.dir / f"{key}.json"
        if cached.exists():
            return json.loads(cached.read_text())

        results, token, pages = [], None, 0
        while True:
            if self.ledger["requests"] >= self.max_requests:
                self._save()
                raise QueryBudgetExceeded(f"{self.campaign}: cap of {self.max_requests} Cost Explorer requests reached")
            page = client.get_cost_and_usage(**request, **({"NextPageToken": token} if token else {}))
            self.ledger["requests"] += 1
            pages += 1
            results += page.get("ResultsByTime", [])
            token = page.get("NextPageToken")
            if not token:
                break
        answer = {"request": request, "ResultsByTime": results, "pages": pages,
                  "retrieved_at": now.isoformat(), "provisional": age_hours < FINAL_HOURS}
        cached.write_text(json.dumps(answer, indent=2, sort_keys=True) + "\n")
        self.ledger["queries"].append({"key": key, "pages": pages, "retrieved_at": now.isoformat(),
                                       "provisional": answer["provisional"]})
        self._save()
        return answer


def total_usd(answer: dict) -> float:
    """Sum of the unblended cost over every day and service of an answer."""
    total = 0.0
    for day in answer["ResultsByTime"]:
        for group in day.get("Groups", []):
            total += float(group["Metrics"]["UnblendedCost"]["Amount"])
        if not day.get("Groups") and "Total" in day:
            total += float(day["Total"]["UnblendedCost"]["Amount"])
    return round(total, 6)
