#!/usr/bin/env python3
"""Cross-version regression report: the previous upstream pipeline against the pinned one, on the
same data, on one platform side (0.5-05, D-48 as refined; docs/13-upstream-v3.6.0-impact.md §6, §11).

    python tools/regression/classify.py --base DIR --head DIR --control DIR \\
        [--head-other DIR] --side reference|adapted --out DIR

Every DIR is one run of tools/equivalence/run.py --suite scale plus snapshot.py export: --base the
previous pipeline on the pinned harness (overlay.py), --head the pinned release, --control a
second run of the pinned release on the reference side (upstream's run-to-run variation), and
--head-other the pinned release on the other side (condition (b) of the identity class). A run
directory may hold terminology_equivalence.json, upstream's own same-input terminology check.

Classes, decided before any run:
  E  identity (expected): the changed identity models and every model downstream of them, as dbt
     computes it (lineage.json, checked in CI). Accepted only if (a) the relation is in the
     lineage, (b) the pinned release gives the same result on both sides there, (c) every run
     reproduces upstream's published 1x identity figures (published.json). A divergence from (c)
     is investigated, never accepted. The ExplanationOfBenefit relations must also pass the
     identity link check below.
  T  no output change expected (terminology check, SQL on FHIR views): identical across
     versions. A T relation downstream of identity may differ only if it meets (a) to (c) and
     shows, on the same inputs, that the difference comes from identity:
       terminology_code_check  upstream's terminology-equivalence (both model versions on the
                               same tables) equal on every run that has it, base and head, and
                               its input EOBs pass the identity link check
       vd_legacy__eob_*        rows of unchanged EOBs exactly identical; every other row's EOB
                               linked, key by key, to an identity change (eob_links)
     Any other T relation downstream of identity must be identical.
  Q  quality metadata: compared item by item (metric, check, column); each difference matched by
     a written explanation in explained.json, or verified by a recorded rule; otherwise pending.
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
_wspec = importlib.util.spec_from_file_location("reg_wal_report", HERE / "wal_report.py")
W = importlib.util.module_from_spec(_wspec)
_wspec.loader.exec_module(W)

LINEAGE = json.loads((HERE / "lineage.json").read_text())
IDENTITY = set(LINEAGE["changed"]) | set(LINEAGE["descendants"])
UNCHANGED_OUTPUT = re.compile(r"^(terminology_code_check|vd_.+)$")
QUALITY = {"quality_runs", "quality_history", "_quality_metrics"}
METRIC_COUNTS = {"gold.quality_history", "bronze._quality_metrics"}
CHECKS = "scale/check.json"

EOB = "fhir_explanation_of_benefit"
EOB_KEYS = {EOB: "id", "fhir_explanation_of_benefit_basis": "id",
            "vd_legacy__eob_items": "eob_id", "vd_legacy__eob_summary": "eob_id"}
# Upstream v3.6.0 macros/fhir_explanation_of_benefit.sql: a PBM claim becomes the EOB with
# id = rx_claim_id when has_linked_member and is_within_eligibility. The claim's own columns
# (silver PBM feed) must not move; only what identity resolution adds to it may.
PBM_SOURCE = ["rx_claim_id", "cardholder_id", "fill_date", "ndc_code", "quantity", "days_supply",
              "dispense_as_written_code", "refill_number", "refills_authorized", "pharmacy_id",
              "network_status", "ingredient_cost", "patient_pay", "plan_paid", "claim_status", "processed_at"]


def relation(item: str) -> str:
    """'gold.member_xref' or 'member_xref' -> 'member_xref'."""
    return item.split(".")[-1]


def klass(rel: str) -> str:
    if UNCHANGED_OUTPUT.match(rel):
        return "T"
    if rel in IDENTITY:
        return "E"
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
    first = lambda sql: (con.execute(sql).fetchall() or [None])[0]
    lk = first(f"select recall, linked_wrong, in_review from read_parquet('{m}') "
                     "where method = 'splink' and scope = 'all'")
    dd = first(f"select recall, precision from read_parquet('{d}') where method = 'splink'")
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


# --- identity link of the ExplanationOfBenefit relations --------------------------------------

def eob_links(base: Path, head: Path) -> dict:
    """Every EOB that differs between the two runs, with the identity change that explains it.

    An EOB key is linked when: it is a PBM claim in both runs with the same source columns; its
    cardholder's member_xref row changed (member, or status); and the EOB exists in each run
    exactly when that run's fct_pbm_claims says the claim is linked and within eligibility.
    Rows of every other EOB must be identical in every EOB relation."""
    import duckdb

    need = [*EOB_KEYS, "fct_pbm_claims", "member_xref"]
    missing = [f"{n}/{r}" for n, run in (("base", base), ("head", head)) for r in need
               if not (run / "gold" / f"{r}.parquet").is_file()]
    if missing:
        return {"available": False, "missing": missing, "passed": False}
    con = duckdb.connect()
    for n, run in (("b", base), ("h", head)):
        for r in need:
            con.execute(f"CREATE VIEW {n}_{r} AS SELECT * FROM read_parquet('{run / 'gold' / f'{r}.parquet'}')")
    q = lambda s: con.execute(s).fetchall()
    con.execute(f"""CREATE TABLE changed AS
        SELECT coalesce(b.id, h.id) AS id, b.id IS NOT NULL AS in_base, h.id IS NOT NULL AS in_head
        FROM b_{EOB} b FULL JOIN h_{EOB} h ON b.id = h.id
        WHERE b.id IS NULL OR h.id IS NULL OR b.resource::VARCHAR IS DISTINCT FROM h.resource::VARCHAR""")
    unconfined, keys = {}, set()
    for rel, key in EOB_KEYS.items():
        for one, two in (("b", "h"), ("h", "b")):
            diff = f"(SELECT * FROM {one}_{rel} EXCEPT ALL SELECT * FROM {two}_{rel})"
            keys |= {r[0] for r in q(f"SELECT {key} FROM {diff}")}
            unconfined[rel] = unconfined.get(rel, 0) + q(
                f"SELECT count(*) FROM {diff} WHERE {key} NOT IN (SELECT id FROM changed)")[0][0]
    con.execute("CREATE TABLE k AS SELECT unnest(?::VARCHAR[]) AS id", [sorted(keys)])
    same_source = " AND ".join(f"b.{c} IS NOT DISTINCT FROM h.{c}" for c in PBM_SOURCE)
    rows = q(f"""
        SELECT k.id, b.cardholder_id,
               k.id IN (SELECT id FROM b_{EOB}) AS eob_base, k.id IN (SELECT id FROM h_{EOB}) AS eob_head,
               b.rx_claim_id IS NOT NULL AND h.rx_claim_id IS NOT NULL AS pbm_claim,
               coalesce({same_source}, false) AS same_source,
               coalesce(b.has_linked_member AND b.is_within_eligibility, false) AS exported_base,
               coalesce(h.has_linked_member AND h.is_within_eligibility, false) AS exported_head,
               bx.member_id, hx.member_id, bx.status, hx.status
        FROM k
        LEFT JOIN b_fct_pbm_claims b ON b.rx_claim_id = k.id
        LEFT JOIN h_fct_pbm_claims h ON h.rx_claim_id = k.id
        LEFT JOIN b_member_xref bx ON bx.cardholder_id = b.cardholder_id
        LEFT JOIN h_member_xref hx ON hx.cardholder_id = h.cardholder_id
        ORDER BY k.id""")
    records, unlinked = [], []
    for (eid, holder, in_b, in_h, pbm, same, exp_b, exp_h, mb, mh, sb, sh) in rows:
        xref_changed = (mb, sb) != (mh, sh)
        linked = bool(pbm and same and xref_changed and in_b == exp_b and in_h == exp_h)
        records.append({"eob_id": eid, "cardholder_id": holder,
                        "change": "only in head" if not in_b else ("only in base" if not in_h else "content"),
                        "member_xref": {"base": {"member_id": mb, "status": sb}, "head": {"member_id": mh, "status": sh}},
                        "pbm_source_unchanged": bool(same), "linked": linked})
        if not linked:
            unlinked.append(eid)
    counts = {"changed_eobs": len(keys), "only_in_base": sum(r["change"] == "only in base" for r in records),
              "only_in_head": sum(r["change"] == "only in head" for r in records),
              "content": sum(r["change"] == "content" for r in records)}
    return {"available": True, **counts, "net": counts["only_in_head"] - counts["only_in_base"],
            "unconfined_rows": unconfined, "unlinked": unlinked, "keys": records,
            "passed": not unlinked and not any(unconfined.values())}


# --- upstream's same-input terminology check --------------------------------------------------

def terminology_check(runs: dict[str, Path]) -> dict:
    out = {}
    for name, run in runs.items():
        doc = C.load_json(run / "terminology_equivalence.json")
        out[name] = ({"present": False} if doc is None else
                     {"present": True, "equal": bool(doc.get("equal")), "base_ref": (doc.get("base") or {}).get("ref"),
                      "rows": doc.get("rows"), "aggregate": doc.get("aggregate"),
                      "model_changed_in_worktree": (doc.get("head") or {}).get("model_changed_in_worktree")})
    needed = [n for n in ("base", "head", "head_other") if n in runs]
    return {"runs": out, "passed": all(out[n].get("present") and out[n].get("equal") for n in needed)}


# --- quality metadata, item by item -----------------------------------------------------------

def quality_metrics(run: Path) -> dict | None:
    p = run / "gold" / "quality_history.parquet"
    if not p.is_file():
        return None
    import duckdb
    rows = duckdb.connect().execute(
        f"SELECT area, metric, coalesce(dimension, ''), value FROM read_parquet('{p}')").fetchall()
    return {(a, m, d): v for a, m, d, v in rows}


def quality_runs(run: Path) -> dict | None:
    p = run / "gold" / "quality_runs.parquet"
    if not p.is_file():
        return None
    import duckdb
    con = duckdb.connect()
    names = [d[0] for d in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{p}')").fetchall()]
    # as text in SQL: Python timestamps with a time zone would need pytz, not installed in the job
    cols = ", ".join(f'CAST("{c}" AS VARCHAR)' for c in names)
    rows = con.execute(f"SELECT {cols} FROM read_parquet('{p}')").fetchall()
    return {c: [r[i] for r in rows] for i, c in enumerate(names)}


def checks(run: Path) -> dict | None:
    doc = C.load_json(run / "reports" / "data" / CHECKS)
    if doc is None:
        return None
    out = {f"{c.get('group')} | {c.get('check')}": C.normalized(json.dumps(
        {k: c.get(k) for k in ("passed", "actual", "expected")}, sort_keys=True, default=str))
        for c in doc.get("checks", [])}
    out["(summary) passed"], out["(summary) total"] = doc.get("passed"), doc.get("total")
    for g, v in (doc.get("groups") or {}).items():
        out[f"(group) {g} passed"], out[f"(group) {g} total"] = v.get("passed"), v.get("total")
    return out


def diff_keys(a: dict | None, b: dict | None) -> dict:
    a, b = a or {}, b or {}
    return {k: (a.get(k), b.get(k)) for k in sorted(set(a) | set(b), key=str) if a.get(k) != b.get(k)}


def match_entry(entries: list[dict], **fields) -> dict | None:
    for e in entries:
        if all(re.search(e[f], str(v)) for f, v in fields.items() if f in e):
            return e
    return None


def _delta(base, head):
    return head - base if isinstance(base, (int, float)) and isinstance(head, (int, float)) else None


def _scalar(v):
    """A number, or the single number a check's JSON value holds ({"actual": {"<run>": n}})."""
    if isinstance(v, str):
        try:
            a = json.loads(v).get("actual")
        except (ValueError, AttributeError):
            return None
        vals = list(a.values()) if isinstance(a, dict) else [a]
        return vals[0] if len(vals) == 1 and isinstance(vals[0], (int, float)) else None
    return v


def judge_entry(e: dict | None, key, values, ctx: dict) -> tuple[str, str | None]:
    """(verdict, detail) of one Q difference under its explanation entry."""
    if e is None:
        return "unexplained", None
    base, head = values
    kind, cause = e["kind"], e["cause"]
    if kind == "pending":
        return "unexplained", f"pending: {cause}"
    if kind == "measurement" and ctx.get("measurements") is not None and not e.get("control_differs_from"):
        # method 2 (D-113): judged with five controls per side by measurements.py, never by one control
        cls = ctx["measurements"].get(" / ".join(key) if isinstance(key, tuple) else key)
        if cls is None:
            return "unexplained", f"{cause}; not judged by measurements.py"
        return {"proven regression": "regression", "measurable change, adverse": "unexplained",
                "over the accepted bound": "regression",
                "inconclusive, evidence missing": "unexplained"}.get(cls, cls), f"{cause} (measurements.py: {cls})"
    if kind == "measurement":
        if e["family"](key) in ctx["control_families"]:
            return "run-to-run variation", f"{cause} (the control run varies in this metric)"
        # D-56: clock columns only (explained.json "control_differs_from": "base or head"): two
        # runners can stamp the same second, so the control may differ from base or from head
        if e.get("control_differs_from") == "base or head" and e["family"](key) in ctx.get("control_families_base", ()):
            return "run-to-run variation", f"{cause} (the control run differs from base in this metric)"
        return "unexplained", f"{cause}; but the control run does not vary in this metric"
    if kind == "new":
        ok = base is None and head is not None
        return ("explained", cause) if ok else ("unexplained", f"expected only in head: {cause}")
    if kind == "removed":
        ok = head is None and base is not None
        return ("explained", cause) if ok else ("unexplained", f"expected only in base: {cause}")
    if kind == "eob_net":
        net = ctx["eob"].get("net") if ctx["eob"].get("passed") else None
        d = _delta(base, head)
        return ("expected" if net is not None and d == net else "regression"), \
            f"{cause} (head - base = {d}; linked EOBs, head minus base: {net})"
    if kind == "metric_count":
        d = _delta(*(_scalar(v) for v in values))
        return ("explained" if d == ctx["metric_net"] else "regression"), \
            f"{cause} (delta {d}; metrics added minus removed: {ctx['metric_net']})"
    if kind in ("storage_files", "storage_catalog"):
        st = ctx.get("storage") or {}
        if not st.get("available"):
            return "unexplained", f"{cause}; no lakehouse_storage.json on both runs"
        tables = ", ".join(f"{k} ({v['accounted']})" for k, v in st["differing"].items())
        ok = not st["unaccounted"]
        if kind == "storage_files":
            d = _delta(base, head)
            ok = ok and d == st["file_delta"]
            detail = f"{cause} (benchmark delta {d}; DuckLake metadata delta {st['file_delta']}; tables that differ: {tables})"
        else:
            detail = f"{cause} (tables that differ: {tables}; catalog relations {st['catalog_relations']['base']} to {st['catalog_relations']['head']})"
        if st["unaccounted"]:
            detail += f"; NOT accounted for: {', '.join(st['unaccounted'])}"
        return ("explained" if ok else "unexplained"), detail
    if kind == "source_runs":
        src = ctx.get("source") or {}
        d = _delta(base, head)
        ok = bool(src.get("passed")) and d == src.get("new_runs")
        return ("explained" if ok else "regression"), \
            f"{cause} (delta {d}; runs of the new load source: {src.get('new_runs')}, verified: {src.get('passed')})"
    if kind == "release_tag":
        v = ctx.get("versions") or {}
        ok = base == [v.get("base")] and head == [v.get("head")]
        return ("explained" if ok else "regression"), f"{cause} (expected {v.get('base')} and {v.get('head')})"
    if kind == "exact_values":  # a value computed from the two pins beforehand: nothing else is accepted
        ok = base == [e["base"]] and head == [e["head"]]
        return ("explained" if ok else "regression"), f"{cause} (expected {e['base']} and {e['head']})"
    if kind == "identity":
        return "expected", cause
    if kind == "release":
        return "explained", cause
    raise ValueError(f"unknown explanation kind {kind}")


def family_of_metric(key) -> str:
    return f"{key[0]}.{key[1]}"


def new_source(base: Path, head: Path, control: Path, spec: dict | None) -> dict:
    """A load source the release adds (explained.json new_source; D-64: legacy.snapshot.mbr_p2p_rvk,
    item 9.2), verified on the runs: the base has no row of it in the reliability relation; the
    head, without its rows, equals the base on every column that does not vary between head and
    control; the load log grows by exactly its runs, the reliability relation by its rows."""
    if not spec:
        return {"declared": False, "passed": False}
    try:
        import duckdb
    except ImportError:
        return {"declared": True, "passed": False, "detail": "duckdb not installed"}
    rel = spec["relation"].split(".")[-1]
    paths = {n: r / "gold" / f"{rel}.parquet" for n, r in (("base", base), ("head", head), ("control", control))}
    if not all(p.is_file() for p in paths.values()):
        return {"declared": True, "passed": False, "detail": f"{rel} not exported on every run"}
    con, col, pat = duckdb.connect(), spec["column"], re.compile(spec["pattern"])
    cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{paths['head']}')").fetchall()]
    k = cols.index(col)

    def rows(n):
        return sorted((tuple(r) for r in con.execute(f"SELECT {', '.join(cols)} FROM read_parquet('{paths[n]}')").fetchall()),
                      key=lambda r: str(r[k]))
    data = {n: rows(n) for n in paths}
    match = {n: [r for r in rs if pat.search(str(r[k]))] for n, rs in data.items()}
    rest = {n: [r for r in rs if not pat.search(str(r[k]))] for n, rs in data.items()}
    head_by, ctl_by = ({r[k]: r for r in data[n]} for n in ("head", "control"))
    varying = [c for i, c in enumerate(cols) if i != k and (set(head_by) != set(ctl_by)
                                                          or any(head_by[s][i] != ctl_by[s][i] for s in head_by))]
    keep = [i for i, c in enumerate(cols) if c not in varying]

    def project(rs):
        return [tuple(r[i] for i in keep) for r in rs]
    same = project(rest["base"]) == project(rest["head"])
    runs = sum(int(r[cols.index(spec["runs_column"])]) for r in match["head"])
    passed = not match["base"] and bool(match["head"]) and same
    stable = [cols[i] for i in keep]
    return {"declared": True, "passed": passed, "sources": sorted(str(r[k]) for r in match["head"]),
            "new_rows": len(match["head"]), "new_runs": runs, "other_rows_equal": same,
            "compared_columns": stable, "varying_in_control": varying, "log": spec["log"], "relation": spec["relation"],
            "cause": spec["cause"]}


def storage_diff(base: Path, head: Path, metric_net: int, source: dict | None = None) -> dict:
    """The lakehouse's storage, table by table, from DuckLake's metadata (snapshot.py export,
    lakehouse_storage.json): which tables store differently, and whether each is new in head,
    an identity relation or quality metadata. dbt's __dbt_backup copies are counted with their
    table, and left out of the file count (their metadata rows outnumber the files on disk)."""
    b, h = (C.load_json(r / "lakehouse_storage.json") or {} for r in (base, head))
    if "tables" not in b or "tables" not in h:
        return {"available": False}
    bt, ht = b["tables"], h["tables"]

    def files(t):
        return sum(v["data_files"] + v["delete_files"] for k, v in t.items() if not k.endswith("__dbt_backup"))

    differing, unaccounted = {}, []
    for name in sorted(set(bt) | set(ht)):
        if bt.get(name) == ht.get(name):
            continue
        rel = relation(name).removesuffix("__dbt_backup")
        if name not in bt:
            why = "new in head"
        elif rel in IDENTITY:
            why = "identity"
        elif rel in QUALITY and _delta(bt[name]["inlined_rows"], ht[name]["inlined_rows"]) == metric_net \
                and {k: v for k, v in bt[name].items() if k != "inlined_rows"} == \
                {k: v for k, v in ht[name].items() if k != "inlined_rows"}:
            why = "quality metrics added"
        elif source and source.get("passed") and name == source["log"] \
                and _delta(bt[name]["inlined_rows"], ht[name]["inlined_rows"]) == source["new_runs"] \
                and {k: v for k, v in bt[name].items() if k != "inlined_rows"} == \
                {k: v for k, v in ht[name].items() if k != "inlined_rows"}:
            why = "rows of the new load source"
        else:
            why = None
            unaccounted.append(name)
        differing[name] = {"base": bt.get(name), "head": ht.get(name), "accounted": why}
    return {"available": True, "file_delta": files(ht) - files(bt), "differing": differing,
            "unaccounted": unaccounted,
            "catalog_relations": {"base": b["catalog_relations"]["count"], "head": h["catalog_relations"]["count"]}}


def quality_items(base: Path, head: Path, control: Path, explained: dict, eob: dict,
                  source: dict | None = None, versions: dict | None = None,
                  measurements: dict | None = None) -> list[dict]:
    items = []
    bm, hm, cm = quality_metrics(base), quality_metrics(head), quality_metrics(control)
    metric_net = len(set(hm or {}) - set(bm or {})) - len(set(bm or {}) - set(hm or {}))
    ctx = {"eob": eob, "metric_net": metric_net, "control_families": {family_of_metric(k) for k in diff_keys(hm, cm)},
           "storage": storage_diff(base, head, metric_net, source), "source": source or {}, "versions": versions or {},
           "measurements": measurements}
    entries = [dict(e, family=family_of_metric) for e in explained.get("quality_metrics", [])]
    for key, values in diff_keys(bm, hm).items():
        e = match_entry(entries, area=key[0], metric=key[1], dimension=key[2])
        verdict, detail = judge_entry(e, key, values, ctx)
        items.append({"section": "quality metric", "item": " / ".join(key), "class": "Q", "verdict": verdict,
                      "explanation": detail, "values": {"base": values[0], "head": values[1]}})

    # gold.quality_runs, column by column
    br, hr, cr = quality_runs(base), quality_runs(head), quality_runs(control)
    ctx_runs = dict(ctx, control_families=set(diff_keys(hr, cr)), control_families_base=set(diff_keys(br, cr)))
    run_entries = [dict(e, family=lambda k: k) for e in explained.get("quality_runs", [])]
    for col, values in diff_keys(br, hr).items():
        e = match_entry(run_entries, column=col)
        vals = tuple(int(v[0]) if v and len(v) == 1 and v[0].lstrip("-").isdigit() else v for v in values)
        verdict, detail = judge_entry(e, col, vals, ctx_runs)
        items.append({"section": "quality_runs column", "item": col, "class": "Q", "verdict": verdict,
                      "explanation": detail, "values": {"base": values[0], "head": values[1]}})

    # upstream's scale check, check by check (its list grows between releases: positions are not compared)
    bc, hc, cc = checks(base), checks(head), checks(control)
    ctx_checks = dict(ctx, control_families=set(diff_keys(hc, cc)))
    check_entries = [dict(e, family=lambda k: k) for e in explained.get("checks", [])]
    added = {k for k in set(hc or {}) - set(bc or {}) if " | " in k}
    removed = {k for k in set(bc or {}) - set(hc or {}) if " | " in k}
    for key, values in diff_keys(bc, hc).items():
        if key.startswith(("(summary)", "(group)")):
            verdict, detail = summary_verdict(key, bc or {}, hc or {}, added, removed)
        else:
            e = match_entry(check_entries, check=key)
            if e and e["kind"] == "dashboard_row":
                verdict, detail = dashboard_row(values, bm, hm, e["cause"])
            else:
                verdict, detail = judge_entry(e, key, values, ctx_checks)
        items.append({"section": "scale check", "item": key, "class": "Q", "verdict": verdict, "explanation": detail})
    return items


def summary_verdict(key: str, bc: dict, hc: dict, added: set, removed: set) -> tuple[str, str]:
    """Totals of upstream's scale check: every check passed on both runs, and a total moves by
    exactly the checks added minus removed (each judged on its own)."""
    def all_pass(c):
        return all(c.get(k[: -len(" total")] + " passed") == c.get(k)
                   for k in c if k.startswith(("(summary)", "(group)")) and k.endswith(" total"))

    group = key[len("(group) "):].rsplit(" ", 1)[0] if key.startswith("(group)") else None
    count = lambda s: sum(1 for k in s if group is None or k.startswith(f"{group} | "))
    d = _delta(bc.get(key), hc.get(key))
    ok = all_pass(bc) and all_pass(hc) and d == count(added) - count(removed)
    return ("explained" if ok else "regression"), \
        f"every check passed on both runs; moves by checks added minus removed ({count(added)} - {count(removed)})"


def dashboard_row(values, bm: dict | None, hm: dict | None, cause: str) -> tuple[str, str]:
    """The dashboard row repeats the snapshot's values: each must equal the run's own metric
    (judged one by one above); the run and the members unchanged."""
    try:
        rows = [next(iter(json.loads(v)["actual"].values())) for v in values]
    except (TypeError, ValueError, StopIteration, AttributeError, KeyError):
        return "unexplained", "dashboard row not readable"
    want = [[m.get(("scale", "disk_mb", "lakehouse_parquet")), m.get(("scale", "candidate_pairs", "link")),
             m.get(("linkage", "match_recall", "splink"))] for m in (bm or {}, hm or {})]
    ok = rows[0][:2] == rows[1][:2] and all(r[2:5] == w for r, w in zip(rows, want, strict=True))
    return ("explained" if ok else "regression"), cause


# --- the report -------------------------------------------------------------------------------

def open_items(runs: dict[str, Path], sides: dict[str, str], versions: dict[str, str], explained: dict,
               side: str = "adapted") -> list[dict]:
    """Items declared open in explained.json for this side: pending on every run, whatever this run
    shows, with each run's reading and its raw observations side by side, none dropped (D-53)."""
    out = []
    for e in explained.get("open", []):
        if side not in e.get("sides", ["reference", "adapted"]):
            continue
        readings = []
        for name, run in runs.items():
            m = quality_metrics(run) or {}
            peak = {" / ".join(k): v for k, v in m.items()
                    if re.search(e["area"], k[0]) and re.search(e["metric"], k[1])}
            raw = C.load_json(run / e["raw"]) if e.get("raw") else None
            obs = (raw or {}).get("observations")
            readings.append({"run": name, "side": sides[name], "version": versions[name], "reading": peak,
                             "raw": None if obs is None else [{k: o.get(k) for k in e.get("raw_fields", list(o))} for o in obs],
                             "raw_error": (raw or {}).get("error") if raw is not None else "not exported"})
        values = [v for r in readings for v in r["reading"].values()]
        out.append({"section": "open item", "item": e["name"], "class": "Q", "verdict": "unexplained",
                    "explanation": f"open: {e['cause']}", "readings": readings,
                    "distinct_readings": sorted({v for v in values if v is not None})})
    return out


def cdc_tables(upstream: Path = ROOT / ".upstream") -> list[str]:
    """The tables the pinned release's CDC loader captures (ingestion/cdc_legacy.py TABLES)."""
    import ast
    src = upstream / "ingestion" / "cdc_legacy.py"
    for node in ast.parse(src.read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "TABLES" for t in node.targets):
            return list(ast.literal_eval(node.value))
    raise LookupError(f"TABLES not in {src}")


def without_new(section: dict, new: dict) -> dict:
    """A head-version section without the keys the release adds (explained.json, each with its cause)."""
    return {k: v for k, v in section.items() if not any(re.search(p, k) for p in new)}


def slot_gate_item(runs: dict[str, Path], sides: dict[str, str], versions: dict[str, str], explained: dict,
                   same_data: bool, captured: list[str] | None = None) -> dict | None:
    """The slot gate (A-45). slot_max_pending_mb stays in the report as a diagnostic, without a
    numeric tolerance; the gate requires, on every run of the report: the CDC data exact (the
    fingerprint's exact section, and the content the loader captured identical between runs), the
    loader's and the probe's backlog at the same point, and the slot confirmed after sync 2 up to
    what sync 2 consumed (wal_report.slot_gate). Missing evidence fails the gate."""
    e = explained.get("slot_gate")
    if not e:
        return None
    captures = {n: C.load_json(r / "cdc_capture.json") for n, r in runs.items()}
    changes = {n: (c or {}).get("changes") for n, c in captures.items()}
    ref = changes.get("head")
    new = explained.get("cdc_new_in_head", {})
    head_version = versions.get("head")
    missing = sorted(n for n, c in changes.items() if not c)
    # The base (previous pipeline) is compared without the change tables the release adds; every
    # run of the pinned release must have captured each table its loader lists (D-64: mbr_p2p_rvk).
    differ = sorted(n for n, c in changes.items() if c and ref and
                    (c != ref if versions.get(n) == head_version else c != without_new(ref, new)))
    expected = [f"legacy_{t}_changes" for t in (captured or [])]
    uncovered = {n: sorted(set(expected) - set(c)) for n, c in changes.items()
                 if c and versions.get(n) == head_version and set(expected) - set(c)}
    cdc_ok = same_data and not missing and not differ and not uncovered and captured is not None
    cdc_detail = ("fingerprint exact and captured CDC content identical on every run" if cdc_ok else "; ".join(
        x for x in (None if same_data else "fingerprint's exact section differs",
                    f"missing evidence: CDC capture not exported on {', '.join(missing)}" if missing else None,
                    f"captured CDC content differs from head on {', '.join(differ)}" if differ else None,
                    None if captured is not None else
                    "missing evidence: the pinned loader's table list (.upstream/ingestion/cdc_legacy.py)",
                    "change tables of the pinned loader not captured: " + "; ".join(
                        f"{n}: {', '.join(t)}" for n, t in uncovered.items()) if uncovered else None) if x))
    if cdc_ok and expected:
        cdc_detail += f" ({len(expected)} tables of the pinned loader, {', '.join(expected[-1:])} included)"
    readings, passed = [], cdc_ok
    for name, run in runs.items():
        m = quality_metrics(run) or {}
        peak = {" / ".join(k): v for k, v in m.items() if re.search(e["area"], k[0]) and re.search(e["metric"], k[1])}
        g = W.slot_gate(run)
        passed = passed and all(c["passed"] for c in g["conditions"].values())
        readings.append({"run": name, "side": sides[name], "version": versions[name], "reading": peak, **g})
    values = [v for r in readings for v in r["reading"].values()]
    return {"section": "slot gate", "item": e["name"], "class": "Q",
            "verdict": "diagnostic" if passed else "unexplained",
            "explanation": ("gate conditions met on every run; " if passed else "gate conditions NOT met; ")
            + f"CDC data exact: {cdc_detail}. {e['cause']}",
            "cdc_exact": {"passed": cdc_ok, "detail": cdc_detail, "tables": expected,
                          "new_in_head": sorted(set(ref or {}) - set(without_new(ref or {}, new)))},
            "readings": readings,
            "distinct_readings": sorted({v for v in values if v is not None})}


def classify(base: Path, head: Path, control: Path, head_other: Path | None, side: str,
             versions: dict[str, str], side_control: Path | None = None,
             loader_tables: list[str] | None = None, measurements: dict | None = None) -> dict:
    config = json.loads((ROOT / "tools" / "equivalence" / "volatile.json").read_text())
    explained = json.loads((HERE / "explained.json").read_text())
    published = json.loads((HERE / "published.json").read_text())
    reports_x, new_x, free_x = explained.get("reports", {}), explained.get("new_in_head", {}), explained.get("explained", {})

    runs = {"base": base, "head": head, "control": control, **({"head_other": head_other} if head_other else {})}
    # a control of this side (D-53): its data must be the same too; it measures variation only
    checked = {**runs, **({"side_control": side_control} if side_control else {})}
    exact = {n: exact_section(r) for n, r in checked.items()}
    ref_exact = exact["head"]
    # The base runs the previous pipeline: its legacy schema lacks the tables the release adds
    # (explained.json exact_new_in_head, each with its cause); every other exact item must match.
    exact_new = explained.get("exact_new_in_head", {})
    want = {n: ref_exact if n != "base" else without_new(ref_exact, exact_new) for n in exact}
    same_data = bool(ref_exact) and all(e == want[n] for n, e in exact.items())
    data_diffs = sorted({k for n, e in exact.items() for k in set(e) | set(want[n]) if e.get(k) != want[n].get(k)})

    pair = C.compare_pair(base, head, config)
    ctl = C.compare_pair(head, control, config)
    other = C.compare_pair(head, head_other, config) if head_other else None
    eob = eob_links(base, head)
    term = terminology_check({n: r for n, r in runs.items() if n != "control"})
    figures = figures_check(runs, versions, published)
    figures_ok = all(f["status"] == "reproduced" for f in figures)
    source = new_source(base, head, control, explained.get("new_source"))

    items = []

    def varies_in_control(rel_key: str, columns: list[str] | None) -> bool:
        t = ctl["gold"]["tables"].get(rel_key)
        if not t or t["equal"]:
            return False
        return columns is not None and set(columns) <= set(t.get("differing_columns") or [])

    def same_both_sides(key: str) -> bool:
        if other is None:
            return True
        t = other["gold"]["tables"].get(key, {})
        return t.get("equal", False) or varies_in_control(key, t.get("differing_columns"))

    gold_verdict = {}
    for key, t in pair["gold"]["tables"].items():
        rel, cols = relation(key), t.get("differing_columns")
        if t["equal"] or rel in ("quality_history", "quality_runs"):
            continue  # the quality relations are compared item by item below
        k = klass(rel)
        item = {"section": "gold", "item": key, "class": k, "differing_columns": cols, "missing_in": t.get("missing_in")}
        if k in ("E", "T") and rel in IDENTITY:
            conds = {"(a) in the dbt lineage": True, "(b) same on both sides": same_both_sides(key),
                     "(c) published figures reproduced": figures_ok}
            if rel == "terminology_code_check":
                conds["same-input terminology equivalence"] = term["passed"]
                conds["its input EOBs linked to identity"] = eob["passed"]
            elif rel in EOB_KEYS:
                conds["unchanged EOBs identical, every other EOB linked to identity"] = eob["passed"]
            elif k == "T":
                conds["no same-input check for this relation: must be identical"] = False
            item["verdict"] = "expected" if all(conds.values()) else "regression"
            item["conditions"] = conds
        elif k == "T":
            item["verdict"] = "regression"
        elif varies_in_control(key, cols):
            item["verdict"] = "run-to-run variation"
        elif t.get("missing_in") == "reference" and f"gold.{rel}" in new_x:
            item["verdict"], item["explanation"] = "explained", f"new in head: {new_x[f'gold.{rel}']}"
        elif source.get("passed") and key in (source["relation"], rel) and rel == source["relation"].split(".")[-1]:
            item["verdict"] = "explained"
            item["explanation"] = (f"{source['cause']} (rows of {', '.join(source['sources'])} only in head; every other "
                                   f"row equal on {', '.join(source['compared_columns'])})")
        else:
            why = next((r for pat, r in free_x.items() if re.search(pat, f"gold {rel}")), None)
            item["verdict"], item["explanation"] = ("explained", why) if why else ("regression", None)
        gold_verdict[rel] = item["verdict"]
        items.append(item)

    bm, hm = quality_metrics(base) or {}, quality_metrics(head) or {}
    metric_net = len(set(hm) - set(bm)) - len(set(bm) - set(hm))
    for name, c in pair["counts"]["differences"].items():
        rel = relation(name)
        k = "Q" if name in METRIC_COUNTS else klass(rel)
        b, h = c.get("reference"), c.get("adapted")
        detail = None
        if source.get("passed") and name in (source["log"], source["relation"]):
            want = source["new_runs"] if name == source["log"] else source["new_rows"]
            verdict = "explained" if _delta(b, h) == want else "regression"
            detail = (f"{source['cause']} (delta {_delta(b, h)}; the new source's "
                      f"{'runs' if name == source['log'] else 'rows'}: {want})")
        elif name in new_x:
            ok = b is None and h is not None
            verdict, detail = ("explained", new_x[name]) if ok else ("regression", f"expected only in head: {new_x[name]}")
        elif name in METRIC_COUNTS:
            verdict = "explained" if _delta(b, h) == metric_net else "regression"
            detail = f"one row per metric: delta {_delta(b, h)}; metrics added minus removed: {metric_net}"
        elif rel in gold_verdict and k in ("E", "T"):
            verdict, detail = gold_verdict[rel], "as its relation"
        elif k == "E":
            verdict = "expected" if figures_ok else "regression"
        elif name in ctl["counts"]["differences"]:
            verdict = "run-to-run variation"
        else:
            why = next((r for pat, r in free_x.items() if re.search(pat, f"count {name}")), None)
            verdict, detail = ("explained", why) if why else ("regression", None)
        items.append({"section": "counts", "item": name, "class": k, "verdict": verdict, "explanation": detail,
                      "values": {"base": b, "head": h}})

    ctl_paths = {f"{r} {p}" for r, x in ctl["reports"]["reports"].items() for p in (x.get("difference_paths") or [])}
    for rep, x in pair["reports"]["reports"].items():
        if rep == CHECKS:
            continue  # compared check by check in quality_items
        for p in x.get("difference_paths") or ([] if x["equal"] else ["(missing)"]):
            key = C.normalized(f"{rep} {p}")
            e = next((v for pat, v in reports_x.items() if re.search(pat, key)), None)
            if f"{rep} {p}" in ctl_paths:
                k, verdict, why = "R", "run-to-run variation", None
            elif e:
                k, why = e.get("class", "R"), e["cause"]
                verdict = {"identity": "expected" if figures_ok else "regression", "release": "explained"}[e["kind"]]
            else:
                k, verdict, why = "R", "regression", None
            items.append({"section": "reports", "item": key, "class": k, "verdict": verdict, "explanation": why})

    opened = [(re.compile(e["area"]), re.compile(e["metric"])) for e in explained.get("open", [])
              if side in e.get("sides", ["reference", "adapted"])]
    if explained.get("slot_gate"):  # judged by the gate below, on every run, not by the difference
        opened.append((re.compile(explained["slot_gate"]["area"]), re.compile(explained["slot_gate"]["metric"])))
    items += [i for i in quality_items(base, head, control, explained, eob, source,
                                       {"base": versions.get("base"), "head": versions.get("head")}, measurements)
              if not (i["section"] == "quality metric" and any(
                  a.search(i["item"].split(" / ")[0]) and m.search(i["item"].split(" / ")[1]) for a, m in opened))]
    other = "reference" if side == "adapted" else "adapted"
    sides = {"base": side, "head": side, "control": "reference", "head_other": other, "side_control": side}
    items += open_items(checked, sides, {**versions, "side_control": versions["head"]}, explained, side)
    if loader_tables is None:
        try:
            loader_tables = cdc_tables()
        except (OSError, LookupError, SyntaxError):
            loader_tables = None  # missing evidence: the gate fails
    gate = slot_gate_item(checked, sides, {**versions, "side_control": versions["head"]}, explained, same_data,
                          loader_tables)
    if gate:
        items.append(gate)

    failing = [i for i in items if i["verdict"] in ("regression", "unexplained")]
    investigate = [f for f in figures if f["status"] == "investigate"]
    steps_ok = pair["steps"]["equal"] and ctl["steps"]["equal"] and not pair["steps"].get("failed")
    v2 = {} if measurements is None else {"accepted_changes": sorted(k for k, c in measurements.items() if c == "accepted change")}
    return {"side": side, "method": 1 if measurements is None else 2, **v2, "versions": versions, "lineage": {"upstream": LINEAGE["upstream"], "models": len(IDENTITY)},
            "same_data": same_data, "data_differences": data_diffs,
            "items": items, "identity_figures": figures, "eob_identity_link": eob, "terminology_equivalence": term,
            "steps": {"base": pair["steps"], "control": ctl["steps"]},
            "regressions": [i["item"] for i in failing if i["verdict"] == "regression"],
            "pending": [i["item"] for i in failing if i["verdict"] == "unexplained"],
            "investigate": [f["run"] for f in investigate],
            "passed": same_data and not failing and not investigate and steps_ok}


def result(r: dict) -> str:
    if not r["passed"]:
        return "NOT SHOWN FREE OF REGRESSION"
    if r.get("method") != 2:
        return "NO REGRESSION"
    return "NO REGRESSION OF DATA, COUNTS, QUALITY OR BEHAVIOUR" + (
        "; PERFORMANCE: ACCEPTED CHANGES" if r["accepted_changes"] else "")


def markdown(r: dict) -> str:
    v = r["versions"]
    lines = [f"# Regression report ({r['side']} side): {v['base']} pipeline against {v['head']}", "",
             (f"Result: **{result(r)}** (measured): "
             f"{len(r['regressions'])} regression(s), {len(r['pending'])} pending, "
             f"{len(r['investigate'])} run(s) off the published figures."), "",
             *(["Method 2 (tools/regression/method.json): times, memory and sizes are judged in the measurements report. "
                + (f"Accepted changes, not absence of a performance regression: {', '.join(r['accepted_changes'])}. "
                   if r["accepted_changes"] else "")
                + "Inconclusive measurements are no evidence of equal performance.", ""] if r.get("method") == 2 else []),
             "Same data on every run (initial dataset, change batch parameters, legacy tables after the batch): "
             + ("**yes**." if r["same_data"] else "**NO**: " + ", ".join(r["data_differences"][:20])), "",
             (f"Identity lineage: {r['lineage']['models']} models, `dbt ls` on {r['lineage']['upstream']['tag']} "
             "(tools/regression/lineage.json)."), "",
             "## Upstream's published identity figures (1x, seed 42, original names)", "",
             "| Run | Version | Status | Differences |", "|---|---|---|---|"]
    for f in r["identity_figures"]:
        lines.append(f"| {f['run']} | {f['version']} | {f['status']} | "
                     f"{json.dumps(f.get('differences') or f.get('detail') or '-')} |")
    t = r["terminology_equivalence"]
    lines += ["", "## Terminology check on the same tables (upstream's terminology-equivalence)", "",
              f"Passed: **{'yes' if t['passed'] else 'NO'}**.", "",
              "| Run | Present | Equal | Other model version | Rows (other / this) | Aggregate (other / built) |",
              "|---|---|---|---|---|---|"]
    for n, x in t["runs"].items():
        rows, agg = x.get("rows") or {}, x.get("aggregate") or {}
        lines.append(f"| {n} | {x.get('present')} | {x.get('equal', '-')} | {x.get('base_ref', '-')} | "
                     f"{rows.get('base', '-')} / {rows.get('head', '-')} | {agg.get('base', '-')} / {agg.get('built', '-')} |")
    e = r["eob_identity_link"]
    lines += ["", "## ExplanationOfBenefit: identity link, key by key", ""]
    if not e.get("available"):
        lines.append(f"Not available: {', '.join(e.get('missing', []))}.")
    else:
        lines += [f"Passed: **{'yes' if e['passed'] else 'NO'}**. EOBs that differ: {e['changed_eobs']} "
                  f"({e['only_in_head']} only in {v['head']}, {e['only_in_base']} only in {v['base']}, "
                  f"{e['content']} changed); unlinked: {len(e['unlinked'])}; rows of unchanged EOBs that differ: "
                  + ", ".join(f"`{k}` {n}" for k, n in e["unconfined_rows"].items()) + ".", "",
                  "| EOB | Cardholder | Change | member_xref base | member_xref head | Linked |", "|---|---|---|---|---|---|"]
        for k in e["keys"]:
            mb, mh = k["member_xref"]["base"], k["member_xref"]["head"]
            lines.append(f"| `{k['eob_id']}` | `{k['cardholder_id']}` | {k['change']} | {mb['member_id']} ({mb['status']}) | "
                         f"{mh['member_id']} ({mh['status']}) | {'yes' if k['linked'] else '**NO**'} |")
    for o in [i for i in r["items"] if i["section"] == "open item"]:
        lines += ["", f"## Open item: `{o['item']}` (pending on every run)", "", o["explanation"], "",
                  "| Run | Side | Version | Reading (peak) | Raw observations |", "|---|---|---|---|---|"]
        for x in o["readings"]:
            raw = x["raw"] if x["raw"] is not None else x["raw_error"]
            lines.append(f"| {x['run']} | {x['side']} | {x['version']} | {json.dumps(x['reading'])} | `{json.dumps(raw)}` |")
        lines.append(f"\nDistinct readings across these runs: {o['distinct_readings']}.")
    for o in [i for i in r["items"] if i["section"] == "slot gate"]:
        lines += ["", f"## Slot gate: `{o['item']}` ({'conditions met' if o['verdict'] == 'diagnostic' else '**NOT MET**'})",
                  "", o["explanation"], "",
                  ("| Run | Side | Version | Reading (diagnostic) | Slot start | Confirmed before | Consumed | "
                  "Confirmed after | Backlog loader | Backlog probe | Same point | Confirmed after sync 2 |"),
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for x in o["readings"]:
            p, c = x["positions"], x["conditions"]

            def mark(k, c=c):
                return "yes" if c[k]["passed"] else f"**NO**: {c[k]['detail']}"
            lines.append(f"| {x['run']} | {x['side']} | {x['version']} | {json.dumps(x['reading'])} | {p.get('slot start')} | "
                         f"{p.get('confirmed before')} | {p.get('consumed')} | {p.get('confirmed after')} | "
                         f"{p.get('backlog, loader')} | {p.get('backlog, probe at C')} | {mark(W.SLOT_GATE[0])} | "
                         f"{mark(W.SLOT_GATE[1])} |")
        lines.append(f"\nDistinct readings across these runs (diagnostic): {o['distinct_readings']}.")
    for title, cls in (("E: identity, expected", "E"), ("T: no output change expected", "T"),
                       ("Q: quality metadata, item by item", "Q"), ("R: everything else", "R")):
        rows = [i for i in r["items"] if i["class"] == cls]
        lines += ["", f"## {title} ({len(rows)})", ""]
        if not rows:
            lines.append("No difference.")
            continue
        lines += ["| Section | Item | Verdict | Detail |", "|---|---|---|---|"]
        for i in rows:
            detail = i.get("explanation") or (json.dumps(i["conditions"]) if i.get("conditions") else None) \
                or ", ".join(i.get("differing_columns") or []) or i.get("missing_in") or ""
            vals = i.get("values")
            if vals and cls == "Q":
                detail = f"{detail} [{vals['base']} → {vals['head']}]"
            lines.append(f"| {i['section']} | `{i['item']}` | {i['verdict']} | {detail} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for a in ("base", "head", "control"):
        ap.add_argument(f"--{a}", type=Path, required=True)
    ap.add_argument("--head-other", type=Path)
    ap.add_argument("--side-control", type=Path, help="a second run of the pinned release on this side (D-53)")
    ap.add_argument("--side", choices=["reference", "adapted"], required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--method", type=int, choices=[1, 2], default=1, help="tools/regression/method.json")
    ap.add_argument("--measurements", type=Path, help="method 2: measurements.json of measurements.py")
    args = ap.parse_args(argv)
    lock = json.loads((ROOT / "upstream.lock").read_text())
    head_v, base_v = lock["pinned"]["version"], lock["previous_pins"][0]["version"]
    versions = {"base": base_v, "head": head_v, "control": head_v, "head_other": head_v}
    if (args.method == 2) != bool(args.measurements):
        ap.error("--method 2 and --measurements go together")
    measured = None
    if args.measurements:
        doc = C.load_json(args.measurements) or {}  # missing or unreadable: every measurement stays unexplained
        measured = {i["item"]: i["class"] for i in doc.get("items", [])}
    r = classify(args.base, args.head, args.control, args.head_other, args.side, versions, args.side_control,
                 measurements=measured)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "regression.json").write_text(json.dumps(r, indent=2, default=str) + "\n")
    (args.out / "regression.md").write_text(markdown(r))
    print(markdown(r))
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
