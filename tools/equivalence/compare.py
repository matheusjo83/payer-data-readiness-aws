#!/usr/bin/env python3
"""Equivalence report of a reference and an adapted run (0.3-09, design §4).

Compared, in order (nothing else is compared if the datasets differ):
  1. dataset fingerprint (snapshot.py fingerprint): must be identical;
  2. step outcomes (run.py steps.json): exit code of every step;
  3. dbt results (data/dbt_run_results.json): status and failure count per node;
  4. every gold relation: columns, then EXCEPT ALL in both directions; for a relation that
     differs, the columns whose values differ (multiset per column) are listed;
  5. row counts of every lakehouse relation;
  6. upstream's reports (quality snapshot, API, security, prior authorization, CDC
     reconciliation, slot drill, conformance, validation): every JSON leaf, except values that
     are timings, resources or run identity (VOLATILE_KEYS, reported as excluded).

Exclusions are explicit: tools/equivalence/volatile.json lists, per gold relation, columns known
to differ between any two runs (load timestamps, run ids) with the reason; they are reported.

Exact items (D-48): in the scale suite the fingerprint's "exact" section (the initial dataset's
fingerprint upstream records, the change batch's parameters, and the legacy tables after the
batch was applied) must be identical between reference and adapted and between reference and
every control; such a difference is never accepted as run-to-run variation. Upstream's
run-to-run variation is read from tools/equivalence/upstream_variation/<pinned version>.json:
a catalogue measured on one upstream version never applies to another.

    python tools/equivalence/compare.py --reference DIR --adapted DIR --out DIR
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from tools.equivalence.canonical import canonical

EXACT = "exact "  # fingerprint items that may never differ (D-48)
# Keys of report values that measure time, resources or the run itself, not the data.
VOLATILE_KEYS = re.compile(
    r"(^|_)(seconds|secs|elapsed|duration|time|timestamp|ts|ms|started|finished|generated|created|updated"
    r"|run_id|run_started_at|invocation_id|at|date|mb|bytes|memory|cpu|rss|pid|host|hostname|port|url"
    r"|branch|commit|sha|ci_event|ci_run|thread_id|adapter_response|execution_time|compiled_code)$", re.IGNORECASE)


def load_json(path: Path):
    return json.loads(path.read_text()) if path.is_file() else None


def keyed(value):
    """Upstream's metric lists ({area, metric, dimension, value} items) keyed by name, so a value is
    judged by its metric's name (timings, sizes) and matched across runs whatever its position."""
    if isinstance(value, list) and value and all(isinstance(v, dict) and {"metric", "value"} <= set(v) for v in value):
        return {f"{v.get('area', '')}.{v['metric']}.{v.get('dimension') or '-'}": keyed(v) for v in value}
    if isinstance(value, dict):
        return {k: keyed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [keyed(v) for v in value]
    return value


def flatten(value, prefix=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from flatten(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, value


def volatile(path: str) -> bool:
    return any(VOLATILE_KEYS.search(part) for part in re.split(r"[.\[\]]+", path) if part and not part.isdigit())


def compare_steps(ref, ada, known: dict):
    """Equal when every step has the same exit code on both sides and any failure is a listed
    environment failure (volatile.json: same on both sides, cause outside the adapters)."""
    # Outcome, not the raw code: make exits 2 on a failed recipe, pdr-step 1 (its contract; the
    # upstream code is kept in the step's result JSON).
    def outcome(doc):
        out, seen = {}, {}
        for s in (doc or {}).get("steps", []):
            seen[s["step"]] = seen.get(s["step"], 0) + 1
            key = s["step"] if seen[s["step"]] == 1 else f"{s['step']}#{seen[s['step']]}"
            out[key] = None if s["exit"] is None else int(s["exit"] != 0)
        return out
    r, a = outcome(ref), outcome(ada)
    order = list(r) + [s for s in a if s not in r]
    diffs = [{"step": s, "reference": r.get(s), "adapted": a.get(s)} for s in order if r.get(s) != a.get(s)]
    failed = [f"{s} (reference)" for s in order if r.get(s) not in (0, None)] + \
             [f"{s} (adapted)" for s in order if a.get(s) not in (0, None)]
    both = [s for s in order if r.get(s) not in (0, None) and r.get(s) == a.get(s)]
    unexplained = [s for s in both if s not in known]
    return {"equal": bool(r) and not diffs and not unexplained, "differences": diffs, "failed": failed,
            "failed_on_both_sides_known": {s: known[s] for s in both if s in known},
            "failed_on_both_sides_unexplained": unexplained}


def compare_dbt(ref, ada):
    def nodes(doc):
        return {n["unique_id"]: (n.get("status"), n.get("failures")) for n in (doc or {}).get("results", [])}
    if ref is None and ada is None:
        return {"equal": True, "nodes": 0, "differences": [], "difference_count": 0,
                "note": "no dbt results file on either side (the scale suite keeps its own)"}
    r, a = nodes(ref), nodes(ada)
    diffs = [{"node": k, "reference": r.get(k), "adapted": a.get(k)} for k in sorted(set(r) | set(a)) if r.get(k) != a.get(k)]
    return {"equal": bool(r) and not diffs, "nodes": len(r), "differences": diffs[:200], "difference_count": len(diffs)}


def compare_gold(ref_dir: Path, ada_dir: Path, excluded: dict, rows: dict | None = None):
    """rows: {relation: {"where": SQL predicate, "reason": ...}} from volatile.json: rows a
    declared platform difference removes; the remaining rows are compared exactly and the number
    removed on each side is reported (and checked against the row counts)."""
    import duckdb

    rows = rows or {}

    con = duckdb.connect()
    names = sorted({p.stem for p in ref_dir.glob("*.parquet")} | {p.stem for p in ada_dir.glob("*.parquet")})
    out, all_equal = {}, bool(names)
    for name in names:
        rp, ap = ref_dir / f"{name}.parquet", ada_dir / f"{name}.parquet"
        if not (rp.is_file() and ap.is_file()):
            out[name] = {"equal": False, "missing_in": "reference" if not rp.is_file() else "adapted"}
            all_equal = False
            continue
        rcols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM '{rp}'").fetchall()]
        acols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM '{ap}'").fetchall()]
        if rcols != acols:
            out[name] = {"equal": False, "columns": {"reference": rcols, "adapted": acols}}
            all_equal = False
            continue
        skip = [c for c in excluded.get(name, {}) if c in rcols]
        cols = ", ".join(f'"{c}"' for c in rcols if c not in skip) or "1"
        rule = rows.get(name)
        keep = f" WHERE NOT ({rule['where']})" if rule else ""
        rsrc, asrc = f"(SELECT * FROM '{rp}'{keep})", f"(SELECT * FROM '{ap}'{keep})"
        n = con.execute(f"SELECT count(*) FROM '{rp}'").fetchall()[0][0], con.execute(f"SELECT count(*) FROM '{ap}'").fetchall()[0][0]
        only_ref = con.execute(f"SELECT count(*) FROM (SELECT {cols} FROM {rsrc} EXCEPT ALL SELECT {cols} FROM {asrc})").fetchall()[0][0]
        only_ada = con.execute(f"SELECT count(*) FROM (SELECT {cols} FROM {asrc} EXCEPT ALL SELECT {cols} FROM {rsrc})").fetchall()[0][0]
        entry = {"equal": only_ref == 0 and only_ada == 0, "rows": {"reference": n[0], "adapted": n[1]},
                 "only_in_reference": only_ref, "only_in_adapted": only_ada}
        if skip:
            entry["excluded_columns"] = skip
        if rule:
            kept = (con.execute(f"SELECT count(*) FROM {rsrc}").fetchall()[0][0],
                    con.execute(f"SELECT count(*) FROM {asrc}").fetchall()[0][0])
            entry["excluded_rows"] = {"reference": n[0] - kept[0], "adapted": n[1] - kept[1]}
        if not entry["equal"]:
            entry["differing_columns"] = [c for c in rcols if c not in skip and con.execute(
                f'SELECT (SELECT count(*) FROM (SELECT "{c}" FROM {rsrc} EXCEPT ALL SELECT "{c}" FROM {asrc})) + '
                f'(SELECT count(*) FROM (SELECT "{c}" FROM {asrc} EXCEPT ALL SELECT "{c}" FROM {rsrc}))').fetchall()[0][0]]
            all_equal = False
        out[name] = entry
    return {"equal": all_equal, "relations": len(names), "tables": out}


def compare_counts(ref, ada, ignore: list[str], explained: dict | None = None):
    """explained: {relation: rows the declared row exclusions removed, reference minus adapted};
    a count difference of exactly that size is explained, any other is a difference."""
    r, a, explained = ref or {}, ada or {}, explained or {}
    diffs, accepted = {}, {}
    for k in sorted(set(r) | set(a)):
        if r.get(k) == a.get(k) or k in ignore:
            continue
        delta = r[k] - a[k] if isinstance(r.get(k), int) and isinstance(a.get(k), int) else None
        if k in explained and delta == explained[k]:
            accepted[k] = {"reference": r.get(k), "adapted": a.get(k), "excluded_rows": delta}
        else:
            diffs[k] = {"reference": r.get(k), "adapted": a.get(k)}
    return {"equal": bool(r) and not diffs, "relations": len(r), "differences": diffs,
            "explained_by_excluded_rows": accepted, "ignored": [k for k in ignore if r.get(k) != a.get(k)]}


def compare_reports(ref_dir: Path, ada_dir: Path, declared: dict | None = None, *, method: int = 1):
    """declared: {regex on "<report> <path>": reason} from volatile.json, excluded and reported. A
    reason may instead be {"values": regex, "reason": text}: then the difference is declared only if
    both sides' values match the regex in full (a label whose wording is fixed and one number is not)."""
    declared = {re.compile(k): v for k, v in (declared or {}).items()}

    def declared_reason(path: str, ref, ada):
        for rx, why in declared.items():
            if not rx.search(path):
                continue
            if isinstance(why, dict):
                vx = re.compile(why["values"])
                if all(isinstance(v, str) and vx.fullmatch(v) for v in (ref, ada)):
                    return why["reason"]
                continue
            return why
        return None

    out, all_equal = {}, True
    names = sorted({p.relative_to(ref_dir).as_posix() for p in ref_dir.rglob("*.json")} |
                   {p.relative_to(ada_dir).as_posix() for p in ada_dir.rglob("*.json")})
    for rel in names:
        if rel.endswith("dbt_run_results.json"):
            continue  # compared node by node above
        r, a = load_json(ref_dir / rel), load_json(ada_dir / rel)
        if r is None or a is None:
            out[rel] = {"equal": False, "missing_in": "reference" if r is None else "adapted"}
            all_equal = False
            continue
        if method >= 2:
            r, a = canonical(rel, r), canonical(rel, a)
        rf, af = dict(flatten(keyed(r))), dict(flatten(keyed(a)))
        keys = sorted(set(rf) | set(af))
        excluded = [k for k in keys if volatile(k)]
        diffs, declared_hits = [], {}
        for k in keys:
            if volatile(k) or rf.get(k) == af.get(k):
                continue
            reason = declared_reason(f"{rel} {k}", rf.get(k), af.get(k))
            if reason:
                declared_hits[k] = reason
            else:
                diffs.append({"path": k, "reference": rf.get(k), "adapted": af.get(k)})
        out[rel] = {"equal": not diffs, "values": len(keys), "excluded_values": len(excluded),
                    "differences": diffs[:100], "difference_count": len(diffs),
                    "difference_paths": [d["path"] for d in diffs], "declared_differences": declared_hits}
        all_equal = all_equal and not diffs
    return {"equal": all_equal and bool(names), "reports": out}


BASIS = {
    "ci-matched": "Data basis: upstream CDC and FHIR publication at 1x, with identical simulator "
                  "parameters and legacy table fingerprints before and after the batch.",
    "scale": "Data basis: upstream's scale benchmark at 1x with its repeatable change batch (seed and as-of); "
             "the same initial dataset and the same applied batch on every side, checked exactly (D-48).",
    "ci": "Data basis: upstream's CI sequence, whose `make changes` and `cdc-check` simulate changes unseeded "
          "on the wall clock. A CI test of the adapters: differences are judged against upstream's run-to-run "
          "variation; **not evidence of exact equivalence** (D-48).",
}


def method_lines(report: dict) -> list[str]:
    if report.get("method", 1) < 2:
        return []
    seeded = " The changes of this suite used one recorded seed, and changed the same rows on every side." if report.get("suite") == "ci" else ""
    if report["method_errors"]:
        return [f"**Method {report['method']}: its conditions were NOT met, so this case fails.**", "", *(f"- {e}" for e in report["method_errors"]), ""]
    text = f"Method {report['method']} (tools/equivalence/method.json): every side used the same Synthea files, and its own generation passed its check."
    return [text + seeded, ""]


def markdown(report: dict) -> str:
    v = report["verdict"]
    has_control = report.get("control") is not None
    lines = [f"# Equivalence report: {report['label']}", "",
             f"Result: **{'EQUIVALENT' if report['equivalent'] else 'NOT SHOWN EQUIVALENT'}** (measured). "
             + ("A difference counts against the adapted run only if it does not also occur between two runs "
                "of upstream itself (the control, pooled with the other controls of the same workflow run: "
                + str(report.get("pooled_controls", 0)) + " more, and upstream_variation.json from earlier runs)." if has_control else "No control run: every difference counts."), "",
             BASIS.get(report.get("suite"), ""), "",
             *method_lines(report),
             "| Check | Reference vs adapted | Also between two upstream runs | Unexplained |", "|---|---|---|---|"]
    st = report["steps"]
    lines.append(f"| Step outcomes | {'same' if st['equal'] else 'DIFFERENT'} | | "
                 f"{', '.join(st['failed_on_both_sides_unexplained'] + [d['step'] for d in st['differences']]) or '-'} |")
    db = report["dbt"]
    lines.append(f"| dbt results ({db['nodes']} nodes) | {db['difference_count']} differ | | "
                 f"{db['difference_count'] or '-'} |")
    for key, title in (("fingerprint", "Dataset fingerprint (files, legacy tables)"), ("gold", "Gold relations, EXCEPT ALL"),
                       ("counts", "Row counts, every relation"), ("reports", "Values in upstream's reports")):
        x = v[key]
        lines.append(f"| {title} | {x['differ']} differ | {x['also_between_upstream_runs'] if has_control else 'n/a'} | "
                     f"{', '.join(x['unexplained'][:12]) + (' ...' if len(x['unexplained']) > 12 else '') or '-'} |")
    if v.get("matched_control_steps") is False:
        lines += ["", "**The matched upstream repeat control failed its workload checks.**"]
    if report.get("functional_passed") is not None:
        lines += ["", (f"Functional CI verdict: **{'PASS' if report['functional_passed'] else 'FAIL'}**. "
                   "The unseeded suite's data comparison is diagnostic.")]
    exact = v.get("exact_data") or {}
    if report.get("suite") == "scale" or exact.get("adapted") or exact.get("controls"):
        lines += ["", "## Same data, exactly (D-48)", "",
                  "Initial dataset (upstream's `dataset.fingerprint`), change batch parameters and the legacy "
                  "tables after the batch was applied: "
                  + ("**identical on every side**." if not exact.get("adapted") and not exact.get("controls") else
                     "**DIFFERENT**: " + ", ".join(exact.get("adapted", []) + [f"control: {x}" for x in exact.get("controls", [])])
                     + ". Never accepted as run-to-run variation.")]
    known = st.get("failed_on_both_sides_known") or {}
    if known:
        lines += ["", "## Steps that fail on both sides for a listed environment reason", ""]
        lines += [f"- **{k}**: {r}" for k, r in known.items()]
    bad = {k: t for k, t in report["gold"]["tables"].items() if not t["equal"]}
    if bad:
        ctl = (report.get("control") or {}).get("gold", {}).get("tables", {})
        lines += ["", "## Gold relations that differ", "",
                  "| Relation | Rows (ref / adapted) | Only in ref / adapted | Columns that differ | Varies between upstream runs |",
                  "|---|---|---|---|---|"]
        for k, t in bad.items():
            rows = t.get("rows", {})
            c = ctl.get(k)
            lines.append(f"| {k} | {rows.get('reference')} / {rows.get('adapted')} | {t.get('only_in_reference')} / "
                         f"{t.get('only_in_adapted')} | {', '.join(t.get('differing_columns', [])) or t.get('missing_in', 'schema')} | "
                         f"{'n/a' if not has_control else ('yes: ' + ', '.join(c.get('differing_columns', [])) if c and not c['equal'] else 'no')} |")
    excluded = {k: t["excluded_columns"] for k, t in report["gold"]["tables"].items() if t.get("excluded_columns")}
    if excluded:
        lines += ["", "## Excluded columns (tools/equivalence/volatile.json)", ""]
        lines += [f"- {k}: {', '.join(c)}" for k, c in excluded.items()]
    rows_out = {k: t["excluded_rows"] for k, t in report["gold"]["tables"].items() if t.get("excluded_rows")}
    if rows_out:
        lines += ["", "## Excluded rows: declared platform differences (tools/equivalence/volatile.json)", ""]
        lines += [f"- {k}: {x['reference']} (reference) / {x['adapted']} (adapted) rows excluded; the rest compared exactly"
                  for k, x in rows_out.items()]
        lines += [f"- row count {k}: {x['reference']} / {x['adapted']}, a difference of exactly the excluded rows"
                  for k, x in report["counts"].get("explained_by_excluded_rows", {}).items()]
    earlier = {f"{sec}: {item}": runs for sec in ("fingerprint", "gold", "counts", "reports")
               for item, runs in v[sec].get("accepted_from_earlier_runs", {}).items()}
    if earlier:
        lines += ["", "## Accepted because they differed between two upstream runs in earlier workflow runs", "",
                  "(tools/equivalence/upstream_variation.json; not seen in this run's controls)", ""]
        lines += [f"- {k} (runs {', '.join(r)})" for k, r in earlier.items()]
    declared = {f"{rel} {k}": why for rel, r in report["reports"]["reports"].items()
                for k, why in (r.get("declared_differences") or {}).items()}
    if declared:
        lines += ["", "## Declared report differences (tools/equivalence/volatile.json)", ""]
        lines += [f"- `{k}`: {why}" for k, why in declared.items()]
    unexplained_reports = [x for x in v["reports"]["unexplained"]]
    if unexplained_reports:
        lines += ["", "## Report values that differ and do not vary between upstream runs", ""]
        lines += [f"- `{x}`" for x in unexplained_reports[:40]]
    return "\n".join(lines) + "\n"


def fingerprint_diff(ref: dict, ada: dict) -> dict:
    def flat(doc):
        out = {f"file {k}": v for k, v in (doc.get("files") or {}).items()}
        tables = doc.get("legacy_tables")
        out.update({f"legacy {k}": v for k, v in tables.items()} if isinstance(tables, dict) else {"legacy": tables})
        out.update({f"{EXACT}{k}": v for k, v in (doc.get("exact") or {}).items()})
        return out
    r, a = flat(ref), flat(ada)
    differ = sorted(k for k in set(r) | set(a) if r.get(k) != a.get(k))
    if not differ and ref.get("digest") != ada.get("digest"):
        differ = ["digest"]  # no item detail in one of them: the whole dataset counts as different
    return {"equal": bool(ref) and not differ, "reference": ref.get("digest"), "adapted": ada.get("digest"),
            "differing": differ}


def compare_pair(ref: Path, ada: Path, config: dict, *, method: int = 1) -> dict:
    """Every check between two runs; nothing is skipped when the datasets differ (the differing
    files are listed and judged against the control)."""
    excluded = {k: list(v) for k, v in config["gold_columns"].items()}
    rows = config.get("rows", {})
    rr, ar = ref / "reports" / "data", ada / "reports" / "data"
    gold = compare_gold(ref / "gold", ada / "gold", excluded, rows)
    explained = {}
    for name, rule in rows.items():
        x = gold["tables"].get(name, {}).get("excluded_rows")
        if x:
            for rel in rule.get("counts", []):
                explained[rel] = x["reference"] - x["adapted"]
    return {
        "fingerprint": fingerprint_diff(load_json(ref / "fingerprint.json") or {}, load_json(ada / "fingerprint.json") or {}),
        "steps": compare_steps(load_json(ref / "steps.json"), load_json(ada / "steps.json"),
                               config.get("environment_failures", {})),
        "dbt": compare_dbt(load_json(rr / "dbt_run_results.json"), load_json(ar / "dbt_run_results.json")),
        "gold": gold,
        "counts": compare_counts(load_json(ref / "counts.json"), load_json(ada / "counts.json"), list(config["count_relations"]),
                                 explained),
        "reports": compare_reports(rr, ar, config.get("report_values"), method=method),
    }


# Upstream keys some report values by the workflow run ("ci-<run id>-1x"); the run id is
# replaced so the same item matches across runs.
RUN_ID = re.compile(r"\bci-[0-9]{6,}-")


def normalized(item: str) -> str:
    return RUN_ID.sub("ci-<run>-", item)


def differences(pair: dict) -> dict[str, set]:
    """The differing items of each data section, as comparable keys."""
    return {
        "fingerprint": set(pair["fingerprint"]["differing"]),
        "gold": {k for k, v in pair["gold"]["tables"].items() if not v["equal"]},
        "counts": set(pair["counts"]["differences"]),
        "reports": {normalized(f"{rel} {p}") for rel, r in pair["reports"]["reports"].items()
                    for p in (r.get("difference_paths") or ([] if r["equal"] else ["(missing)"]))},
    }


def pinned_version() -> str:
    return json.loads((ROOT / "upstream.lock").read_text())["pinned"]["version"]


CATALOGUE = HERE / "upstream_variation" / f"{pinned_version()}.json"


def load_catalogue() -> dict[str, dict[str, list[str]]]:
    """Items seen to differ between two unmodified upstream runs, with the workflow runs where they
    were observed (accumulated with --record-variation; committed, so the evidence persists)."""
    if not CATALOGUE.is_file():
        return {}
    out: dict[str, dict[str, list[str]]] = {}
    for section, items in json.loads(CATALOGUE.read_text())["observed"].items():
        for item, runs in items.items():
            out.setdefault(section, {}).setdefault(normalized(item), []).extend(runs)
    return out


def record_variation(controls: list[dict], run_label: str) -> None:
    doc = json.loads(CATALOGUE.read_text()) if CATALOGUE.is_file() else {
        "description": f"Items that differed between two runs of upstream {pinned_version()} unmodified (reference and "
                       "control of tools/equivalence), by section, with the workflow runs where observed. "
                       "Written by compare.py --record-variation; measured, not edited by hand.",
        "observed": {}}
    for c in controls:
        for section, items in differences(c).items():
            bucket = doc["observed"].setdefault(section, {})
            for item in sorted(i for i in items if not i.startswith(EXACT)):  # never variation
                runs = bucket.setdefault(item, [])
                if run_label not in runs:
                    runs.append(run_label)
    for section in doc["observed"]:
        doc["observed"][section] = dict(sorted(doc["observed"][section].items()))
    CATALOGUE.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")


def judge(pair: dict, control: dict | None, pooled: list[dict] | None = None,
          catalogue: dict[str, dict[str, list[str]]] | None = None, *, matched: bool = False) -> dict:
    """Equivalent: same step outcomes and dbt results, and every data difference also occurs
    between two upstream runs (the control), i.e. it is upstream's own run-to-run variation."""
    found = differences(pair)
    varies = {k: set() for k in found}
    for c in ([control] if control else []) + list(pooled or []):
        for k, items in differences(c).items():
            varies[k] |= items
    from_catalogue = {k: set() for k in found}
    for k, items in (catalogue or {}).items():
        if k in from_catalogue:
            from_catalogue[k] = (found[k] & set(items)) - varies[k]
            varies[k] |= set(items)
    varies["fingerprint"] = {i for i in varies["fingerprint"] if not i.startswith(EXACT)}
    if matched:
        # Observed timing, WAL and quality run metadata may vary between matched controls.
        # A business relation or a row count must agree on the matched CDC workload.
        varies["gold"] &= {"cdc_latency", "cdc_slot_lag", "load_reliability", "quality_history", "quality_runs"}
        varies["counts"].clear()
    basis = sorted({i for c in ([control] if control else []) + list(pooled or [])
                    for i in differences(c)["fingerprint"] if i.startswith(EXACT)})
    verdict = {"steps": pair["steps"]["equal"], "dbt": pair["dbt"]["equal"],
               "exact_data": {"adapted": sorted(i for i in found["fingerprint"] if i.startswith(EXACT)),
                              "controls": basis}}
    for section, items in found.items():
        verdict[section] = {"differ": len(items), "also_between_upstream_runs": len(items & varies[section]),
                            "accepted_from_earlier_runs": {i: (catalogue or {})[section][i]
                                                           for i in sorted(from_catalogue[section])},
                            "unexplained": sorted(items - varies[section])}
    verdict["equivalent"] = verdict["steps"] and verdict["dbt"] and pair["gold"]["relations"] > 0 and all(
        not verdict[s]["unexplained"] for s in found) and not basis
    return verdict


def matched_cdc_errors(paths: list[tuple[str, Path]]) -> list[str]:
    """Fail closed on missing evidence or different CDC inputs, before comparing outputs."""
    expected, errors = None, []
    for label, path in paths:
        meta = load_json(path / "steps.json") or {}
        data = load_json(path / "matched-cdc.json") or {}
        before, after, batch = (data.get(k) for k in ("before", "after", "batch"))
        pbm = {k: v for k, v in (load_json(path / "fingerprint.json") or {}).get("files", {}).items()
               if k.startswith("data/pbm/")}
        if (meta.get("suite") != "ci-matched" or not isinstance(before, dict) or not isinstance(after, dict)
                or not before or before.keys() != after.keys() or before == after
                or not isinstance(batch, dict) or not batch.get("as-of") or not pbm):
            errors.append(f"{label}: missing or incomplete matched CDC evidence")
            continue
        parts = {"batch parameters": batch, "legacy before CDC": before, "legacy after CDC": after,
                 "generated PBM files": pbm}
        if expected is None:
            expected = parts
        else:
            errors.extend(f"{label}: {name} differ from reference" for name in parts if parts[name] != expected[name])
    return errors


def method_of(path: Path) -> int:
    """The version of the method a run was made with (method.json); runs before it was recorded are version 1."""
    return (load_json(path / "steps.json") or {}).get("method", 1)


def generation_errors(paths: list[tuple[str, Path]]) -> list[str]:
    """M1: every side used the same Synthea files, and its own generation was acceptable. Fails closed."""
    expected, errors = None, []
    for label, path in paths:
        doc = load_json(path / "generation.json") or {}
        shared = doc.get("shared")
        if not shared or not doc.get("own") or "problems" not in doc:
            errors.append(f"{label}: no record of its Synthea generation")
            continue
        errors += [f"{label}: own generation: {p}" for p in doc["problems"]]
        used = {k.removeprefix("data/synthea/fhir/"): v for k, v in ((load_json(path / "fingerprint.json") or {}).get("files") or {}).items()
                if k.startswith("data/synthea/fhir/")}
        if used != shared:
            errors.append(f"{label}: the files it used are not the shared ones")
        expected = expected or shared
        if shared != expected:
            errors.append(f"{label}: other shared files than the reference")
    return errors


def change_errors(paths: list[tuple[str, Path]]) -> list[str]:
    """M2: the same seed, and the same rows changed, on every side. Fails closed."""
    first, errors = None, []
    for label, path in paths:
        doc = load_json(path / "seeded-changes.json") or {}
        if doc.get("seed") is None or not doc.get("changes"):
            errors.append(f"{label}: no record of the seeded changes")
            continue
        if first is None:
            first = doc
            continue
        if doc["seed"] != first["seed"]:
            errors.append(f"{label}: seed {doc['seed']} against {first['seed']}")
        a, b = ({(c["table"], c["key"]): c for c in d["changes"]} for d in (first, doc))
        differ = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        if differ or len(doc["changes"]) != len(first["changes"]):
            tables = sorted(t for t in first["before"].keys() | doc["before"].keys() if first["before"].get(t) != doc["before"].get(t))
            errors.append(f"{label}: {len(differ)} changed rows differ from the reference, first {' '.join(differ[0]) if differ else '-'}; "
                          f"tables that differed before the changes: {', '.join(tables) or 'none'}; days {first['days']} and {doc['days']}")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--reference", type=Path, required=True)
    ap.add_argument("--adapted", type=Path, required=True)
    ap.add_argument("--control", type=Path, help="a second reference run: upstream's run-to-run variation")
    ap.add_argument("--pool", action="append", default=[], metavar="REFERENCE,CONTROL",
                    help="more upstream run pairs (same workflow run, other architecture or suite) whose "
                         "differences also count as upstream's run-to-run variation")
    ap.add_argument("--record-variation", metavar="RUN",
                    help="add this workflow run's control differences to upstream_variation.json")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--label", default="1x")
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument("--functional", action="store_true",
                       help="gate unseeded CI on step outcomes; retain the data comparison as evidence")
    modes.add_argument("--matched-cdc", action="store_true",
                       help="require matching pre- and post-batch evidence before comparing CI outputs")
    ap.add_argument("--method", type=int, help="the version every run must have been made with; default: the reference's")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    sides = [("reference", args.reference), ("adapted", args.adapted), *([("control", args.control)] if args.control else [])]
    method = args.method or method_of(args.reference)
    pools = [tuple(map(Path, x.split(",", 1))) for x in args.pool]
    method_errors = [f"{label}: made with method {method_of(p)}, not {method}" for label, p in
                     [*sides, *((p.name, p) for pair in pools for p in pair if (p / "steps.json").is_file())] if method_of(p) != method]
    if method >= 2:
        method_errors += generation_errors(sides)
        if (load_json(args.reference / "steps.json") or {}).get("suite") == "ci":
            method_errors += change_errors(sides)
    if args.matched_cdc:
        if not args.control or args.pool or args.record_variation:
            ap.error("--matched-cdc requires its own upstream repeat control without pools or catalogue writes")
        paths = [("reference", args.reference), ("adapted", args.adapted), ("control", args.control)]
        errors = matched_cdc_errors(paths)
        if errors:
            report = {"label": args.label, "suite": "ci-matched", "method": method, "method_errors": method_errors, "equivalent": False,
                      "verdict": {"equivalent": False, "matched_cdc_errors": errors}}
            message = "# Matched CDC inputs did not agree\n\n" + "\n".join(f"- {e}" for e in errors) + "\n"
            (args.out / "equivalence.json").write_text(json.dumps(report, indent=2) + "\n")
            (args.out / "equivalence.md").write_text(message)
            print(message)
            return 1
    config = json.loads((HERE / "volatile.json").read_text())
    report = {"label": args.label, "method": method, "method_errors": method_errors,
              **compare_pair(args.reference, args.adapted, config, method=method),
              "suite": (load_json(args.reference / "steps.json") or {}).get("suite"),
              "upstream": pinned_version()}
    control = compare_pair(args.reference, args.control, config, method=method) if args.control else None
    pooled = [compare_pair(r, c, config, method=method) for r, c in pools
              if (r / "steps.json").is_file() and (c / "steps.json").is_file()]
    report["control"] = control
    report["pooled_controls"] = len(pooled)
    if args.record_variation:
        record_variation(([control] if control else []) + pooled, args.record_variation)
    report["verdict"] = judge(report, control, pooled, {} if args.matched_cdc else load_catalogue(),
                              matched=args.matched_cdc)
    if args.matched_cdc:
        report["verdict"]["matched_control_steps"] = control["steps"]["equal"]
        report["verdict"]["equivalent"] &= control["steps"]["equal"]
    report["verdict"]["equivalent"] &= not method_errors
    if args.functional:
        sides = (args.reference, args.adapted, args.control)
        report["functional_passed"] = (
            not method_errors and control is not None and report["verdict"]["steps"] and control["steps"]["equal"]
            and all((load_json(p / "steps.json") or {}).get("suite") == "ci" for p in sides)
        )
    report["equivalent"] = report["verdict"]["equivalent"]
    (args.out / "equivalence.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    (args.out / "equivalence.md").write_text(markdown(report))
    print(markdown(report))
    return 0 if report.get("functional_passed", report["equivalent"]) else 1


if __name__ == "__main__":
    sys.exit(main())
