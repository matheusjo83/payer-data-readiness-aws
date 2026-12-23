#!/usr/bin/env python3
"""Regression method 2 (D-113): how a measurement (time, memory, size) is judged between two versions.

    python tools/regression/measurements.py judge --out DIR \\
        --reference BASE HEAD CONTROL1..5 --adapted BASE HEAD CONTROL1..5
    python tools/regression/measurements.py calibrate --pool FILE

Only the items explained.json registers as "measurement". Data, counts, quality and behaviour stay
with classify.py's exact rules, which this file never relaxes.

Each side has one run of the previous version (base) and six of the pinned one: the evaluated run
(head) and five controls, each on its own machine. The rule was fixed before the first run that uses
it, on preserved runs of one version (docs/evidence/v0.8.0/regression-method-2.md):

  gap   how far base lies outside the six runs of the pinned version, as a ratio (logarithms), in
        units of the controls' own spread, log(max / min), never less than one rounding unit.
        0 when base is inside their range. Adverse: every one of the six is worse than base.

  both sides measure the metric:
    both adverse, both gaps > STRONG                    proven regression            blocks
    both adverse, both gaps > CLEAR                     measurable change, adverse   blocks
    one side adverse, gap > EXTREME                     measurable change, adverse   blocks
    both favourable > CLEAR, or one > EXTREME           measurable change, favourable
    base inside the range on both sides                 natural variation
    anything else                                       inconclusive
  one side only: gap > EXTREME is a measurable change; never "proven", nothing repeats it.
  Container readings (reference side only) are polled and can miss a peak: runs of one version have
  jumped by half (31 and 46 MB). There the change must also be more than SAMPLED_RATIO; else inconclusive.
  A run, a value or a condition missing                 inconclusive, evidence missing  blocks

A ratio, not a difference: when everything becomes slower the spread grows too, and a difference
measured in spreads would hide exactly that. One control that differs decides nothing by itself.
An adverse change passes only through an entry of explained.json "accepted_changes" with a decision
and an upper bound; it is then reported as an accepted change, never as natural variation.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
from math import exp, log
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTROLS = 5
CLEAR, STRONG, EXTREME = 0.5, 1.0, 3.0
SAMPLED_RATIO = 2.0
SHORT_STEP = 5.0  # seconds
NOT_SAMPLED = "step too short, not sampled on every run"
SIDES = ("reference", "adapted")

NATURAL, INCONCLUSIVE = "natural variation", "inconclusive"
MISSING = "inconclusive, evidence missing"
ADVERSE, FAVOURABLE = "measurable change, adverse", "measurable change, favourable"
PROVEN, ACCEPTED = "proven regression", "accepted change"
BLOCKS = {PROVEN, ADVERSE, MISSING}


def spec_of(key: tuple, specs: list[dict]) -> dict | None:
    area, metric, dimension = key
    for s in specs:
        if re.search(s.get("area", ""), area) and re.search(s["metric"], metric) \
                and re.search(s.get("dimension", ""), dimension or ""):
            return s
    return None


def side_stats(base: float, head: float, controls: list[float], unit: float, worse: str) -> dict:
    """The controls' distribution, and where base lies against the six runs of the pinned version."""
    med = statistics.median(controls)
    out = {"base": base, "head": head, "controls": controls, "min": min(controls), "max": max(controls),
           "median": med, "range": max(controls) - min(controls),
           "mad": statistics.median(abs(c - med) for c in controls), "stdev": statistics.stdev(controls)}
    b, h, cs = log(base + unit), log(head + unit), [log(c + unit) for c in controls]
    spread = max(max(cs) - min(cs), log((min(controls) + 2 * unit) / (min(controls) + unit)))
    six = [*cs, h]
    above, below = min(six) - b, b - max(six)  # every run of the pinned version above / below base
    gap = above / spread if above > 0 else -below / spread if below > 0 else 0.0
    gap = gap if worse == "higher" else -gap
    head_out = max(min(cs) - h, h - max(cs), 0.0) / spread
    return {**out, "gap": gap or 0.0, "head_outside_controls": head_out,
            "separation": exp(max(above, below, 0.0)), "separation_needed": exp(CLEAR * spread), "median_ratio": (med + unit) / (base + unit)}


def judge(sides: dict[str, dict | None], sampled: bool = False) -> str:
    """The class of one metric, from side_stats of each side that measures it."""
    gaps = [s["gap"] for s in sides.values() if s]
    if not gaps:
        return MISSING
    if sampled and max(s["separation"] for s in sides.values() if s) <= SAMPLED_RATIO:
        return NATURAL if all(g == 0 for g in gaps) else INCONCLUSIVE
    if len(gaps) == 2:
        if min(gaps) > STRONG:
            return PROVEN
        if min(gaps) > CLEAR:
            return ADVERSE
        if max(gaps) < -CLEAR:
            return FAVOURABLE
    if max(gaps) > EXTREME:
        return ADVERSE
    if min(gaps) < -EXTREME:
        return FAVOURABLE
    return NATURAL if all(g == 0 for g in gaps) else INCONCLUSIVE


def side_values(key: tuple, runs: list[dict], optional: bool) -> tuple[list[float] | None, str | None]:
    """(values of base, head and the controls, problem). None without a problem: not measured on this side."""
    got = [r.get(key) for r in runs]
    if all(not v for v in got):  # absent, or always zero: this side has no such thing (S3 has no local Parquet)
        return None, None
    if any(v is None for v in got):
        # Upstream's sampler of container readings polls about once a second and can miss a short step.
        # Only that is excused, run by run, by the step's own measured time.
        if optional and all(v is not None or short_step(key, x) for v, x in zip(got, runs, strict=True)):
            return None, NOT_SAMPLED
        return None, "missing on " + ", ".join(n for n, v in zip(names(len(runs)), got, strict=True) if v is None)
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < float("inf") for v in got):
        return None, "not a measurement (negative or not a number)"
    return [float(v) for v in got], None


def short_step(key: tuple, run: dict) -> bool:
    """Dimension "container:step": did the step take less than SHORT_STEP seconds on this run?"""
    seconds = run.get(("scale", "step_seconds", (key[2] or "").partition(":")[2]))
    return seconds is not None and seconds < SHORT_STEP


def names(n: int) -> list[str]:
    return ["base", "head", *(f"control {i}" for i in range(1, n - 1))]


def accepted(item: dict, entries: list[dict]) -> dict | None:
    """A registered change: only this metric, only adverse, and no run of the pinned version over its bound."""
    for e in entries:
        if re.search(e["item"], item["item"]) and e.get("decision") and e.get("max_ratio"):
            worst = [max(s["head"], *s["controls"]) / s["base"] for s in item["sides"].values() if s and s["base"]]
            if worst and max(worst) <= e["max_ratio"]:
                return e
    return None


def evaluate(runs: dict[str, list[dict]], specs: list[dict], accepted_changes: list[dict] = ()) -> dict:
    """runs: {side: [base, head, control 1..5]}, each {(area, metric, dimension): value}."""
    problems = [f"{side}: {len(r)} runs, {CONTROLS + 2} needed (base, head, {CONTROLS} controls)"
                for side, r in runs.items() if len(r) != CONTROLS + 2]
    problems += [f"{side}: no runs" for side in SIDES if side not in runs]
    items = []
    if not problems:
        for key in sorted({k for r in runs.values() for x in r for k in x}):
            spec = spec_of(key, specs)
            if spec is None:
                continue
            sides, notes = {}, []
            for side in SIDES:
                values, problem = side_values(key, runs[side], spec.get("sampled", False))
                sides[side] = side_stats(values[0], values[1], values[2:], spec["unit"], spec["worse"]) if values else None
                if problem:
                    notes.append((side, problem))
            item = {"item": " / ".join(k or "" for k in key), "worse": spec["worse"], "sides": sides,
                    "notes": [f"{s}: {p}" for s, p in notes]}
            if any(p != NOT_SAMPLED for _, p in notes):
                item["class"] = MISSING
            elif not any(sides.values()):
                if not notes:
                    continue  # zero on every run of both sides
                item["class"] = INCONCLUSIVE
            else:
                item["class"] = judge(sides, spec.get("sampled", False))
            if item["class"] in (PROVEN, ADVERSE):
                entry = accepted(item, list(accepted_changes))
                if entry:
                    item.update({"measured_class": item["class"], "class": ACCEPTED, "accepted_by": entry})
            items.append(item)
    if not items:
        problems.append("no measurement to judge")
    return {"schema": "pdr-regression-measurements/2", "method": 2,
            "thresholds": {"clear": CLEAR, "strong": STRONG, "extreme": EXTREME, "sampled_ratio": SAMPLED_RATIO,
                           "short_step_seconds": SHORT_STEP, "controls": CONTROLS},
            "problems": problems, "items": items,
            "blocking": [i["item"] for i in items if i["class"] in BLOCKS],
            "passed": not problems and not any(i["class"] in BLOCKS for i in items)}


def fmt(v: float) -> str:
    return f"{v:.4g}" if abs(v) < 1000 else f"{v:.0f}"


def markdown(r: dict) -> str:
    count = {c: sum(i["class"] == c for i in r["items"])
             for c in (PROVEN, ADVERSE, MISSING, ACCEPTED, INCONCLUSIVE, FAVOURABLE, NATURAL)}
    t = r["thresholds"]
    lines = ["# Measurements between versions (regression method 2, D-113)", "",
             f"Result: **{'NOTHING BLOCKS' if r['passed'] else 'BLOCKED'}**. " + ", ".join(f"{n} {c}" for c, n in count.items()) + ".", "",
             (f"Per side: one run of the previous version, the evaluated run and {t['controls']} controls of the pinned one. Gap: distance of the "
             f"previous version outside those six, in spreads of the controls; clear {t['clear']}, strong {t['strong']}, extreme {t['extreme']}. "
             "Positive is worse. Inconclusive does not block and is not a pass: these runs cannot tell the version from chance."), ""]
    lines += [f"- Problem: {p}" for p in r["problems"]]
    lines += [f"- Condition that differs between machines: {w}" for w in r.get("warnings", [])]
    for cls in (PROVEN, ADVERSE, MISSING, ACCEPTED, INCONCLUSIVE, FAVOURABLE, NATURAL):
        rows = [i for i in r["items"] if i["class"] == cls]
        if not rows:
            continue
        lines += ["", f"## {cls[0].upper() + cls[1:]} ({len(rows)})", "",
                  "| Item | Side | Previous | Evaluated | Controls: min, median, max | MAD | Median ratio | Gap | Smallest separation seen |",
                  "|---|---|---:|---:|---|---:|---:|---:|---:|"]
        for i in rows:
            for side, s in i["sides"].items():
                if s:
                    lines.append(f"| `{i['item']}` | {side} | {fmt(s['base'])} | {fmt(s['head'])} | {fmt(s['min'])}, {fmt(s['median'])}, "
                                 f"{fmt(s['max'])} | {fmt(s['mad'])} | {s['median_ratio']:.3f} | {s['gap']:.2f} | "
                                 f"{(s['separation_needed'] - 1) * 100:.1f}% |")
            for n in i["notes"]:
                lines.append(f"| `{i['item']}` | {n} | | | | | | | |")
            if i.get("accepted_by"):
                lines.append(f"| `{i['item']}` | accepted by {i['accepted_by']['decision']}, up to {i['accepted_by']['max_ratio']} | | | | | | | |")
    return "\n".join(lines) + "\n"


# --- what the rule does on runs of one version ---------------------------------------------------

def load_pool(path: Path) -> list[dict]:
    doc = json.loads(path.read_text())
    return [{**r, "values": {tuple(k): v for k, v in zip(doc["metrics"], r["values"], strict=True) if v is not None}}
            for r in doc["runs"]]


def draw(pool: list[dict], rng: random.Random, version: str) -> dict[str, list[dict]]:
    """Seven different runs of one version per side: the first one plays the previous version."""
    return {side: [r["values"] for r in rng.sample([p for p in pool if p["side"] == side and p["version"] == version],
                                                   CONTROLS + 2)] for side in SIDES}


def worsen(runs: dict, match: str, factor: float, specs: list[dict], sides=SIDES) -> dict:
    """The same runs with a regression of the pinned version: its six runs worse by the factor."""
    def change(k, v):
        if not re.search(match, " / ".join(x or "" for x in k)):
            return v
        return v / factor if spec_of(k, specs)["worse"] == "lower" else v * factor
    return {s: [r[0], *({k: change(k, v) for k, v in x.items()} for x in r[1:])] if s in sides else r for s, r in runs.items()}


def calibrate(pool: list[dict], specs: list[dict], version: str, draws: int = 400, seed: int = 113) -> dict:
    rng = random.Random(seed)
    sets = [draw(pool, rng, version) for _ in range(draws)]
    clean = [evaluate(s, specs) for s in sets]
    out = {"version": version, "draws": draws, "blocked": sum(not r["passed"] for r in clean) / draws,
           "proven": sum(any(i["class"] == PROVEN for i in r["items"]) for r in clean) / draws,
           "mean_items": {c: round(statistics.mean(sum(i["class"] == c for i in r["items"]) for r in clean), 2)
                          for c in (NATURAL, INCONCLUSIVE, FAVOURABLE, ADVERSE, PROVEN, MISSING)}}
    found = {}
    for metric in ("scale / total_seconds / $", "performance / dbt_build_seconds", "scale / step_seconds / dbt_build",
                   "cdc / cdc_p95_latency_seconds / $", "scale / step_peak_rss_mb / dbt_build",
                   "scale / step_min_available_mb / dbt_build", "scale / disk_mb / lakehouse_parquet"):
        keep = [x for x in specs if any(spec_of(k, [x]) for k in sets[0]["reference"][0] if re.search(metric, " / ".join(k)))]
        found[metric.rstrip("$ /")] = {}
        for factor in (1.01, 1.02, 1.05, 1.1, 1.2, 1.5, 2, 3, 5):
            hit = 0
            for s in sets[:200]:
                one = {side: [{k: v for k, v in r.items() if re.search(metric, " / ".join(k))} for r in rs] for side, rs in s.items()}
                hit += any(i["class"] in (PROVEN, ADVERSE) for i in evaluate(worsen(one, metric, factor, keep), keep)["items"])
            found[metric.rstrip("$ /")][str(factor)] = hit / len(sets[:200])
    return {**out, "detected": found}


# --- command line --------------------------------------------------------------------------------

def measurement_specs(explained: dict) -> list[dict]:
    return [e for e in explained["quality_metrics"] if e["kind"] == "measurement"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    j = sub.add_parser("judge")
    for side in SIDES:
        j.add_argument(f"--{side}", type=Path, nargs="+", required=True, metavar="DIR")
    j.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("calibrate")
    c.add_argument("--pool", type=Path, required=True)
    c.add_argument("--version", default="v3.10.0")
    c.add_argument("--draws", type=int, default=400)
    args = ap.parse_args(argv)
    explained = json.loads((HERE / "explained.json").read_text())
    specs = measurement_specs(explained)
    if args.cmd == "calibrate":
        print(json.dumps(calibrate(load_pool(args.pool), specs, args.version, args.draws), indent=1))
        return 0
    sys.path.insert(0, str(HERE.parents[1]))
    from tools.regression import classify, conditions
    dirs = {side: getattr(args, side) for side in SIDES}
    values = {side: [classify.quality_metrics(d) or {} for d in ds] for side, ds in dirs.items()}
    r = evaluate(values, specs, explained.get("accepted_changes", []))
    checked = conditions.check(dirs)
    # A control with other data measures something else.
    for side, ds in dirs.items():
        want = classify.exact_section(ds[1]) if len(ds) > 1 else None
        for d in ds[2:]:
            if not want or classify.exact_section(d) != want:
                checked["problems"].append(f"{d.name}: not the evaluated run's data")
    r["problems"] += checked["problems"]
    r["warnings"], r["conditions"] = checked["warnings"], checked["runs"]
    r["passed"] = r["passed"] and not r["problems"]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "measurements.json").write_text(json.dumps(r, indent=1) + "\n")
    (args.out / "measurements.md").write_text(markdown(r))
    print(markdown(r))
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
