#!/usr/bin/env python3
"""Cost estimate from the machine-readable cost model.

    python cost/estimate.py                    # print the Markdown tables
    python cost/estimate.py --json cost/estimate.json
    python cost/estimate.py --set M2-continuous-api.hapi_tasks=4   # what-if run
    python cost/estimate.py --profile benchmark                     # cost of a deployment profile

For each campaign and monthly projection: every line's quantity (an arithmetic
expression over the scenario's parameters) times its unit price from the pricing
snapshot, the totals by category and by cost class, the 30% contingency, and the
check against the campaign budget. Standard library only.

What-if runs: `--set SCENARIO.PARAM=EXPR` (repeatable) replaces one existing
parameter of one scenario. EXPR uses the same evaluator as the quantities
(numbers, parameter names of that scenario as committed, + - * / and
parentheses), so `--set C2-benchmark.infra_hours=infra_hours*1.5` works. Every
override is recorded in the output, and an overridden run is never written over
the committed `cost/estimate.json`.

Every figure is a gross public list price estimate. It is not a measurement and
not a bill: free tier, credits and taxes are not applied (see `excluded` in the
model), and actual costs are reconciled from AWS billing data after a campaign.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import math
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
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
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


SCENARIO_GROUPS = ("campaigns", "alternative_campaigns", "monthly_projections")


def parse_override(text: str) -> tuple[str, str, str]:
    """Split 'SCENARIO.PARAM=EXPR' into its three parts."""
    target, sep, expr = text.partition("=")
    scenario, dot, param = target.strip().rpartition(".")
    if not sep or not dot or not scenario or not param or not expr.strip():
        raise ValueError(f"override {text!r} is not of the form SCENARIO.PARAM=EXPR")
    return scenario, param.strip(), expr.strip()


def _scenarios(model: dict) -> list[dict]:
    found = [s for g in SCENARIO_GROUPS for s in model.get(g, [])]
    return found + ([model["guardrails"]] if "guardrails" in model else [])


def apply_overrides(model: dict, overrides: list[str]) -> tuple[dict, list[dict]]:
    """Return a copy of the model with the overrides applied, and the record of each one.

    Only an existing parameter of an existing scenario can be overridden, at most once per run;
    the expression is evaluated over that scenario's committed parameters.
    """
    model = copy.deepcopy(model)
    by_id = {s["id"]: s for s in _scenarios(model)}
    original = {sid: dict(s.get("params", {})) for sid, s in by_id.items()}
    records, seen = [], set()
    for text in overrides:
        sid, param, expr = parse_override(text)
        if sid not in by_id:
            raise KeyError(f"override {text!r}: unknown scenario {sid!r}")
        if param not in original[sid]:
            raise KeyError(f"override {text!r}: scenario {sid!r} has no parameter {param!r}")
        if (sid, param) in seen:
            raise ValueError(f"override {text!r}: {sid}.{param} is overridden more than once")
        seen.add((sid, param))
        value = evaluate(expr, original[sid])
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"override {text!r}: value {value} is not a finite non-negative number")
        by_id[sid]["params"][param] = value
        records.append({"scenario": sid, "param": param, "expr": expr,
                        "from": original[sid][param], "to": value})
    return model, records


def run(model_path: Path, overrides: list[str] | None = None) -> dict:
    model = json.loads(model_path.read_text())
    applied: list[dict] = []
    if overrides:
        model, applied = apply_overrides(model, overrides)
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
    est = {"region": model["region"], "contingency": c, "budget": budget,
           "pricing_publication_dates": offers, "campaigns": campaigns,
           "alternative_campaigns": alternatives, "guardrails_monthly": guard, "monthly_projections": monthly, "excluded": model["excluded"]}
    if applied:
        est["overrides"] = applied
    return est


def usd(x: float) -> str:
    return f"{x:,.2f}"


def overrides_markdown(est: dict) -> str:
    if not est.get("overrides"):
        return ""
    out = ["**What-if run, not the committed estimate.** Overrides:", ""]
    for o in est["overrides"]:
        out.append(f"- `{o['scenario']}.{o['param']}`: {o['from']:g} -> {o['to']:g} (`{o['expr']}`)")
    return "\n".join(out) + "\n\n"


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
    ap.add_argument("--profile", help="price a deployment profile (cost/profiles.json -> its scenario's lines)")
    ap.add_argument("--set", dest="overrides", action="append", default=[], metavar="SCENARIO.PARAM=EXPR",
                    help="what-if: override one scenario parameter (repeatable)")
    args = ap.parse_args()
    if args.overrides and args.json and args.json.resolve() == (ROOT / "cost" / "estimate.json").resolve():
        print("refusing to write a what-if run over the committed cost/estimate.json", file=sys.stderr)
        return 2
    try:
        est = run(args.model, args.overrides)
    except (KeyError, ValueError, ZeroDivisionError, SyntaxError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        args.json.write_text(json.dumps(est, indent=2) + "\n")
    if args.profile:
        mapping = json.loads((ROOT / "cost" / "profiles.json").read_text())["profiles"]
        if args.profile not in mapping:
            print(f"error: unknown profile {args.profile!r}; known: {', '.join(sorted(mapping))}", file=sys.stderr)
            return 2
        sid = mapping[args.profile]["scenario"]
        if sid is None:
            print(f"Profile {args.profile}: {mapping[args.profile].get('note', 'not deployed, no cost')}")
            return 0
        scn = next(x for x in est["campaigns"] + est["monthly_projections"] if x["id"] == sid)
        print(overrides_markdown(est) + f"Profile **{args.profile}** is priced by scenario **{sid}**: "
              f"USD {usd(scn['subtotal_usd'])} before contingency, **{usd(scn['total_with_contingency_usd'])}** with it "
              f"(gross list price estimate).\n")
        for d in mapping[args.profile].get("known_differences", []):
            print(f"- Difference: `{d['item']}`: {d['reason']}")
        print("\n" + lines_markdown(est, sid))
        return 0
    print(overrides_markdown(est) + (lines_markdown(est, args.lines) if args.lines else markdown(est)))
    over = [c["id"] for c in est["campaigns"] if not c["sensitivity"] and (not (c["within_max_usd"] and c["within_lifetime"]) or c["within_allocation"] is False)]
    if over:
        print(f"\nOVER BUDGET OR LIFETIME: {over}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
