#!/usr/bin/env python3
"""Cost estimate from the machine-readable cost model.

    python cost/estimate.py                    # print the Markdown tables
    python cost/estimate.py --json cost/estimate.json

For each campaign and monthly projection: every line's quantity (an arithmetic
expression over the scenario's parameters) times its unit price from the pricing
snapshot, the totals by category and by cost class, the 30% contingency, and the
check against the campaign budget. Standard library only.

Every figure is a gross public list price estimate. It is not a measurement and
not a bill: free tier, credits and taxes are not applied (see `excluded` in the
model), and actual costs are reconciled from AWS billing data after a campaign.
"""

from __future__ import annotations

import argparse
import ast
import json
import operator
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def evaluate(expr: str, params: dict[str, float]) -> float:
    """Evaluate + - * / ( ) over numbers and parameter names, nothing else."""

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in params:
                raise KeyError(f"unknown parameter {node.id!r} in {expr!r}")
            return float(params[node.id])
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError(f"unsupported expression {expr!r}")

    return ev(ast.parse(expr, mode="eval"))


def price_scenario(scn: dict, prices: dict, contingency: float) -> dict:
    lines, by_cat, by_class = [], {}, {}
    for line in scn["lines"]:
        if line["price"] not in prices:
            raise KeyError(f"{scn['id']}: price {line['price']!r} not in the snapshot")
        p = prices[line["price"]]
        qty = evaluate(line["qty"], scn.get("params", {}))
        cost = qty * p["usd"]
        lines.append({**line, "quantity": round(qty, 4), "unit": p["unit"], "unit_price_usd": p["usd"],
                      "sku": p["sku"], "cost_usd": round(cost, 4)})
        by_cat[line["category"]] = by_cat.get(line["category"], 0.0) + cost
        by_class[line["class"]] = by_class.get(line["class"], 0.0) + cost
    subtotal = sum(by_cat.values())
    return {"id": scn["id"], "title": scn["title"], "lines": lines,
            "by_category": {k: round(v, 4) for k, v in sorted(by_cat.items())},
            "by_class": {k: round(v, 4) for k, v in sorted(by_class.items())},
            "subtotal_usd": round(subtotal, 4), "contingency_usd": round(subtotal * contingency, 4),
            "total_with_contingency_usd": round(subtotal * (1 + contingency), 4)}


def run(model_path: Path) -> dict:
    model = json.loads(model_path.read_text())
    snap = json.loads((ROOT / model["pricing_snapshot"]).read_text())
    prices, c = snap["prices"], model["contingency"]
    budget = model["budget"]
    campaigns = []
    for scn in model["campaigns"]:
        r = price_scenario(scn, prices, c)
        r["release"] = scn["release"]
        r["sensitivity"] = bool(scn.get("sensitivity"))
        r["allocation"] = scn.get("allocation")
        alloc = budget.get("allocations_usd", {}).get(scn.get("allocation"))
        r["allocation_usd"] = alloc
        r["within_allocation"] = None if alloc is None else r["total_with_contingency_usd"] <= alloc
        r["lifetime_hours"] = scn["params"]["infra_hours"]
        r["within_max_usd"] = r["total_with_contingency_usd"] <= budget["campaign_max_usd"]
        r["within_lifetime"] = r["lifetime_hours"] <= budget["max_lifetime_hours"]
        campaigns.append(r)
    alternatives = [{**price_scenario(a, prices, c), "alternative": a["alternative"]}
                    for a in model.get("alternative_campaigns", [])]
    guard = price_scenario(model["guardrails"], prices, c)
    monthly = [price_scenario(m, prices, c) for m in model["monthly_projections"]]
    offers = {k: v["publicationDate"] for k, v in snap["offers"].items()}
    return {"region": model["region"], "contingency": c, "budget": budget,
            "pricing_publication_dates": offers, "campaigns": campaigns,
            "alternative_campaigns": alternatives, "guardrails_monthly": guard, "monthly_projections": monthly, "excluded": model["excluded"]}


def usd(x: float) -> str:
    return f"{x:,.2f}"


def markdown(est: dict) -> str:
    out = []
    out.append("| Campaign | Release | Infra hours | Subtotal | +30% contingency | Total | Allocation | Within allocation |")
    out.append("|---|---|---:|---:|---:|---:|---:|---|")
    for c in est["campaigns"]:
        alloc = "—" if c["allocation_usd"] is None else usd(c["allocation_usd"])
        within = "n/a" if c["within_allocation"] is None else ("yes" if c["within_allocation"] else "**NO**")
        out.append(f"| {c['id']}: {c['title']} | {c['release']} | {c['lifetime_hours']:g} | {usd(c['subtotal_usd'])} | "
                   f"{usd(c['contingency_usd'])} | **{usd(c['total_with_contingency_usd'])}** | {alloc} | {within} |")
    planned = [c for c in est["campaigns"] if not c["sensitivity"]]
    tot = sum(c["total_with_contingency_usd"] for c in planned)
    out.append(f"| Planned campaigns (sensitivity lines excluded) | | | | | **{usd(tot)}** | "
               f"{usd(sum(v for k, v in est['budget']['allocations_usd'].items() if k not in ('total', 'contingency')))} "
               f"+ {usd(est['budget']['allocations_usd']['contingency'])} reserve | |")
    out.append("")
    cats = sorted({k for c in est["campaigns"] for k in c["by_category"]})
    out.append("By category, before contingency (USD):\n")
    out.append("| Campaign | " + " | ".join(cats) + " |")
    out.append("|---|" + "---:|" * len(cats))
    for c in est["campaigns"]:
        out.append(f"| {c['id']} | " + " | ".join(usd(c["by_category"].get(k, 0)) for k in cats) + " |")
    out.append("")
    out.append("The benchmark campaign (C2) priced on each architecture alternative (USD):\n")
    out.append("| Alternative | Subtotal | Total +30% |")
    out.append("|---|---:|---:|")
    for a in est["alternative_campaigns"]:
        out.append(f"| {a['title']} | {usd(a['subtotal_usd'])} | **{usd(a['total_with_contingency_usd'])}** |")
    out.append("")
    g = est["guardrails_monthly"]
    out.append(f"Persistent guardrail stack: {usd(g['subtotal_usd'])} per month before contingency "
               f"({usd(g['total_with_contingency_usd'])} with it).\n")
    classes = ["fixed", "variable", "storage", "network", "observability", "one_time"]
    out.append("Monthly projections (USD per month, gross list price):\n")
    out.append("| Projection | " + " | ".join(classes) + " | Subtotal | Total +30% |")
    out.append("|---|" + "---:|" * (len(classes) + 2))
    for m in est["monthly_projections"]:
        out.append(f"| {m['id']}: {m['title']} | " + " | ".join(usd(m["by_class"].get(k, 0)) for k in classes)
                   + f" | {usd(m['subtotal_usd'])} | **{usd(m['total_with_contingency_usd'])}** |")
    return "\n".join(out)


def lines_markdown(est: dict, cid: str) -> str:
    c = next(x for x in est["campaigns"] + est["alternative_campaigns"] + est["monthly_projections"]
             if x["id"] == cid)
    out = ["| Service | Price key | Quantity | Unit | Unit price | Cost |", "|---|---|---:|---|---:|---:|"]
    for line in c["lines"]:
        out.append(f"| {line['service']} | `{line['price']}` | {line['quantity']:,.4g} | {line['unit']} | "
                   f"{line['unit_price_usd']:.7g} | {line['cost_usd']:.4f} |")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=ROOT / "cost" / "cost-model.json")
    ap.add_argument("--json", type=Path, help="write the full estimate as JSON")
    ap.add_argument("--lines", help="print the priced lines of one campaign or projection")
    args = ap.parse_args()
    est = run(args.model)
    if args.json:
        args.json.write_text(json.dumps(est, indent=2) + "\n")
    print(lines_markdown(est, args.lines) if args.lines else markdown(est))
    over = [c["id"] for c in est["campaigns"] if not c["sensitivity"] and (not (c["within_max_usd"] and c["within_lifetime"]) or c["within_allocation"] is False)]
    if over:
        print(f"\nOVER BUDGET OR LIFETIME: {over}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
