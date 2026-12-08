#!/usr/bin/env python3
"""Cross-version regression report: the previous upstream pipeline against the pinned one, on the
same data, on one platform side (0.5-05, D-48; docs/13-upstream-v3.6.0-impact.md §6).

    python tools/regression/classify.py --base DIR --head DIR --control DIR \\
        [--head-other DIR] --side reference|adapted --out DIR

Every DIR is one run of tools/equivalence/run.py --suite scale plus snapshot.py export: --base the
previous pipeline on the pinned harness (overlay.py), --head the pinned release, --control a
second run of the pinned release on the reference side (upstream's run-to-run variation), and
--head-other the pinned release on the other side (condition (b) of the identity class).

Classes, decided before any run:
  E  identity (expected): the changed identity models and the relations that depend on them.
     Accepted only if (a) the relation is in the class, (b) the pinned release gives the same
     result on both sides there, (c) every run reproduces upstream's published 1x identity
     figures (published.json). A divergence from (c) is to be investigated, never accepted.
  T  no output change expected (terminology check, SQL on FHIR views): must be identical.
  Q  quality metadata: listed, each matched by a written explanation in explained.json.
  R  everything else: must be identical, except a difference that the control shows to be
     upstream's run-to-run variation in the same relation and columns.
Before any of it: all runs must have the same data, exactly (the fingerprint's "exact" section:
the initial dataset, the change batch's parameters, the legacy tables after the batch).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
_spec = importlib.util.spec_from_file_location("eq_compare", ROOT / "tools" / "equivalence" / "compare.py")
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)

# dbt lineage at upstream v3.6.0 (docs/13-upstream-v3.6.0-impact.md §6)
IDENTITY = {
    "identity_matches_splink", "identity_pbm_duplicates_splink", "identity_people", "member_xref",
    "pbm_duplicate_pairs", "identity_eval_metrics", "identity_pr_curve",
    "identity_matches_deterministic", "identity_review_queue", "identity_review_audit",
    "identity_match_quality", "identity_dedupe_quality", "pbm_persons", "fct_pbm_claims",
    "fhir_patient", "vd_legacy__patient_demographics", "fhir_view_parity",
}
UNCHANGED_OUTPUT = re.compile(r"^(terminology_code_check|vd_.+)$")
QUALITY = {"quality_runs", "quality_history", "_quality_metrics"}
QUALITY_REPORTS = re.compile(r"^(quality_snapshot\.json|quality_check\.json|scale/check\.json)$")


def relation(item: str) -> str:
    """'gold.member_xref' or 'member_xref' -> 'member_xref'."""
    return item.split(".")[-1]


def klass(rel: str) -> str:
    if rel in IDENTITY:
        return "E"
    if UNCHANGED_OUTPUT.match(rel):
        return "T"
    if rel in QUALITY:
        return "Q"
    return "R"


def identity_figures(run: Path) -> dict | None:
    """Upstream's published 1x figures, measured from a run's gold export."""
    try:
        import duckdb
    except ImportError:
        return None
    m, d = run / "gold" / "identity_match_quality.parquet", run / "gold" / "identity_dedupe_quality.parquet"
    if not (m.is_file() and d.is_file()):
        return None
    con = duckdb.connect()
    lk = con.execute(f"select recall, linked_wrong, in_review from read_parquet('{m}') "
                     "where method = 'splink' and scope = 'all'").fetchone()
    dd = con.execute(f"select recall, precision from read_parquet('{d}') where method = 'splink'").fetchone()
    if lk is None or dd is None:
        return None
    return {"linkage_recall": float(lk[0]), "linkage_wrong_links": int(lk[1]), "linkage_review_queue": int(lk[2]),
            "dedupe_recall": float(dd[0]), "dedupe_precision": float(dd[1])}


def figures_check(runs: dict[str, Path], versions: dict[str, str], published: dict) -> list[dict]:
    out = []
    for name, run in runs.items():
        want = published["figures"].get(versions[name])
        got = identity_figures(run)
        if want is None:
            out.append({"run": name, "version": versions[name], "status": "no published figures"})
            continue
        if got is None:
            out.append({"run": name, "version": versions[name], "status": "investigate",
                        "detail": "identity quality relations not exported"})
            continue
        diff = {k: {"published": want[k], "measured": got[k]} for k in got
                if (round(got[k], 4) if isinstance(got[k], float) else got[k]) != want[k]}
        out.append({"run": name, "version": versions[name], "status": "investigate" if diff else "reproduced",
                    "measured": got, "differences": diff})
    return out


def exact_section(run: Path) -> dict:
    return (C.load_json(run / "fingerprint.json") or {}).get("exact") or {}


def classify(base: Path, head: Path, control: Path, head_other: Path | None, side: str,
             versions: dict[str, str]) -> dict:
    config = json.loads((ROOT / "tools" / "equivalence" / "volatile.json").read_text())
    explained = json.loads((HERE / "explained.json").read_text())["explained"]
    published = json.loads((HERE / "published.json").read_text())

    runs = {"base": base, "head": head, "control": control, **({"head_other": head_other} if head_other else {})}
    exact = {n: exact_section(r) for n, r in runs.items()}
    ref_exact = exact["head"]
    same_data = bool(ref_exact) and all(e == ref_exact for e in exact.values())
    data_diffs = sorted({k for e in exact.values() for k in set(e) | set(ref_exact) if e.get(k) != ref_exact.get(k)})

    pair = C.compare_pair(base, head, config)
    ctl = C.compare_pair(head, control, config)
    other = C.compare_pair(head, head_other, config) if head_other else None

    items = []

    def varies_in_control(rel_key: str, columns: list[str] | None) -> bool:
        t = ctl["gold"]["tables"].get(rel_key)
        if not t or t["equal"]:
            return False
        return columns is not None and set(columns) <= set(t.get("differing_columns") or [])

    for key, t in pair["gold"]["tables"].items():
        if t["equal"]:
            continue
        rel, cols = relation(key), t.get("differing_columns")
        k = klass(rel)
        item = {"section": "gold", "item": key, "class": k, "differing_columns": cols,
                "missing_in": t.get("missing_in")}
        if k == "E":
            same_both_sides = other is None or other["gold"]["tables"].get(key, {}).get("equal", False) or \
                varies_in_control(key, (other["gold"]["tables"].get(key) or {}).get("differing_columns"))
            item["verdict"] = "expected" if same_both_sides else "regression"
            item["condition_b"] = "same on both sides" if same_both_sides else "the two sides differ"
        elif k == "T":
            item["verdict"] = "regression"
        elif k == "Q":
            why = next((r for pat, r in explained.items() if re.search(pat, f"gold {rel}")), None)
            item["verdict"], item["explanation"] = ("explained", why) if why else ("unexplained", None)
        else:
            if varies_in_control(key, cols):
                item["verdict"] = "run-to-run variation"
            else:
                why = next((r for pat, r in explained.items() if re.search(pat, f"gold {rel}")), None)
                item["verdict"], item["explanation"] = ("explained", why) if why else ("regression", None)
        items.append(item)

    for name in pair["counts"]["differences"]:
        rel = relation(name)
        k = klass(rel)
        verdict = "expected" if k == "E" else None
        if verdict is None:
            if name in ctl["counts"]["differences"]:
                verdict = "run-to-run variation"
            else:
                why = next((r for pat, r in explained.items() if re.search(pat, f"count {name}")), None)
                verdict = "explained" if why else ("unexplained" if k == "Q" else "regression")
        items.append({"section": "counts", "item": name, "class": k, "verdict": verdict})

    ctl_paths = {f"{r} {p}" for r, x in ctl["reports"]["reports"].items() for p in (x.get("difference_paths") or [])}
    for rep, x in pair["reports"]["reports"].items():
        paths = x.get("difference_paths") or ([] if x["equal"] else ["(missing)"])
        for p in paths:
            key = C.normalized(f"{rep} {p}")
            k = "Q" if QUALITY_REPORTS.match(rep) else ("E" if re.search(r"identity|linkage|dedupe|splink|match_", p) else "R")
            why = next((r for pat, r in explained.items() if re.search(pat, f"report {key}")), None)
            if f"{rep} {p}" in ctl_paths:
                verdict = "run-to-run variation"
            elif why:
                verdict = "explained"
            else:
                verdict = {"Q": "unexplained", "E": "expected", "R": "regression"}[k]
            items.append({"section": "reports", "item": key, "class": k, "verdict": verdict, "explanation": why})

    figures = figures_check({n: r for n, r in runs.items() if n != "control"} | {"control": control},
                            versions, published)
    failing = [i for i in items if i["verdict"] in ("regression", "unexplained")]
    investigate = [f for f in figures if f["status"] == "investigate"]
    steps_ok = pair["steps"]["equal"] and ctl["steps"]["equal"] and not pair["steps"].get("failed")
    return {"side": side, "versions": versions, "same_data": same_data, "data_differences": data_diffs,
            "items": items, "identity_figures": figures,
            "steps": {"base": pair["steps"], "control": ctl["steps"]},
            "regressions": [i["item"] for i in failing], "investigate": [f["run"] for f in investigate],
            "passed": same_data and not failing and not investigate and steps_ok}


def markdown(r: dict) -> str:
    v = r["versions"]
    lines = [f"# Regression report ({r['side']} side): {v['base']} pipeline against {v['head']}", "",
             f"Result: **{'NO REGRESSION' if r['passed'] else 'NOT SHOWN FREE OF REGRESSION'}** (measured).", "",
             "Same data on every run (initial dataset, change batch parameters, legacy tables after the batch): "
             + ("**yes**." if r["same_data"] else "**NO**: " + ", ".join(r["data_differences"][:20])), "",
             "## Upstream's published identity figures (1x, seed 42, original names)", "",
             "| Run | Version | Status | Differences |", "|---|---|---|---|"]
    for f in r["identity_figures"]:
        lines.append(f"| {f['run']} | {f['version']} | {f['status']} | "
                     f"{json.dumps(f.get('differences') or f.get('detail') or '-')} |")
    for title, cls in (("E: identity, expected", "E"), ("T: no output change expected", "T"),
                       ("Q: quality metadata", "Q"), ("R: everything else", "R")):
        rows = [i for i in r["items"] if i["class"] == cls]
        lines += ["", f"## {title} ({len(rows)})", ""]
        if not rows:
            lines.append("No difference.")
            continue
        lines += ["| Section | Item | Verdict | Detail |", "|---|---|---|---|"]
        for i in rows:
            detail = i.get("explanation") or i.get("condition_b") or ", ".join(i.get("differing_columns") or []) \
                or i.get("missing_in") or ""
            lines.append(f"| {i['section']} | `{i['item']}` | {i['verdict']} | {detail} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for a in ("base", "head", "control"):
        ap.add_argument(f"--{a}", type=Path, required=True)
    ap.add_argument("--head-other", type=Path)
    ap.add_argument("--side", choices=["reference", "adapted"], required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    lock = json.loads((ROOT / "upstream.lock").read_text())
    head_v, base_v = lock["pinned"]["version"], lock["previous_pins"][0]["version"]
    versions = {"base": base_v, "head": head_v, "control": head_v, "head_other": head_v}
    r = classify(args.base, args.head, args.control, args.head_other, args.side, versions)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "regression.json").write_text(json.dumps(r, indent=2, default=str) + "\n")
    (args.out / "regression.md").write_text(markdown(r))
    print(markdown(r))
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
