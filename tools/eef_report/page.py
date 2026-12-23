"""The HTML report: one file, no script, no external reference, readable offline and in print."""

from __future__ import annotations

import base64
import hashlib
import statistics
from html import escape

from tools.eef_report import NAME, VERSION
from tools.eef_report.figures import Figure, counts, dbt_kinds, dur, outlived, recovered, rows_by_step, tasks, value

CSS = """
:root{color-scheme:light}*{box-sizing:border-box}
body{margin:0;font:16px/1.55 "DejaVu Sans",Verdana,sans-serif;color:#191919;background:#fff}
a{color:#1b62b3}nav{position:fixed;top:0;left:0;bottom:0;width:250px;overflow:auto;padding:24px 16px;background:#f6f6f6;border-right:1px solid #e7e7e7;font-size:13.5px}
nav strong{display:block;margin-bottom:12px}nav a{display:block;padding:5px 8px;text-decoration:none;color:#191919;border-radius:4px}nav a:hover{background:#e7e7e7}
main{margin-left:250px;padding:32px 40px 80px;max-width:1080px}h1{font-size:28px;line-height:1.25;margin:0 0 6px}
h2{font-size:21px;margin:56px 0 10px;padding-top:12px;border-top:1px solid #c2c2c2}h3{font-size:16px;margin:26px 0 6px}
p{max-width:75ch}.meta{color:#666;font-size:13.5px}.banner{border:2px solid #dc3c3d;padding:10px 14px;font-weight:bold}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:22px 0}
.tile{border:1px solid #e7e7e7;border-radius:6px;padding:12px 14px}.tile b{display:block;font-size:23px;line-height:1.3}.tile span{display:block;font-size:13px;color:#666}
.tile .badge{display:inline-block;font-size:11.5px}.badge{display:inline-block;margin-top:6px;border:1px solid #c2c2c2;border-radius:10px;padding:0 9px;font-size:11.5px;color:#444}
figure{margin:22px 0}figure svg{width:100%;height:auto;display:block;border:1px solid #e7e7e7;border-radius:6px}
details{margin:6px 0 0;font-size:13.5px}summary{cursor:pointer;color:#1b62b3}.scroll{overflow-x:auto}
table{border-collapse:collapse;margin:10px 0;font-size:13.5px}th,td{text-align:left;vertical-align:top;padding:6px 12px 6px 0;border-bottom:1px solid #e7e7e7}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}code{font-size:12.5px;overflow-wrap:anywhere}
.src{list-style:none;padding:0;font-size:13px}.src li{padding:8px 0;border-bottom:1px solid #e7e7e7}
@media(max-width:900px){nav{position:static;width:auto}main{margin:0;padding:20px 16px}}
@media print{nav,details{display:none}main{margin:0;padding:0}figure{break-inside:avoid}}
"""


COVERAGE_KEYS = ("layer", "models", "models_documented_pct", "models_tested_pct", "columns", "columns_documented_pct", "columns_tested_pct")


def cell(v) -> str:
    n = isinstance(v, (int, float)) and not isinstance(v, bool)
    return f'<td class="n">{v:,}</td>' if n else f"<td>{escape(str(v))}</td>"


def table(rows: list[list]) -> str:
    first = rows[1] if len(rows) > 1 else []
    num = [isinstance(v, (int, float)) and not isinstance(v, bool) for v in first] + [False] * len(rows[0])
    head = "".join(f'<th{" class=n" if n else ""}>{escape(str(h))}</th>' for h, n in zip(rows[0], num, strict=False))
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>' + "".join(
        "<tr>" + "".join(cell(v) for v in r) + "</tr>" for r in rows[1:]) + "</tbody></table></div>"


def p(text: str) -> str:
    return f"<p>{escape(text)}</p>"


def fig(figs: dict[str, Figure], fid: str, absent: str = "") -> str:
    if fid not in figs:
        return p(absent) if absent else ""
    g = figs[fid]
    return f'<figure id="fig-{fid}">{g.svg}<details><summary>Data table: {escape(g.title)}</summary>{table(g.table)}</details></figure>'


def tiles(f: dict, booked: dict | None) -> str:
    sim, done, wl = f["simulated"], tasks(f), value(f, "campaign.workload_seconds")
    k = lambda c: "simulated" if sim else c
    out = [("Outcome", "Passed" if f["outcome"] == "success" else "Failed", f"stopped at: {f['editorial']['reached']}" if f["outcome"] != "success" else "functional success, audited clean" if f["clean"] else "", k("measured"))]
    if f.get("jobs"):
        a, b = min(j["created_at"] for j in f["jobs"]), max(j["completed_at"] for j in f["jobs"])
        from tools.eef_report.figures import ts
        out.append(("Dispatch to end", dur((ts(b) - ts(a)).total_seconds()), "approval wait included", k("measured")))
    if done:
        out.append(("Tasks succeeded", f"{sum(t['ok'] for t in done)} of {len(done)}", f"started; {dur(wl)} of workload" if wl else "started", k("measured")))
    if f["dbt"]:
        d = f["dbt"][-1]
        kinds = dbt_kinds(f)
        out.append(("dbt tests passed", f"{kinds['tests_passed']} of {kinds['tests']}", f"{d['warn']} warned, {d['error']} failed; {kinds['built']} models and seeds built", "measured") if kinds
                   else ("dbt results passed", f"{d['pass']} of {d['total']}", "tests, models and seeds, not split", k("measured")))
    if rows_by_step(f):
        n = sum(x["rows"] for x in f["workload"]["loaded"] if x["source"] == "synthea")
        if n:
            out.append(("FHIR resources loaded", f"{n:,}", "recovered from the task log", "measured"))
    c = f["completeness"]
    out.append(("Required indicators", f"{c['satisfied']} of {c['required']}", "recorded", k("measured")))
    if booked:
        out.append(("Cost, booked", f"USD {booked['estimated_usd']:.2f}", "includes the time until recovery" if outlived(f) else "rounded up from the measured hours", k("estimated")))
    res = f["infrastructure"]["residual_at_audit"]
    if res is not None:
        out.append(("AWS objects left", f"{res}", "at the campaign's own audit", k("measured")))
    return '<div class="tiles">' + "".join(f'<div class="tile"><span>{escape(a)}</span><b>{escape(b)}</b><span>{escape(c_)}</span>'
                                          f'<span class="badge">{d}</span></div>' for a, b, c_, d in out) + "</div>"


def summary(f: dict) -> str:
    e, i = f["editorial"], f["infrastructure"]
    if f["simulated"]:
        return p("This is the collector's offline fixture. It shows how the report presents a run; no AWS service was called and no figure below describes a real one.")
    if f["outcome"] == "success":
        made = sum((i["created"] or {}).values())
        text = [(f"{f['version']} is the first candidate to complete C1-smoke: infrastructure created, the whole workload run, evidence exported, and "
                f"everything removed. Terraform created {made} resources and removed {sum((i['removed'] or {}).values())}; the campaign's audit found {i['residual_at_audit']} AWS objects left."),
                "It is one execution at 1x scale. It shows that the implementation works on AWS; it does not show that results are equivalent to upstream, how much they vary, or how the design behaves at larger scale."]
    else:
        made = i["created"]
        text = [f"{f['version']} failed. It reached: {e['reached']}. Cause: {e['cause']}. Correction for the next candidate: {e['correction']}.",
                ("Terraform created no resource." if not sum((made or {}).values()) else f"Terraform created {sum(made.values())} resources. ")
                + (f"The campaign's own audit found {i['residual_at_audit']} AWS objects left; the recovery workflow removed them and its check ended \"{i['recovery_verdict']}\"."
                   if i["residual_at_audit"] and i["recovery_verdict"] else f"The audit found {i['residual_at_audit']} left." if i["residual_at_audit"] is not None and sum((made or {}).values()) else "")]
    return "".join(p(t.strip()) for t in text)


def step_table(f: dict) -> str:
    rows, by, pub = [["step", "outcome", "container run, s", "step's own work, s", "rows loaded", "MB published"]], rows_by_step(f), value(f, "data.artifacts_published") or {}
    for t in tasks(f):
        rows.append([t["label"], "ok" if t["ok"] else "failed", t["run"] if t["run"] is not None else "not recorded", t["work"] if t["work"] is not None else "not recorded",
                     by.get(t["step"], "–") if t["ok"] else "–", round(pub[t["step"]]["bytes"] / 1e6, 1) if t["ok"] and t["step"] in pub else "–"])
    note = "" if by else p("Rows per load are not available: no task log of this run with load lines was preserved, or no load ran.")
    return "<h3>Duration and volume by step</h3>" + table(rows) + note


def dbt_section(f: dict, figs: dict) -> str:
    if not f["dbt"]:
        return p("Not applicable: this run stopped before dbt.")
    d, w = f["dbt"][-1], f.get("workload")
    out = fig(figs, "dbt-warnings", f"{d['pass']} of {d['total']} passed, {d['warn']} warnings, {d['error']} errors. The names of the tests that warned are not available: no task log was preserved.")
    k = dbt_kinds(f)
    if k:
        out += "<h3>What dbt counted</h3>" + table([["kind", "results", "passed", "warned", "failed"], ["Data tests", k["data_tests"], k["data_tests"] - d["warn"], d["warn"], 0],
            ["Unit tests", k["unit_tests"], k["unit_tests"], 0, 0], ["All tests", k["tests"], k["tests_passed"], d["warn"], 0], ["Models built", k["models"], k["models"], 0, 0],
            ["Seeds loaded", k["seeds"], k["seeds"], 0, 0], ["dbt's own total", d["total"], d["pass"], d["warn"], d["error"]]])
    if w and w["dbt_coverage"]:
        out += "<h3>Documentation and test coverage</h3>" + table([["layer", "models", "models documented, %", "models tested, %", "columns", "columns documented, %", "columns tested, %"]]
                                                               + [[c[k] for k in COVERAGE_KEYS] for c in w["dbt_coverage"]])
        out += p("Every model has a test, but only about a quarter to a third of the columns do. This is upstream's own coverage report.")
    if w and "legacy.member_rows" in w["facts"]:
        x = w["facts"]
        out += "<h3>Generated source data</h3>" + table([["source", "content"],
            ["Legacy payer database", (f"{x['legacy.member_rows']:,} member rows ({x['legacy.duplicate_members']} injected duplicates), {x['legacy.providers']} providers, {x['legacy.claims']:,} claims, "
             f"{x['legacy.claim_lines']:,} claim lines ({x['legacy.orphan_claim_lines']} injected orphans), {x['legacy.prior_auths']:,} prior authorizations")],
            ["Pharmacy benefit feed", f"{x['pbm.cardholders']:,} cardholders, {x['pbm.pharmacies']} pharmacies, {x['pbm.claims']:,} claims"],
            ["Synthea", (f"{x['synthea.version']}, seed {x['synthea.seed']}, population {x['synthea.population_requested']}, {x['synthea.location']}: {x['synthea.patients_total']} patients "
             f"({x['synthea.patients_alive']} alive, {x['synthea.patients_deceased']} deceased)")]])
    return out


def effort(fs: list[dict], ci: dict) -> str:
    camp, pub = ([g for g in ci["gated"] if g["workflow"] == w] for w in ("campaign", "publish"))
    done = {c["mode"]: 0 for c in ci["cleanup"]}
    for c in ci["cleanup"]:
        done[c["mode"]] += 1
    pr, cc = ci["pull_requests"], ci["ci_conclusions"]
    rows = [["item", "value", "class", "what it is"],
            ["Attempts until the first success", len(fs), "measured", "six stopped, each with a different cause"],
            ["Causes of the stops, by layer", ", ".join(f"{k} {v}" for k, v in _count(f["editorial"]["layer"] for f in fs if f["editorial"]["layer"]).items()), "measured", "from the record of each attempt"],
            ["Environment approvals", sum(g["approvals"] for g in ci["gated"]), "measured", f"{sum(g['approvals'] for g in camp)} for campaigns, {sum(g['approvals'] for g in pub)} for image publications"],
            ["Approval wait, median (elapsed)", dur(statistics.median(g["approval_wait_s"] for g in ci["gated"])), "measured", f"longest {dur(max(g['approval_wait_s'] for g in ci['gated']))}; includes seconds of queue; not review time"],
            ["Recovery dispatches", len(ci["cleanup"]), "measured", ", ".join(f"{k} {v}" for k, v in sorted(done.items())) + "; all started by a person"],
            ["Pull requests merged", pr["merged"], "measured", f"{pr['closed_unmerged']} closed without merging; whole project, not only C1"],
            ["Pull request open to merge, median (elapsed)", f"{pr['open_to_merge_h_median']} h", "measured", f"90th percentile {pr['open_to_merge_h_p90']} h; calendar time, not work"],
            ["CI runs", sum(cc.values()), "measured", ", ".join(f"{k} {v}" for k, v in sorted(cc.items())) + "; some cancellations are superseded runs"],
            ["Hours worked", "not available", "unavailable", "never recorded; no elapsed time in this report stands for them"],
            ["Owner's review time", "not available", "unavailable", "only the approval waits were recorded"],
            ["AI assistant time and cost", "not available", "unavailable", "not recorded in the repository or the evidence"]]
    return table(rows)


def _count(xs) -> dict:
    out: dict = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def gaps(f: dict) -> str:
    rec = recovered(f)
    rows = [["indicator", "in the original report", "now", "how recovered, or the reason the original gives"]]
    for name, i in sorted(f["indicators"].items()):
        if i["classification"] in ("not_available", "not_applicable"):
            rows.append([name, i["classification"].replace("_", " "), rec.get(name, "unchanged"),
                         "preserved task log, allowlisted lines" if name in rec else "; ".join(i["limitations"])])
    if f["original_release_label"] != f["version"]:
        rows.append(["release label", f["original_release_label"], f["version"], "the tag the candidate check verified"])
    return table(rows) if len(rows) > 1 else p("None.")


def sources(f: dict) -> str:
    return "<ul class=\"src\">" + "".join(f'<li><code>{escape(s["path"])}</code><br>SHA-256 <code>{s["sha256"]}</code><br>{escape(s["check"])}</li>'
                                          for s in f["sources"]) + "</ul>"


def report(f: dict, run: list[Figure], history: tuple[list[dict], dict, list[Figure]] | None, booked: dict | None = None) -> str:
    figs = {g.id: g for g in run + (history[2] if history else [])}
    never = "Not available: "
    secs = [("summary", "Executive summary", summary(f) + tiles(f, booked)),
            ("timeline", "Timeline", fig(figs, "timeline", never + "there is no job timeline for this run.")),
            ("steps", "Duration and volume by step", fig(figs, "steps", "Not applicable: no task started in this run.") + (step_table(f) if tasks(f) else "")
             + fig(figs, "loads") + fig(figs, "memory")),
            ("infrastructure", "Infrastructure", fig(figs, "infrastructure", "Not applicable: this run stopped at the Terraform plan and created nothing.")
             + (("<h3>Three different counts</h3>" + table(counts(f))) if counts(f) else "")),
            ("architecture", "Architecture exercised", fig(figs, "architecture", "Nothing to draw: the evidence has no record of created resources per type.")),
            ("quality", "Data quality and dbt", dbt_section(f, figs)),
            ("fhir", "FHIR volume", fig(figs, "fhir", never + "no load-fhir output of this run was preserved, or the run stopped before it. The value is not zero; it is unknown.")),
            ("costs", "Costs", fig(figs, "cost-run", never + "no infrastructure hours or rate were recorded.") + fig(figs, "cost-service") + fig(figs, "cost-history")),
            ("coverage", "EEF indicator coverage", fig(figs, "coverage"))]
    if history:
        fs, ci, _ = history
        secs += [("attempts", "Evolution of the seven attempts", fig(figs, "attempts") + "<h3>Cause and correction</h3>" + table(
                    [["version", "reached", "cause", "correction"]] + [[x["version"], x["editorial"]["reached"], x["editorial"]["cause"] or "none: success", x["editorial"]["correction"] or "–"] for x in fs])),
                 ("effort", "Engineering effort, rework and interventions", p("Human effort was not measured. This section has counts of events and elapsed times; neither is hours worked.") + effort(fs, ci) + fig(figs, "rework")),
                 ("cicd", "CI/CD evolution", fig(figs, "ci-evolution") + fig(figs, "campaign-time"))]
    limits = ["Equivalence with upstream: NOT SHOWN EQUIVALENT. C1 does not compare results with the reference.",
              "Repeatability: not shown. There is one complete execution, so no figure here has a variance.",
              "Scale, latency and concurrency: not measured. They belong to C2 and C3, which are not authorized.",
              "Provisioned and not exercised: the incremental CDC refresh, the scale benchmark and the task definitions of the SMART flows. Not provisioned: the API and dashboard services.",
              "Not collected: CPU use, database metrics, total container memory. Only the peak RSS of single processes is known.",
              "Billed cost: " + ("provisional, and only as one amount for rc.3 and rc.4 together." if (booked or {}).get("billing") == "provisional" else "pending.")
              + " Every amount for this run alone is an estimate at gross list price.",
              "Synthetic data only. Nothing here claims HIPAA, CMS or production readiness."]
    if not f["simulated"] and f["outcome"] != "success":
        limits[1] = "This run failed: figures describe only what ran before the stop."
    secs += [("gaps", "Gaps: recovered and remaining", gaps(f)),
             ("limitations", "Limitations and what is not proven", "<ul>" + "".join(f"<li>{escape(x)}</li>" for x in limits) + "</ul>"),
             ("method", "Method and sources", p("Measured: read from a record of the run. Estimated: a quantity times a price or a model rate. Simulated: from the offline fixture. "
              "Unavailable: not recorded, never drawn as zero. Not applicable: outside this campaign's scope. "
              "Units: memory in MiB (1,048,576 bytes), data volume in MB (1,000,000 bytes).")
              + p(f"Derived document, made by {NAME} {VERSION} from the preserved evidence. The original report, manifest and checksums are unchanged. "
                  "Each source below was checked against the checksum file named next to it.") + sources(f))]
    style = base64.b64encode(hashlib.sha256(CSS.encode()).digest()).decode()
    title = f"{f['campaign']} on AWS, {f['version']}"
    nav = "".join(f'<a href="#{i}">{escape(t)}</a>' for i, t, _ in secs)
    body = "".join(f'<section id="{i}"><h2>{escape(t)}</h2>{b}</section>' for i, t, b in secs)
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'sha256-{style}'\">"
            f"<title>{escape(title)}</title><style>{CSS}</style></head><body><nav><strong>{escape(title)}</strong>{nav}</nav><main>"
            f"<h1>{escape(title)}</h1><p class=\"meta\">EEF derived technical report. Deployment {escape(f['deployment_id'])}, run {escape(f['run_id'])}. "
            f"Generator {NAME} {VERSION}.</p>" + ('<p class="banner">SIMULATED: fixture data, not evidence of an AWS run.</p>' if f["simulated"] else "")
            + body + "</main></body></html>\n")
