"""The figures. Each takes the extracted facts and returns a Figure (SVG and its data table), or
None when the evidence for it does not exist: nothing is drawn from an absent value."""

from __future__ import annotations

import datetime as dt
import statistics
from dataclasses import dataclass
from pathlib import Path

from tools.eef_report import svg
from tools.eef_report.svg import (
    AQUA,
    BAD,
    BLUE,
    GOOD,
    GRAY,
    INK,
    MARGIN,
    MUTED,
    ORANGE,
    PALE,
    SMALL,
    WARN,
    Fig,
    W,
    hbars,
    num,
    width,
)

ROOT = Path(__file__).resolve().parents[2]
STEP_OF_STATE = {"Seed": "seed", "Pbm": "pbm", "Synthea": "synthea", "CdcSync": "cdc-sync", "LoadFhir": "load-fhir",
                 "LoadPbm": "load-pbm", "LoadTerminology": "load-terminology", "ViewsCheck": "views-check",
                 "DbtBuild": "dbt-build", "DbtCoverage": "dbt-coverage", "FhirClients": "fhir-clients"}
MACHINES = ("prepare", "lakehouse-full-refresh", "smart-key-writer", "legacy-cdc-refresh", "scale-benchmark")
STAGES = (("preflight", "Preflight"), ("deploy", "Deploy"), ("smoke", "Workload"), ("export", "Export"),
          ("destroy", "Destroy"), ("audit", "Audit"))
FAMILIES = (("Network", ("aws_vpc", "aws_subnet", "aws_security_group", "aws_default_security_group", "aws_route",
                         "aws_internet_gateway")),
            ("IAM roles and policies", ("aws_iam_",)), ("S3 buckets and settings", ("aws_s3_",)),
            ("CloudWatch log groups", ("aws_cloudwatch_",)), ("ECS cluster and task definitions", ("aws_ecs_",)),
            ("Secrets Manager", ("aws_secretsmanager_",)), ("RDS PostgreSQL", ("aws_db_",)),
            ("Step Functions", ("aws_sfn_",)), ("SNS topic", ("aws_sns_",)), ("Terraform guards (no cloud resource)", ("terraform_",)))


@dataclass
class Figure:
    id: str
    title: str
    svg: str
    table: list[list]
    cls: str


def kind(f: dict, cls: str = "measured") -> str:
    """A simulated run has only simulated figures, whatever the record says it stands for."""
    return "simulated" if f.get("simulated") else cls


def ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def dur(s: float) -> str:
    return f"{s:.0f} s" if s < 100 else f"{round(s) // 60} min {round(s) % 60:02d} s"


def value(f: dict, name: str):
    return (f["indicators"].get(name) or {}).get("value")


def tasks(f: dict) -> list[dict]:
    """Every task of the run in order, with its step's own time when the logs gave it. A retried step
    has one task per attempt; the steps are matched in order."""
    left: dict[str, list] = {}
    for s in f["steps"]:
        left.setdefault(s["step"], []).append(s)
    out: list[dict] = []
    tries: dict[str, int] = {}
    for o in f["orchestration"]:
        states = {s["name"]: s for s in o["states"]}
        for t in o["tasks"]:
            step = STEP_OF_STATE.get(t["state"], t["state"])
            rec = left[step].pop(0) if left.get(step) else {}
            st = states.get(t["state"], {})
            tries[step] = tries.get(step, 0) + 1
            out.append({"machine": o["machine"], "step": step, "label": step + (f", try {tries[step]}" if tries[step] > 1 else ""), "ok": t["result"] == "TaskSucceeded", "created_at": t.get("created_at"),
                        "stopped_at": t.get("stopped_at"), "startup": t.get("startup_seconds"), "pull": t.get("pull_seconds"), "run": t.get("run_seconds"),
                        "state": st.get("seconds"), "work": rec.get("seconds"), "rss": rec.get("peak_rss_mb"),
                        "published": rec.get("artifacts_published"), "cpu": t.get("cpu"), "memory": t.get("memory")})
    return out


def rows_by_step(f: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in (f.get("workload") or {}).get("loaded", []):
        out[x["step"]] = out.get(x["step"], 0) + x["rows"]
    return out


def origin(f: dict, what: str) -> str:
    return f"{what}, run {f['run_id']} ({f['version']})"


# ---------------------------------------------------------------------------------------- one run


def timeline(f: dict) -> Figure | None:
    if not f.get("jobs"):
        return None
    t0 = min(ts(j["created_at"]) for j in f["jobs"])
    rows = []
    for j in sorted(f["jobs"], key=lambda j: j["created_at"]):
        a, b, c = (((ts(j[k]) - t0).total_seconds()) for k in ("created_at", "started_at", "completed_at"))
        ok = j["conclusion"] == "success"
        if j["name"] == "deploy":
            rows.append(("Approval wait", a, b, GRAY, True))
        if j["name"] == "benchmark":
            continue  # C1 has none: the job only records that
        color = BLUE if j["name"] in ("deploy", "destroy") else ORANGE
        if j["name"] == "smoke" and f["orchestration"]:
            for t in tasks(f):
                rows.append((t["label"], (ts(t["created_at"]) - t0).total_seconds(), (ts(t["stopped_at"]) - t0).total_seconds(),
                             AQUA, t["ok"]))
        else:
            rows.append(({"deploy": "Deploy", "smoke": "Workload"}.get(j["name"], j["name"].capitalize()), b, c, color, ok))
    end = max(r[2] for r in rows)
    fig = Fig(f"Campaign timeline, {f['version']}", f"Minutes since the dispatch, {t0:%Y-%m-%d %H:%M} UTC. Each task bar runs from the task's "
              "creation to its stop, so it includes the container's start.", kind(f))
    fig.legend([(BLUE, "Infrastructure"), (AQUA, "Data workload (one ECS task each)"), (ORANGE, "Checks, evidence and audit"),
                (GRAY, "Waiting for the approval")])
    left, right = 210, W - MARGIN - 130
    y0, scale = fig.y, (right - left) / end
    ticks = [t for t in svg.nice_ticks(end / 60, 6) if t * 60 <= end]
    for t in ticks:
        fig.line(left + t * 60 * scale, y0 - 2, left + t * 60 * scale, y0 + len(rows) * 22)
    for label, a, b, color, ok in rows:
        fig.text(left - 12, fig.y + 12, label.strip(), svg.LABEL, "end")
        fig.bar(left + a * scale, fig.y, (b - a) * scale, 15, color, f"{label.strip()}: {dur(b - a)}, from minute {a / 60:.1f}", end=False)
        fig.text(left + b * scale + 7, fig.y + 12, dur(b - a) + ("" if ok else ", failed"), SMALL, color=MUTED if ok else INK, bold=not ok)
        fig.y += 22
    fig.line(left, fig.y, right, fig.y, svg.AXIS)
    for t in ticks:
        fig.text(left + t * 60 * scale, fig.y + 15, f"{t:g}", SMALL, "middle", color=MUTED)
    fig.text(right + 10, fig.y + 15, "min", SMALL, color=MUTED)
    fig.y += 18
    table = [["row", "start, s", "end, s", "duration, s", "outcome"]] + [[r[0].strip(), round(r[1], 1), round(r[2], 1), round(r[2] - r[1], 1),
                                                                          "ok" if r[4] else "failed"] for r in rows]
    return Figure("timeline", "Campaign timeline", fig.finish(origin(f, "GitHub Actions job times and Step Functions task records"),
                  ["The approval wait runs from the deploy job's creation to its start: the owner's approval plus a few seconds of queue."]), table, kind(f))


def steps(f: dict) -> Figure | None:
    ts_ = [t for t in tasks(f) if t["startup"] is not None and t["run"] is not None]
    if not ts_:
        return None
    rows, table = [], [["task", "outcome", "container start, s", "of which image pull, s", "step's own work, s", "wrapper, s", "Step Functions, s", "total, s"]]
    for t in ts_:
        work = min(t["work"], t["run"]) if t["work"] is not None else 0
        wrap_ = t["run"] - work
        orch = max(t["state"] - t["startup"] - t["run"], 0) if t["state"] is not None else 0
        total = t["startup"] + t["run"] + orch
        rows.append({"label": t["label"] + ("" if t["ok"] else " (failed)"), "total": f"{total:.0f} s",
                     "parts": [(t["startup"], GRAY, "container start"), (work, AQUA, "step's own work"), (wrap_, BLUE, "wrapper"),
                               (orch, ORANGE, "Step Functions")]})
        table.append([t["label"], "ok" if t["ok"] else "failed", t["startup"], t["pull"],
                      t["work"] if t["work"] is not None else "not recorded", round(wrap_, 2) if t["work"] is not None else "not separable",
                      round(orch, 2) if t["state"] is not None else "not recorded", round(total, 2)])
    share = sum(min(t["work"] or 0, t["run"]) for t in ts_) / sum(sum(p[0] for p in r["parts"]) for r in rows)
    fig = Fig("Where each task's time went", f"Seconds per task. The steps' own work is {share:.0%} of the time; starting containers takes most of the rest."
              if share > 0.1 else "Seconds per task.", kind(f))
    fig.legend([(GRAY, "Container start (placement and image pull)"), (AQUA, "The step's own work"),
                (BLUE, "Wrapper (working copy, inputs, publishing)"), (ORANGE, "Step Functions hand-over")])
    hbars(fig, rows, lambda v: f"{v:.0f} s", ticks=True, unit="s")
    notes = [f"Fargate, {int(ts_[0]['cpu']) // 1024} vCPU and {int(ts_[0]['memory']) // 1024} GiB per task, one task at a time. One run: no variance is shown."]
    if any(t["work"] is None for t in ts_):
        notes.append("Where a step left no result line, its whole run time is shown as wrapper: it cannot be split.")
    return Figure("steps", "Time per task", fig.finish(origin(f, "Step Functions history, ECS task times and pdr-step results"), notes), table, kind(f))


def memory(f: dict) -> Figure | None:
    ts_ = [t for t in tasks(f) if t["rss"] is not None]
    if not ts_:
        return None
    limit = int(ts_[0]["memory"])
    top = max(t["rss"] for t in ts_)
    fig = Fig("Peak process memory per step", f"MiB, peak RSS of the largest process of each step. The highest, {top:,.0f} MiB, is {top / limit:.1%} of the task's {limit:,} MiB.", kind(f))
    hbars(fig, [{"label": t["step"], "parts": [(t["rss"], AQUA, "")]} for t in ts_], lambda v: f"{v:,.0f}", ticks=True, unit="MiB")
    return Figure("memory", "Peak process memory", fig.finish(origin(f, "pdr-step results"), [
        ("RSS of one process, not the container's total: other processes and the page cache are not in it, so the container used at least this much. "
        "The container's own figure (cgroup) was not available. CPU use was not collected.")]),
        [["step", "peak process RSS, MiB", "task memory, MiB", "RSS as % of task memory"]] + [[t["step"], t["rss"], limit, round(100 * t["rss"] / limit, 1)] for t in ts_], kind(f))


def fhir(f: dict) -> Figure | None:
    rows = sorted(((x["object"], x["rows"]) for x in (f.get("workload") or {}).get("loaded", []) if x["source"] == "synthea"), key=lambda r: -r[1])
    if not rows:
        return None
    total = sum(n for _, n in rows)
    fig = Fig(f"{total:,} FHIR resources loaded, {len(rows)} types", f"Resources per type. {rows[0][0]} is {rows[0][1] / total:.0%} of the volume. Synthetic data.", kind(f))
    hbars(fig, [{"label": n, "parts": [(v, BLUE, "")]} for n, v in rows], lambda v: f"{v:,.0f}", bar_h=13, gap=6)
    return Figure("fhir", "FHIR volume by type", fig.finish(origin(f, "load-fhir lines in the preserved task log"), [
        "Rows of the raw load; one NDJSON line is one resource. Recovered after the run: the original report shows this as unavailable."]),
        [["resource type", "resources"], *[list(r) for r in rows], ["total", total]], kind(f))


def loads(f: dict) -> Figure | None:
    by = rows_by_step(f)
    if not by:
        return None
    names = {"cdc-sync": "Legacy payer database (CDC snapshot)", "load-fhir": "FHIR clinical data (Synthea)", "load-pbm": "Pharmacy benefit feed",
             "load-terminology": "Terminology (ICD-10-CM, NDC)"}
    secs = {t["step"]: t["work"] for t in tasks(f)}
    fig = Fig(f"{sum(by.values()):,} rows loaded into the bronze layer", "Rows by source.", kind(f))
    hbars(fig, [{"label": names.get(k, k), "parts": [(v, BLUE, "")]} for k, v in by.items()], lambda v: f"{v:,.0f}")
    return Figure("loads", "Rows loaded by source", fig.finish(origin(f, "load lines in the preserved task log"), [
        "The legacy load is the initial snapshot only: no incremental change was captured."]),
        [["step", "source", "rows", "step's own work, s"]] + [[k, names.get(k, k), v, secs.get(k)] for k, v in by.items()], kind(f))


def dbt_kinds(f: dict) -> dict | None:
    """dbt's summary counts results: models and seeds built, and tests. The split, when the log gives the
    parts and they add up; every warning is a test's, because only tests can warn by name here."""
    w = f.get("workload")
    if not f["dbt"] or not w or "dbt.models" not in w["facts"]:
        return None
    d, x = f["dbt"][-1], w["facts"]
    built, tests = x["dbt.models"] + x["dbt.seeds"], x["dbt.data_tests"] + x["dbt.unit_tests"]
    if built + tests != d["total"] or d["error"] or d["skip"] or len(w["dbt_warnings"]) != d["warn"]:
        return None
    return {"built": built, "models": x["dbt.models"], "seeds": x["dbt.seeds"], "tests": tests, "data_tests": x["dbt.data_tests"],
            "unit_tests": x["dbt.unit_tests"], "tests_passed": tests - d["warn"]}


def dbt_warnings(f: dict) -> Figure | None:
    w = sorted((f.get("workload") or {}).get("dbt_warnings", []), key=lambda r: -r["rows"])
    if not w or not f["dbt"]:
        return None
    d, k = f["dbt"][-1], dbt_kinds(f)
    fig = Fig(f"dbt: {k['tests_passed']} of {k['tests']} tests passed, {d['warn']} warned, {d['error']} failed" if k else f"dbt: {d['pass']} of {d['total']} results passed",
              (f"dbt also built {k['built']} models and seeds, so its own total is {d['total']} results. " if k else "") + "Bars: rows reported by each test that warned.", kind(f))
    top, room = w[0]["rows"], W - 2 * MARGIN - 70
    for r in w:
        fig.text(MARGIN, fig.y, r["test"], svg.LABEL)
        fig.bar(MARGIN, fig.y + 7, room * r["rows"] / top, 12, ORANGE, f"{r['test']}: {r['rows']}")
        fig.text(MARGIN + max(room * r["rows"] / top, 1.5) + 7, fig.y + 17, f"{r['rows']:,}", svg.LABEL)
        fig.y += 40
    fig.y -= 14
    return Figure("dbt-warnings", "dbt warnings", fig.finish(origin(f, "dbt output in the preserved task log"), [
        "The synthetic data carries injected defects; upstream sets these tests to warn, not to fail."]),
        [["test", "rows"]] + [[r["test"], r["rows"]] for r in w], kind(f))


def family(kind: str) -> str:
    return next((n for n, prefixes in FAMILIES if kind.startswith(prefixes)), "Other")


def infrastructure(f: dict) -> Figure | None:
    i = f["infrastructure"]
    if not i["planned"]:
        return None
    phases = [("planned", BLUE), ("created", AQUA), ("removed", ORANGE)]
    s = {p: sum(i[p].values()) if i[p] is not None else None for p, _ in phases}
    say = [f"{s['planned']} planned", f"{s['created']} created" if s["created"] is not None else "created: not recorded",
           f"{s['removed']} removed by the campaign" if s["removed"] is not None else "removal not recorded per resource"]
    fig = Fig("Infrastructure: planned, created, removed", "Terraform resources by family: " + ", ".join(say) + ".", kind(f))
    fig.legend([(BLUE, "Planned (Terraform plan)"), (AQUA, "Created (apply log)"), (ORANGE, "Removed (destroy log)")])
    groups: dict[str, dict] = {}
    for p, _ in phases:
        for k, n in (i[p] or {}).items():
            groups.setdefault(family(k), {}).setdefault(p, 0)
            groups[family(k)][p] += n
    top = max(g.get("planned", 0) for g in groups.values())
    left, room = 290, W - MARGIN - 290 - 60
    y0 = fig.y
    for name in [n for n, _ in FAMILIES if n in groups] + (["Other"] if "Other" in groups else []):
        fig.text(left - 10, fig.y + 19, name, svg.LABEL, "end")
        for p, color in phases:
            if i[p] is None:
                fig.text(left + 5, fig.y + 8, "not recorded per resource", 9, color=MUTED)
            else:
                n = groups[name].get(p, 0)
                if n:
                    fig.bar(left, fig.y, room * n / top, 9, color, f"{name}, {p}: {n}")
                fig.text(left + room * n / top + 6, fig.y + 8, n, 9.5, color=MUTED)
            fig.y += 11
        fig.y += 9
    fig.line(left, y0 - 4, left, fig.y - 5, svg.AXIS)
    res = i["residual_at_audit"]
    notes = ["Terraform counts settings and policies as resources, so its total is higher than an inventory of cloud objects"
             + (f" ({sum(i['inventory_before_cleanup'].values())} found by tag before the cleanup, task records included)." if i["inventory_before_cleanup"] else "."),
             f"The campaign's own audit found {res} resource(s) left." + (" A later recovery run removed them; its independent check says: "
             + i["recovery_verdict"] + "." if i["recovery_verdict"] and res else "")]
    kinds = sorted(set(i["planned"]) | set(i["created"] or {}) | set(i["removed"] or {}))
    cell = lambda p, k: "not recorded" if i[p] is None else i[p].get(k, 0)
    return Figure("infrastructure", "Planned, created and removed", fig.finish(origin(f, "Terraform plan, apply and destroy logs, audit"), notes),
                  [["terraform type", "family", "planned", "created", "removed"], *[[k, family(k), cell("planned", k), cell("created", k), cell("removed", k)] for k in kinds],
                   ["total", "", *["not recorded" if s[p] is None else s[p] for p, _ in phases]]], kind(f))


FLOWS = "smart-"  # task definitions of the SMART flows; smart-clients is the workload's own


def components(f: dict) -> tuple[list, list, list]:
    """(state machines, workload steps, data and other), each row (name, state, evidence). States:
    used, failed, idle (provisioned and not exercised), waiting (a step that never started) and
    absent (not provisioned). Provisioned means Terraform's log names it as created."""
    names = f["infrastructure"].get("created_names") or {}
    planned = f["infrastructure"]["planned"] or {}
    status = {o["machine"]: o["status"] for o in f["orchestration"]}
    done = {t["step"]: t["ok"] for t in tasks(f)}
    loaded, inputs, published = bool(rows_by_step(f)), f.get("inputs") or {}, value(f, "data.artifacts_published") or {}

    def one(label: str, kind: str, name: str, used: str | bool, idle: str = "no use recorded") -> tuple[str, str, str]:
        if name not in names.get(kind, []):
            return label, "absent", "not provisioned"
        return (label, "used", str(used)) if used else (label, "idle", idle)

    machines = []
    for m in MACHINES:
        row = one(m, "aws_sfn_state_machine", m, "succeeded" if m in status else False, "not run")
        machines.append((m, "failed", status[m].lower()) if m in status and status[m] != "SUCCEEDED" else row)
    steps_ = [(s, "used" if done.get(s) else "failed" if s in done else "waiting",
               "ran, exit 0" if done.get(s) else "started and failed" if s in done else "not started") for s in STEP_OF_STATE.values()]
    defs = names.get("aws_ecs_task_definition", [])
    started = sorted({fam for o in f["orchestration"] for t in o["tasks"] for fam in ("pipeline", "smart-clients") if str(t.get("family", "")).endswith(f"-{fam}")})
    flows = [d for d in defs if d.startswith(FLOWS) and d != "smart-clients"]
    other = [one("RDS: legacy source", "aws_db_instance", "legacy", "seeded, read by CDC" if done.get("cdc-sync") else "seeded" if done.get("seed") else False),
             one("RDS: DuckLake catalog", "aws_db_instance", "catalog", "used by the loads and dbt" if loaded else False),
             one("S3: inputs", "aws_s3_bucket", "input", f"{inputs['files']} files, {inputs['bytes'] / 1e6:,.0f} MB" if inputs.get("files") else False),
             one("S3: lakehouse", "aws_s3_bucket", "lakehouse", f"{sum(v['bytes'] for v in published.values()) / 1e6:,.0f} MB of step output" if published else False),
             one("S3: evidence", "aws_s3_bucket", "evidence", "exported and verified" if f["stages"].get("export") == "success" else False, "no export"),
             one("Secrets: SMART client keys", "aws_secretsmanager_secret", "providers", "written by fhir-clients" if done.get("fhir-clients") else False),
             ("Task definitions: workload", "used" if started else "idle" if "pipeline" in defs else "absent",
              f"tasks started from {' and '.join(started)}" if started else "no task started" if "pipeline" in defs else "not provisioned"),
             ("Task definitions: SMART flows", "idle" if flows else "absent", f"{len(flows)} provisioned, none started" if flows else "not provisioned"),
             ("API and dashboard services", "absent" if not any(k in planned for k in ("aws_ecs_service", "aws_lb")) else "idle",
              "not in the C1 plan" if not any(k in planned for k in ("aws_ecs_service", "aws_lb")) else "planned")]
    return machines, steps_, other


def exercised(f: dict) -> tuple[int, int]:
    """(exercised, provisioned) components. The workload's steps are not components: they are tasks."""
    rows = [r for col in (components(f)[0], components(f)[2]) for r in col if r[1] != "absent"]
    return sum(r[1] in ("used", "failed") for r in rows), len(rows)


def architecture(f: dict) -> Figure | None:
    if not f["infrastructure"]["created"]:
        return None
    cols = components(f)
    fig = Fig("Architecture: provisioned and actually exercised", "AWS us-east-1. A component counts as exercised only when a record of this run shows its use.", kind(f))
    fig.legend([(AQUA, "Exercised"), (BAD, "Failed"), (GRAY, "Provisioned, not exercised"), (PALE, "Step not started, or component not provisioned (dashed)")])
    top, cw = fig.y, (W - 2 * MARGIN - 2 * 24) / 3
    for c, (head, col) in enumerate(zip(("Orchestration: Step Functions", "Workload steps: one ECS task each", "Data, secrets and services"), cols, strict=True)):
        x, y = MARGIN + c * (cw + 24), top
        fig.text(x, y + 4, head, svg.LABEL, bold=True)
        y += 14
        for name, state, why in col:
            on = state in ("used", "failed")
            fig.rect(x, y, cw, 32, "#ffffff", rx=5, stroke=svg.AXIS, tip=f"{name}: {why}", dash=state in ("absent", "waiting"))
            fig.rect(x, y, 6, 32, {"used": AQUA, "failed": BAD, "idle": GRAY}.get(state, PALE), rx=3)
            fig.text(x + 14, y + 14, name, SMALL + 0.5, bold=on, color=INK if on else MUTED)
            fig.text(x + 14, y + 27, why, 10, color=MUTED)
            y += 38
        fig.y = max(fig.y, y)
    used, n = exercised(f)
    words = {"used": "exercised", "failed": "failed", "idle": "provisioned, not exercised", "waiting": "step not started", "absent": "not provisioned"}
    return Figure("architecture", "Architecture exercised", fig.finish(origin(f, "Terraform plan and apply log, Step Functions history, task exit codes, step results, deploy and export records"), [
        f"{used} of the {n} provisioned components shown were exercised, with success or failure. Steps are tasks, not components, and are not in that count.",
        "Network, IAM and logging support every run and are only in the infrastructure figure."]),
        [["component or step", "state", "evidence"]] + [[a, words[b], c] for col in cols for a, b, c in col], kind(f))


def counts(f: dict) -> list[list] | None:
    """Three counts that are easy to take for one another."""
    i = f["infrastructure"]
    if not i["created"]:
        return None
    guards = sum(n for k, n in i["created"].items() if not k.startswith("aws_"))
    inv, (used, n) = i["inventory_before_cleanup"] or {}, exercised(f)
    ran = inv.get("task", 0)
    return [["count", "value", "what it counts"],
            ["Terraform resources created", sum(i["created"].values()),
             f"{sum(i['created'].values()) - guards} entries in AWS, many of them settings, rules or policies of another object, and {guards} checks that exist only in Terraform"],
            ["AWS objects found by tag before the cleanup", sum(inv.values()) - ran,
             f"standing objects; {ran} records of ECS tasks are left out. IAM roles are not in this inventory; objects AWS services create by themselves are"],
            ["Components exercised", f"{used} of {n}", "of the provisioned components in the architecture figure, those with a record of use"]]


CAT = {"identity": "Identity and versions", "infrastructure": "Infrastructure", "orchestration": "Orchestration", "execution": "Execution",
       "data-quality": "Data quality", "fhir": "FHIR", "performance": "Performance", "security": "Security", "costs": "Costs",
       "cleanup": "Cleanup", "audit": "Audit"}


def recovered(f: dict) -> dict[str, str]:
    """Indicators the original left unavailable, whose value the preserved task log shows."""
    from tools.evidence import workload_facts
    w = f.get("workload")
    if not w:
        return {}
    got = {"toolchain.dbt_version": w["facts"].get("dbt.version"),
           "dataset.generator": ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sorted(workload_facts.generator(w).items())) or None,
           "fhir.resources_by_type": f"{sum(workload_facts.fhir_by_type(w).values()):,} resources, {len(workload_facts.fhir_by_type(w))} types"
           if workload_facts.fhir_by_type(w) else None}
    return {k: v for k, v in got.items() if v and f["indicators"].get(k, {}).get("classification") == "not_available"}


def coverage(f: dict) -> Figure:
    rec = recovered(f)
    order = [("measured", BLUE, "Measured"), ("estimated", ORANGE, "Estimated"),
             ("simulated", AQUA, "Simulated") if f.get("simulated") else ("recovered", AQUA, "Recovered from the logs"),
             ("not_available", GRAY, "Not available"), ("not_applicable", PALE, "Not applicable to C1")]
    count = {c: dict.fromkeys([o[0] for o in order], 0) for c in CAT}
    for name, i in f["indicators"].items():
        count[i["category"]]["recovered" if name in rec else i["classification"]] += 1
    c = f["completeness"]
    fig = Fig(f"EEF indicators: {c['satisfied']} of {c['required']} required recorded", f"All {len(f['indicators'])} indicators by category and class. "
              "Coverage says what was recorded, not that the run succeeded.", kind(f, "mixed"))
    fig.legend([(o[1], o[2]) for o in order])
    hbars(fig, [{"label": CAT[k], "parts": [(v[o[0]], o[1], o[2]) for o in order]} for k, v in count.items()], lambda v: f"{v:.0f}")
    return Figure("coverage", "EEF indicator coverage", fig.finish(origin(f, "indicator records of the original package"), [
        "Recovered indicators are complementary, not required: the count of required indicators is the original one."]),
        [["category", *[o[2] for o in order]]] + [[CAT[k], *[v[o[0]] for o in order]] for k, v in count.items()], kind(f, "mixed"))


# ------------------------------------------------------------------------------------------- cost


def outlived(f: dict) -> bool:
    """The infrastructure stayed up after the run, until a recovery: the run's hours are not all its hours."""
    return bool(f["infrastructure"]["recovery_verdict"] and f["infrastructure"]["residual_at_audit"])


def service_estimate(f: dict) -> list[tuple[str, float, str]]:
    """List price times measured quantity, per service; no contingency. Only quantities the evidence has."""
    p = f["prices"]
    h, ts_ = value(f, "cost.infrastructure_hours"), tasks(f)
    db = value(f, "infra.planned.database")
    if not h or not db or outlived(f) or not (f["infrastructure"]["created"] or {}).get("aws_db_instance"):
        return []
    out = [("RDS PostgreSQL", sum(h * p["rds.pg.db.t4g.small.single-az.hour"] + d["allocated_storage"] * h / 730 * p["rds.pg.gp3.single_az.gb_month"]
                                  for d in db), f"{len(db)} instances and their storage for {h} h")]
    if ts_:
        th = sum(t["startup"] + t["run"] for t in ts_) / 3600
        out += [("ECS Fargate", th * (int(ts_[0]["cpu"]) / 1024 * p["fargate.x86.vcpu_hour"] + int(ts_[0]["memory"]) / 1024 * p["fargate.x86.gb_hour"]),
                 f"{len(ts_)} tasks, {th:.3f} task-hours from creation to stop, {int(ts_[0]['cpu']) // 1024} vCPU and {int(ts_[0]['memory']) // 1024} GiB"), ("Public IPv4", th * p["vpc.public_ipv4.in_use.hour"], "one per running task")]
    n = (f["infrastructure"]["inventory_before_cleanup"] or {}).get("secret")
    if n:
        out.append(("Secrets Manager", n * h / 730 * p["secretsmanager.secret.month"], f"{n} secrets, prorated"))
    return out


def cost_run(f: dict, booked: dict | None) -> Figure | None:
    h, rate = value(f, "cost.infrastructure_hours"), (f.get("cost_model") or {}).get("hourly_usd")
    if not h or not rate:
        return None
    svc = service_estimate(f)
    rows = [{"label": "Measured quantities at list price", "parts": [(sum(v for _, v, _ in svc), ORANGE, "")]}] if svc else []
    rows += [{"label": f"Model rate for {h} h (30 % contingency)", "parts": [(h * rate, ORANGE, "")]}]
    if booked:
        rows.append({"label": "Booked in the ledger", "parts": [(booked["estimated_usd"], ORANGE, "")]})
    rows.append({"label": "Billed", "parts": None, "why": {"pending": "pending", "provisional": "provisional, only together with another run"}.get((booked or {}).get("billing"), "not itemized")})
    plan = [("Planned execution, 3 h (planning floor)", value(f, "cost.execution_estimate_usd")), ("Preflight estimate, two lifecycles", value(f, "cost.estimate_usd")),
            ("Campaign ceiling", f["cost_model"]["allocation_usd"])]
    fig = Fig("What this run cost, and what was planned", "USD. The upper group estimates this run; the lower group is planning limits, not spending.", kind(f, "estimated"))
    fig.legend([(ORANGE, "Estimate of this run"), (GRAY, "Planning figure")])
    rows += [{"label": a, "parts": [(b, GRAY, "")]} for a, b in plan if b]
    hbars(fig, rows, lambda v: f"{v:.2f}")
    return Figure("cost-run", "Cost of the run against the plan", fig.finish(origin(f, "campaign cost records, cost model, price list, campaign ledger"), [
        f"The original report draws the planning floor (USD {value(f, 'cost.execution_estimate_usd')}) as this run's estimate; the controller never reports less than the planned execution.",
        "Gross list prices; no free tier or credit is assumed.",
        *(["The infrastructure stayed up after this run until the recovery: the run's hours leave that time out, the booked figure includes it."] if outlived(f) else [])]),
        [["figure", "USD", "kind"]] + [[r["label"], round(r["parts"][0][0], 4) if r["parts"] else r["why"], "planning" if i >= len(rows) - len([p for p in plan if p[1]]) else "this run"]
                                       for i, r in enumerate(rows)], kind(f, "estimated"))


def cost_service(f: dict) -> Figure | None:
    s = service_estimate(f)
    if not s:
        return None
    fig = Fig(f"Estimated cost by service: USD {sum(v for _, v, _ in s):.3f}", "USD, measured quantities at list price, without contingency.", kind(f, "estimated"))
    hbars(fig, [{"label": a, "parts": [(v, ORANGE, "")]} for a, v, _ in sorted(s, key=lambda x: -x[1])], lambda v: f"{v:.4f}")
    return Figure("cost-service", "Cost by service", fig.finish(origin(f, "infrastructure hours, ECS task times, plan, price list of 2026-11"), [
        "Not included, because their quantities were not measured: S3 requests and storage, log ingestion, data transfer, KMS and Step Functions transitions.",
        "Derived now for this report. It does not replace the booked figure."]), [["service", "USD", "quantity"]] + [[a, round(v, 5), q] for a, v, q in s], kind(f, "estimated"))


# --------------------------------------------------------------------------------------- history


def functional(f: dict) -> str:
    """Did the workload do its job? A workload that started and failed is not one that was never reached."""
    if value(f, "quality.functional") is True:
        return "yes"
    if tasks(f):
        return f"no: workload started, stopped at {tasks(f)[-1]['step']}" if not tasks(f)[-1]["ok"] else "no: workload started, stopped between steps"
    return "no: workload not reached"


def attempts(fs: list[dict], ci: dict) -> Figure:
    fig = Fig(f"{len(fs)} attempts at C1-smoke", "Outcome of each stage as recorded by the campaign, and what it left as evidence.", "measured")
    look = {"success": (GOOD, "passed"), "failure": (BAD, "failed"), "recovery": (WARN, "recovery"), "refused": (WARN, "refused"), "not run": (PALE, "not run")}
    x0, cw = 78, 92
    cols = [n for _, n in STAGES] + ["Created", "Tasks ok", "Required", "Recovery"]
    xs = [x0 + i * cw for i in range(6)] + [x0 + 6 * cw + i * 74 for i in range(4)]
    for x, c in zip(xs, cols, strict=True):
        fig.text(x, fig.y, c, SMALL, bold=True)
    for x, c in zip(xs[6:], ("by Terraform", "of started", "indicators", "runs"), strict=True):
        fig.text(x, fig.y + 14, c, 10, color=MUTED)
    fig.y += 26
    table = [["version", *[n for _, n in STAGES], "resources created", "resources planned", "tasks started", "tasks succeeded", "required indicators", "required total",
              "recovery runs", "functional success", "minutes, dispatch to end"]]
    for f in fs:
        fig.line(MARGIN, fig.y - 4, W - MARGIN, fig.y - 4)
        fig.text(MARGIN, fig.y + 15, f["version"].split("-")[1], svg.LABEL, bold=True)
        row = []
        for x, (s, _) in zip(xs, STAGES, strict=False):
            color, word = look.get(f["stages"].get(s, "not run"), (WARN, f["stages"].get(s)))
            fig.dot(x + 5, fig.y + 11, 5, color)
            fig.text(x + 15, fig.y + 15, word, SMALL, color=MUTED if word == "not run" else INK)
            row.append(word)
        made, plan = f["infrastructure"]["created"], f["infrastructure"]["planned"]
        n_ok, rec = sum(t["ok"] for t in tasks(f)), sum(c["deployment_id"] == f["deployment_id"] for c in ci["cleanup"])
        c = f["completeness"]
        n_run = len(tasks(f))
        for x, v in zip(xs[6:], (sum(made.values()), f"{n_ok} of {n_run}" if n_run else "none", f"{c['satisfied']} of {c['required']}", rec), strict=True):
            fig.text(x, fig.y + 15, v, SMALL)
        g = next(g for g in ci["gated"] if g["run_id"] == f["run_id"])
        table.append([f["version"], *row, sum(made.values()), sum(plan.values()) if plan else "no plan", n_run, n_ok, c["satisfied"], c["required"], rec,
                      functional(f), round(g["wall_s"] / 60, 1)])
        fig.y += 28
    fig.y -= 12
    return Figure("attempts", "The seven attempts", fig.finish("campaign report of each attempt; GitHub Actions for the recovery runs", [
        "Recovery runs are dispatches of the cleanup workflow for that deployment, plans and executions, successful or not.",
        "Recovery: the stage stopped and left the cleanup to the recovery workflow. Refused: the stage declined to run.",
        "Tasks: rc.4 started its first step three times (one run and two automatic retries) and each failed. A complete workload has 11 tasks.",
        "A recorded indicator is not a success: rc.5 and rc.6 recorded 57 of 58 and failed."]), table, "measured")


def campaign_time(ci: dict) -> Figure:
    camp = [g for g in ci["gated"] if g["workflow"] == "campaign"]
    fig = Fig("Campaign runs: execution, queue and approval wait", "Minutes from the first job's creation to the last job's end.", "measured")
    fig.legend([(BLUE, "Jobs running"), (AQUA, "Runner queue between jobs"), (GRAY, "Waiting for the approval")])
    hbars(fig, [{"label": g["version"], "total": f"{(g['execution_s'] + g['queue_s'] + g['approval_wait_s']) / 60:.1f}", "parts": [
        (g["execution_s"] / 60, BLUE, "running"), (g["queue_s"] / 60, AQUA, "queue"), (g["approval_wait_s"] / 60, GRAY, "approval")]} for g in camp],
        lambda v: f"{v:.1f} min", ticks=True, unit="min")
    return Figure("campaign-time", "Campaign time by kind", fig.finish("GitHub Actions job times, snapshot of 2026-12-23", [
        "The bars add up job times, so they differ from the run's wall time by the seconds between jobs or by jobs that overlap."]),
        [["version", "running, s", "queue, s", "approval wait, s", "wall, s", "conclusion"]] + [
            [g["version"], g["execution_s"], g["queue_s"], g["approval_wait_s"], g["wall_s"], g["conclusion"]] for g in camp], "measured")


def rework(fs: list[dict], ci: dict) -> Figure:
    fig = Fig("Elapsed calendar time between attempts", "Hours on the calendar from the end of an attempt to the next dispatch. These are not hours worked.", "measured")
    hbars(fig, [{"label": f"{g['from'].split('-')[1]} to {g['to'].split('-')[1]}, {g['pull_requests_merged']} pull requests merged", "parts": [(g["hours"], BLUE, "")]}
                for g in ci["gaps"]], lambda v: f"{v:.1f} h")
    cause = {f["version"]: f["editorial"] for f in fs}
    return Figure("rework", "Elapsed time between attempts", fig.finish("GitHub Actions and pull request times, snapshot of 2026-12-23", [
        "It includes nights, unrelated work and waiting. Hours worked were never recorded, and cannot be derived from this.",
        "The interval before rc.5 includes the CI/CD optimization (0.8-75) and the financial control (0.8-74), not only the correction."]),
        [["from", "to", "elapsed calendar hours (not hours worked)", "pull requests merged", "cause of the stop", "correction"]] + [
            [g["from"], g["to"], g["hours"], g["pull_requests_merged"], cause[g["from"]]["cause"], cause[g["from"]]["correction"]] for g in ci["gaps"]], "measured")


def cost_history(ledger: dict, ceiling: float) -> Figure:
    est = ledger["estimated"]
    total = sum(e["estimated_usd"] for e in est)
    fig = Fig(f"C1 cost by attempt: USD {total:.2f} booked of {ceiling:.2f}", "USD. Booked estimates per attempt, and the only amount billed so far.", "mixed")
    fig.legend([(ORANGE, "Booked estimate"), (BLUE, "Billed, gross, provisional")])
    hbars(fig, [{"label": e["candidate"], "parts": [(e["estimated_usd"], ORANGE, "booked")]} for e in est]
          + [{"label": f"{' and '.join(c.split('-')[1] for c in b['covers'])} together, billed", "parts": [(b["billed_gross_usd"], BLUE, "billed")]} for b in ledger["billed"]]
          + [{"label": "rc.5 to rc.7, billed", "parts": None, "why": "pending"}], lambda v: f"{v:.2f}")
    cum, table = 0.0, [["item", "booked, USD", "cumulative booked, USD", "billed gross, USD", "billing"]]
    for e in est:
        cum += e["estimated_usd"]
        table.append([e["candidate"], e["estimated_usd"], round(cum, 2), "", e["billing"]])
    table += [[" + ".join(b["covers"]), "", "", b["billed_gross_usd"], b["status"]] for b in ledger["billed"]]
    return Figure("cost-history", "Cost history", fig.finish("cost/campaign-ledger.json; billing record of 2026-12-21", [
        "Billing cannot split rc.3 and rc.4: RDS 0.37, Secrets Manager 0.03, Fargate 0.01. Booked estimates and billed amounts are never added.",
        "rc.3 and rc.4 cost more because a refused first destroy left their databases up for about 2.8 h each."]), table, "mixed")


def ci_evolution(ci: dict) -> Figure:
    pts = [{**c, "t": ts(c["at"])} for c in ci["ci"]]
    d0 = min(p["t"] for p in pts).replace(hour=0, minute=0, second=0)
    d1 = max(p["t"] for p in pts).replace(hour=0, minute=0, second=0) + dt.timedelta(days=1)
    full = [p for p in pts if p["lane"] == "full"]
    change = ts(ci["ci_change_at"])
    m = lambda sel, k: statistics.median(p[k] for p in sel) / 60
    days = sorted({p["t"].date() for p in full})
    before = [p for p in full if p["t"] < change and not p["redesign_branch"]][-10:]
    after = [p for p in full if p["t"] >= change]
    fig = Fig("CI time grew with the checks, then fell after the redesign", f"Successful runs of the ci workflow. Median full validation: {m(before, 'wall_s'):.1f} min in the "
              f"last {len(before)} runs before the redesign, {m(after, 'wall_s'):.1f} min in the {len(after)} runs after it.", "measured")
    fig.legend([(BLUE, "Full validation, one dot per run"), (AQUA, "Light lane (records or text only)"), (INK, "Daily median, full validation")])
    left, right, h = MARGIN + 44, W - MARGIN - 10, 170
    X = lambda t: left + (right - left) * (t - d0).total_seconds() / (d1 - d0).total_seconds()
    for key, name in (("wall_s", "Wall time, minutes"), ("runner_s", "Runner time (sum of jobs), minutes")):
        top = svg.nice_ticks(max(p[key] for p in pts) / 60)
        fig.text(MARGIN, fig.y + 4, name, svg.LABEL, bold=True)
        fig.y += 22
        base = fig.y + h
        for v in top:
            y = base - h * v / top[-1]
            fig.line(left, y, right, y, svg.AXIS if v == 0 else svg.GRID)
            fig.text(left - 8, y + 4, f"{v:g}", SMALL, "end", color=MUTED)
        fig.line(X(change), fig.y - 6, X(change), base, MUTED, 1.5, "6 4")
        for p in pts:
            fig.dot(X(p["t"]), base - h * p[key] / 60 / top[-1], 3.5, BLUE if p["lane"] == "full" else AQUA, f"{p['at']}: {p[key] / 60:.1f} min", 0.4)
        for d in days:
            v = m([p for p in full if p["t"].date() == d], key)
            x = X(dt.datetime.combine(d, dt.time(), dt.UTC))
            fig.line(x + 3, base - h * v / top[-1], X(dt.datetime.combine(d, dt.time(), dt.UTC) + dt.timedelta(days=1)) - 3, base - h * v / top[-1], INK, 2.5)
        fig.text(X(change) + 6, fig.y + 4, "CI redesign (0.8-75)", SMALL, color=MUTED)
        for i in range(0, (d1 - d0).days, 2):
            t = d0 + dt.timedelta(days=i)
            fig.text(X(t), base + 16, f"{t:%b} {t.day}", SMALL, color=MUTED)
        if key == "wall_s":
            for d in days:
                n = sum(p["t"].date() == d for p in full)
                fig.text(X(dt.datetime.combine(d, dt.time(), dt.UTC)) + 3, base + 32, f"n={n}", 10, color=MUTED)
        fig.y = base + 48
    fig.y -= 20
    q = statistics.median(c["queue_s"] for c in ci["ci"])
    table = [["date (UTC)", "lane", "runs (n)", "median wall, min", "shortest wall, min", "longest wall, min", "median runner, min", "median queue per job, s"]]
    for d, lane in sorted({(p["t"].date(), p["lane"]) for p in pts}):
        sel = [p for p in pts if p["t"].date() == d and p["lane"] == lane]
        table.append([str(d), lane, len(sel), round(m(sel, "wall_s"), 1), round(min(p["wall_s"] for p in sel) / 60, 1), round(max(p["wall_s"] for p in sel) / 60, 1), round(m(sel, "runner_s"), 1), round(m(sel, "queue_s") * 60, 1)])
    return Figure("ci-evolution", "CI/CD evolution", fig.finish(f"GitHub Actions, {len(pts)} successful ci runs, snapshot of 2026-12-23", [
        f"GitHub-hosted runners. Queue is not the bottleneck: the median job waited {q:.0f} s. Failed and cancelled runs are in the effort table, not here.",
        "The set of checks changed over the period, so runs of different days did not do the same work: this is an observation, not a controlled test.",
        "n is the number of successful full runs that day; a median of few runs is weak. The redesign's own branch is drawn, but is left out of the last-ten figure.",
        "The acceptance record of 0.8-75 gives 20.2 min for its own choice of ten runs."]), table, "measured")


def run_figures(f: dict, booked: dict | None) -> list[Figure]:
    out = [timeline(f), steps(f), memory(f), loads(f), fhir(f), dbt_warnings(f), infrastructure(f), architecture(f), cost_run(f, booked), cost_service(f), coverage(f)]
    return [x for x in out if x]


def history_figures(fs: list[dict], ci: dict, ledger: dict, ceiling: float) -> list[Figure]:
    return [attempts(fs, ci), campaign_time(ci), rework(fs, ci), cost_history(ledger, ceiling), ci_evolution(ci)]


__all__ = ["Figure", "history_figures", "num", "recovered", "run_figures", "width"]
