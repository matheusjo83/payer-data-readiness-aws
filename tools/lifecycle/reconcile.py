"""Reconciliation record (02-cost-estimate.md §6, D-41): build, validate, check consistency.

`build` turns the cost meter's lines (estimate, price keys from the committed snapshot) into a
record whose actual figures stay null until billing data exists; `check` validates the schema
and the arithmetic: totals are the sums of the lines, net = gross - free tier - credits (to the
cent), and a record marked reconciled has every actual figure.
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.lifecycle import schema

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "schemas/reconciliation.schema.json"
ACTUALS = ("actual_gross_usd", "free_tier_discount_usd", "credits_usd", "net_billed_usd")


def build(campaign: str, deployment_id: str, release: str, region: str, meter_lines: dict, prices: dict,
          pricing_date: str, configuration: dict | None = None) -> dict:
    lines = []
    for key, usd in sorted(meter_lines.items()):
        p = prices[key]
        lines.append({"service": p.get("offer", key.split(".")[0]), "sku": p["sku"], "price_key": key,
                      "resource_configuration": (configuration or {}).get(key, p.get("description", "")),
                      "estimated_usd": round(usd, 6), **{a: None for a in ACTUALS}})
    total = round(sum(x["estimated_usd"] for x in lines), 6)
    return {"schema_version": 1, "campaign": campaign, "deployment_id": deployment_id, "release": release,
            "region": region, "currency": "USD", "pricing_reference_date": pricing_date,
            "billing": {"status": "pending", "cost_explorer": False, "cost_and_usage_report": False,
                        "cost_allocation_tag": "pdr:deployment-id", "retrieved_at": None},
            "lines": lines, "totals": {"estimated_usd": total, **{a: None for a in ACTUALS}},
            "unit_costs": {"per_million_records_usd": None, "per_gb_processed_usd": None,
                           "per_thousand_api_requests_usd": None, "basis": "estimate"}}


def check(record: dict) -> list[str]:
    errors = schema.validate(record, json.loads(SCHEMA.read_text()))
    if errors:
        return errors
    lines, totals = record["lines"], record["totals"]
    if abs(sum(x["estimated_usd"] for x in lines) - totals["estimated_usd"]) > 0.01:
        errors.append("totals.estimated_usd is not the sum of the lines")
    reconciled = record["billing"]["status"] == "reconciled"
    for i, x in enumerate(lines):
        if reconciled and any(x[a] is None for a in ACTUALS):
            errors.append(f"lines[{i}]: reconciled record with a missing actual figure")
        if all(x[a] is not None for a in ACTUALS):
            net = x["actual_gross_usd"] - x["free_tier_discount_usd"] - x["credits_usd"]
            if abs(net - x["net_billed_usd"]) > 0.01:
                errors.append(f"lines[{i}]: net_billed_usd != gross - free tier - credits")
    for a in ACTUALS:
        vals = [x[a] for x in lines]
        if all(v is not None for v in vals):
            if totals[a] is None or abs(sum(vals) - totals[a]) > 0.01:
                errors.append(f"totals.{a} is not the sum of the lines")
        elif totals[a] is not None:
            errors.append(f"totals.{a} set while a line has none")
    if reconciled and record["billing"]["retrieved_at"] is None:
        errors.append("billing.retrieved_at missing on a reconciled record")
    return errors
