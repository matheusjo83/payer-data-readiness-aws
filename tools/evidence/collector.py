#!/usr/bin/env python3
"""Evidence Collector (C1): the run's evidence, collected in phases, before the infrastructure
that produced it is destroyed. It is the AWS collection implementation of the Experimental
Evidence Framework (EEF, ADR 0012): its records follow the AWS collection profile and are turned
into the EEF common contract document (pdr.cec/1.0) by eef/providers/aws.

Not a service: functions called by the campaign controller's stages (tools/lifecycle/campaign.py)
with the permissions those stages already hold, and an offline packager.

    phase        stage (role)            what                                                  file in the stage's records
    before       preflight (none)        identity: code, authorization, workflow (ADR 0011)    preflight/identity.json
                 deploy (deploy)         planned infrastructure, plan and apply seconds        deploy/infrastructure-planned.json
    during       smoke (run)             per execution, right after it ends: Step Functions    smoke/orchestration/<machine>.json
                                         history (states, tasks, exit codes, retries,          smoke/steps/<machine>.json
                                         throttling, timeouts) and the steps' final lines in
                                         the task logs (seconds, memory, CPU, published data)
    pre-cleanup  export (run)            the package so far, sanitized, hashed, uploaded to    export/evidence/
                                         the evidence bucket and verified from a download
    cleanup      destroy (cleanup)       the inventory found before anything is removed        destroy/infrastructure-observed.json
    after        report (none)           the final package: cleanup, audit, completeness       report/evidence/

Every indicator is a record of the AWS collection profile (tools/evidence/aws-profile.json) with
a classification: measured, estimated, simulated, not_available, not_applicable or inconclusive
(mapped to the EEF statuses). A required C1 indicator that is not measured or estimated makes the
evidence incomplete; not_applicable satisfies it only where the profile declares
not_applicable_when (none in this version), and a missing value always states its reason. The
report then never says success, but the cleanup is never held back by it.

The package keeps the existing format (tools/lifecycle/evidence.py: manifest.json, results/,
SHA256SUMS, sanitized), under evidence/aws/<release>/<campaign>/<deployment_id>/, and adds
results/eef/: the pdr.cec/1.0 document, its EEF report (eef.core.report) and its EEF MANIFEST.json.

    python -m tools.evidence.collector package --dir RECORDS --out DIR [--phase final|pre-cleanup]
    python -m tools.evidence.collector fixture --out DIR   # offline example, every value simulated
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.evidence import workload_facts
from tools.lifecycle import evidence

CONTRACT_PATH = ROOT / "tools/evidence/aws-profile.json"
CONTRACT = json.loads(CONTRACT_PATH.read_text())
BY_NAME = {i["name"]: i for i in CONTRACT["indicators"]}
CLASSES = tuple(CONTRACT["classifications"])
SATISFIED = ("measured", "estimated")
REASON_NEEDED = ("not_available", "not_applicable", "inconclusive")
REQUIRED = "c1-required"
PROVIDER = "aws"
THROTTLE = re.compile(r"Throttl|RateExceeded|TooManyRequests|RequestLimitExceeded|SlowDown", re.IGNORECASE)
DBT_DONE = re.compile(r"Done\. PASS=(\d+) WARN=(\d+) ERROR=(\d+) SKIP=(\d+)(?: NO-OP=(\d+))?(?: REUSED=\d+)? TOTAL=(\d+)")
STAGES = ("preflight", "deploy", "smoke", "benchmark", "export", "destroy", "audit", "reconcile", "report")
# The C1 workload's executions, in their real dependency order (B2): prepare (seed, pbm, synthea),
# the lakehouse full refresh on the prepared data, then the SMART key writer (reads the lakehouse).
CLEANUP_INDICATORS = ("cleanup.", "audit.", "infra.observed.", "cost.infrastructure_hours", "cost.execution_estimate_usd")


# ---------------------------------------------------------------------------------------------
# records


def record(name: str, value, classification: str, source: str | None = None, *, timestamp: str | None = None,
           window: str | None = None, limitations: list[str] | None = None) -> dict:
    """One indicator as the contract defines it. A value that is not available is null."""
    spec = BY_NAME.get(name)
    if spec is None:
        raise KeyError(f"{name}: not an indicator of contract {CONTRACT['version']}")
    if classification not in CLASSES:
        raise ValueError(f"{classification!r}: not a classification ({', '.join(CLASSES)})")
    if classification in ("not_available", "not_applicable") and value is not None:
        raise ValueError(f"{name}: {classification} carries no value")
    if classification in ("measured", "estimated", "simulated") and value is None:
        # a missing value is never reported as collected: it becomes a gap with its reason
        classification, limitations = "not_available", [*(limitations or []), f"no value recorded by {source or spec['source']}"]
    if classification in REASON_NEEDED and not limitations:
        raise ValueError(f"{name}: {classification} needs its reason in limitations")
    if classification == "not_applicable" and spec["tier"] == REQUIRED and not spec.get("not_applicable_when"):
        raise ValueError(f"{name}: a required indicator cannot be not_applicable (the profile declares no not_applicable_when)")
    return {"name": name, "category": spec["category"], "scope": spec["scope"], "tier": spec["tier"],
            "value": value, "unit": spec["unit"], "classification": classification,
            "source": source or spec["source"], "method": spec["method"], "timestamp": timestamp,
            "window": window, "run": None, "contract_version": CONTRACT["version"], "limitations": limitations or []}


def missing(name: str, why: str) -> dict:
    return record(name, None, "not_available", limitations=[why])


def iso(t) -> str | None:
    """ISO 8601 UTC from a datetime, epoch seconds or milliseconds, or an ISO string."""
    if t is None or t == "":
        return None
    if isinstance(t, dt.datetime):
        return (t if t.tzinfo else t.replace(tzinfo=dt.UTC)).astimezone(dt.UTC).isoformat().replace("+00:00", "Z")
    if isinstance(t, (int, float)):
        return iso(dt.datetime.fromtimestamp(t / 1000 if t > 1e11 else t, dt.UTC))
    return iso(dt.datetime.fromisoformat(str(t)))


def seconds(a, b) -> float | None:
    a, b = iso(a), iso(b)
    if not a or not b:
        return None
    return round((dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)).total_seconds(), 3)


# ---------------------------------------------------------------------------------------------
# collectors (each takes what a stage already has; none of them writes to the cloud)


def fetch_history(sfn, execution_arn: str) -> list[dict]:
    events, token = [], None
    while True:
        kw = {"executionArn": execution_arn, "includeExecutionData": True, "maxResults": 1000}
        if token:
            kw["nextToken"] = token
        page = sfn.get_execution_history(**kw)
        events += page.get("events", [])
        token = page.get("nextToken")
        if not token:
            return events


def _task_family(desc: dict) -> str | None:
    arn = desc.get("TaskDefinitionArn") or desc.get("taskDefinitionArn") or ""
    m = re.search(r"task-definition/([\w-]+):\d+$", arn)
    return m.group(1) if m else None


def _get(d: dict, *names):
    for n in names:
        if n in d:
            return d[n]
    return None


def task_summary(desc: dict) -> dict:
    """The fields of an ECS task description that describe the run (never an ARN)."""
    containers = _get(desc, "Containers", "containers") or []
    created, started = _get(desc, "CreatedAt", "createdAt"), _get(desc, "StartedAt", "startedAt")
    stopped = _get(desc, "StoppedAt", "stoppedAt")
    pull = (_get(desc, "PullStartedAt", "pullStartedAt"), _get(desc, "PullStoppedAt", "pullStoppedAt"))
    return {"family": _task_family(desc), "cpu": _get(desc, "Cpu", "cpu"), "memory": _get(desc, "Memory", "memory"),
            "launch_type": _get(desc, "LaunchType", "launchType"),
            "platform_version": _get(desc, "PlatformVersion", "platformVersion"),
            "created_at": iso(created), "started_at": iso(started), "stopped_at": iso(stopped),
            "startup_seconds": seconds(created, started), "pull_seconds": seconds(*pull),
            "run_seconds": seconds(started, stopped),
            "stop_code": _get(desc, "StopCode", "stopCode"),
            "exit_codes": [_get(c, "ExitCode", "exitCode") for c in containers]}


def _details(ev: dict) -> dict:
    for k, v in ev.items():
        if k.endswith("EventDetails") and isinstance(v, dict):
            return v
    return {}


def summarize_history(events: list[dict], machine: str) -> dict:
    """States, tasks and outcome of one execution from its Step Functions history."""
    out = {"machine": machine, "status": "RUNNING", "started_at": None, "stopped_at": None, "seconds": None,
           "states": [], "tasks": [], "errors": [], "retries": 0, "throttling": 0, "timeouts": 0, "aborted": False}
    open_states: dict[str, dict] = {}
    scheduled: dict[str, int] = {}
    current = None
    for ev in sorted(events, key=lambda e: e.get("id", 0)):
        kind, ts, det = ev.get("type", ""), iso(ev.get("timestamp")), _details(ev)
        if kind == "ExecutionStarted":
            out["started_at"] = ts
        elif kind in ("ExecutionSucceeded", "ExecutionFailed", "ExecutionTimedOut", "ExecutionAborted"):
            out["status"] = {"ExecutionSucceeded": "SUCCEEDED", "ExecutionFailed": "FAILED",
                             "ExecutionTimedOut": "TIMED_OUT", "ExecutionAborted": "ABORTED"}[kind]
            out["stopped_at"] = ts
            out["timeouts"] += kind == "ExecutionTimedOut"
            out["aborted"] = kind == "ExecutionAborted"
        elif kind.endswith("StateEntered"):
            current = det.get("name")
            open_states[current] = {"name": current, "entered_at": ts}
        elif kind.endswith("StateExited"):
            st = open_states.pop(det.get("name"), {"name": det.get("name"), "entered_at": None})
            st.update(exited_at=ts, seconds=seconds(st["entered_at"], ts))
            out["states"].append(st)
        elif kind == "TaskScheduled":
            scheduled[current] = scheduled.get(current, 0) + 1
            if scheduled[current] > 1:
                out["retries"] += 1
        elif kind in ("TaskSucceeded", "TaskFailed", "TaskTimedOut"):
            raw = det.get("output") if kind == "TaskSucceeded" else det.get("cause")
            try:
                desc = json.loads(raw) if raw else {}
            except ValueError:
                desc = {}
            if isinstance(desc, dict) and (_get(desc, "Containers", "containers") is not None):
                out["tasks"].append({"state": current, "result": kind, **task_summary(desc)})
            if kind != "TaskSucceeded":
                err = det.get("error") or kind
                text = f"{err} {det.get('cause') or ''}"
                out["errors"].append({"state": current, "event": kind, "error": err})
                out["throttling"] += bool(THROTTLE.search(text))
                out["timeouts"] += kind == "TaskTimedOut" or err == "States.Timeout"
        elif kind == "ExecutionFailed" or (kind.endswith("Failed") and det.get("error")):
            out["errors"].append({"state": current, "event": kind, "error": det.get("error")})
            out["throttling"] += bool(THROTTLE.search(f"{det.get('error')} {det.get('cause') or ''}"))
    out["seconds"] = seconds(out["started_at"], out["stopped_at"])
    return out


def fetch_step_lines(logs, name_prefix: str, start_ms: int, end_ms: int, pattern: str = "?pdr_step ?PASS") -> list[str]:
    """The deployment's task log lines that match the pattern: by default, those that carry a step's
    final line or dbt's summary."""
    groups = []
    for page in logs.get_paginator("describe_log_groups").paginate(logGroupNamePrefix=f"/pdr/{name_prefix}/"):
        groups += [g["logGroupName"] for g in page.get("logGroups", [])]
    lines = []
    for g in groups:
        for page in logs.get_paginator("filter_log_events").paginate(
                logGroupName=g, startTime=start_ms, endTime=end_ms, **({"filterPattern": pattern} if pattern else {})):
            lines += [e.get("message", "") for e in page.get("events", [])]
    return lines


def parse_step_lines(lines: list[str]) -> dict:
    """pdr-step's final JSON line per step, and dbt's final summary (also inside pdr-step's JSON
    log wrapper). Fields kept: exit code, seconds, memory, CPU, published files and bytes."""
    steps, dbt = [], []
    for raw in lines:
        text = raw
        try:
            doc = json.loads(raw)
        except ValueError:
            doc = None
        if isinstance(doc, dict) and "pdr_step" in doc:
            cg = doc.get("cgroup") if isinstance(doc.get("cgroup"), dict) else {}
            steps.append({"step": doc["pdr_step"], "exit_code": doc.get("exit_code"), "seconds": doc.get("seconds"),
                          "upstream_exit_code": doc.get("upstream_exit_code"),
                          "peak_rss_mb": doc.get("peak_rss_mb"), "cgroup_memory_peak_mb": doc.get("cgroup_memory_peak_mb"),
                          "mean_cpu_pct": cg.get("mean_cpu_pct"), "cpu_count": doc.get("cpu_count"),
                          "architecture": doc.get("architecture"),
                          "artifacts_published": doc.get("artifacts_published") or None})
            continue
        if isinstance(doc, dict) and isinstance(doc.get("message"), str):
            text = doc["message"]
        m = DBT_DONE.search(text)
        if m:
            p, w, e, s, noop, t = m.groups()
            dbt.append({"pass": int(p), "warn": int(w), "error": int(e), "skip": int(s),
                        "no_op": int(noop) if noop else None, "total": int(t)})
    return {"steps": steps, "dbt": dbt}


def workload_record(lines: list[str]) -> dict:
    """Everything the approved C1 baseline compares, from all the task log lines of one execution (0.8-104):
    the allowlisted facts, dbt's totals, and each dbt node with its kind and result. No line is kept."""
    totals = parse_step_lines(lines)["dbt"]
    by_step: dict[str, list[str]] = {}
    for raw in lines:
        by_step.setdefault(workload_facts.message(raw)[0], []).append(raw)
    return {"schema": "pdr-workload-record/1", "lines_read": len(lines), "workload": workload_facts.parse(lines),
            "dbt_totals": {k: v or 0 for k, v in totals[-1].items()} if totals else {},
            "dbt_nodes": {f"{step} {n}": v for step, own in by_step.items() for n, v in workload_facts.dbt_nodes(own).items()}}


PLANNED_FIELDS = {
    "aws_ecs_task_definition": ("family", "cpu", "memory", "requires_compatibilities", "network_mode"),
    "aws_db_instance": ("instance_class", "allocated_storage", "engine", "engine_version", "multi_az", "storage_type"),
    "aws_sfn_state_machine": ("name", "type"),
    "aws_cloudwatch_log_group": ("name", "retention_in_days"),
    "aws_s3_bucket": (),
    "aws_vpc": ("cidr_block",),
}


def planned_infrastructure(plan: dict) -> dict:
    """From `terraform show -json` of the saved plan: what will be created, by type, and the
    configuration of compute, database, orchestration and logs (allowlisted fields only)."""
    by_type: dict[str, int] = {}
    detail: dict[str, list] = {}
    for rc in plan.get("resource_changes", []):
        if "create" not in (rc.get("change") or {}).get("actions", []):
            continue
        t = rc.get("type", "?")
        by_type[t] = by_type.get(t, 0) + 1
        if PLANNED_FIELDS.get(t):
            after = (rc.get("change") or {}).get("after") or {}
            row = {k: after.get(k) for k in PLANNED_FIELDS[t]}
            if t == "aws_ecs_task_definition":
                rp = after.get("runtime_platform") or [{}]
                row["cpu_architecture"] = (rp[0] if rp else {}).get("cpu_architecture")
            detail.setdefault(t, []).append(row)
    return {"resource_count": sum(by_type.values()), "by_type": dict(sorted(by_type.items())),
            "compute": detail.get("aws_ecs_task_definition", []), "database": detail.get("aws_db_instance", []),
            "orchestration": detail.get("aws_sfn_state_machine", []), "logs": detail.get("aws_cloudwatch_log_group", []),
            "network": detail.get("aws_vpc", [])}


OBSERVED_ATTRS = ("class", "multi_az", "storage_gb", "engine_version", "type", "size_gb", "cpu", "memory_mb",
                  "arch", "is_default", "requester_managed")


def observed_infrastructure(resources) -> dict:
    """The tag inventory found before the cleanup removed anything (kinds, states, sizes; no IDs)."""
    by_kind: dict[str, int] = {}
    rows = []
    for r in resources:
        by_kind[r.kind] = by_kind.get(r.kind, 0) + 1
        rows.append({"kind": r.kind, "state": r.state, **{k: r.attrs.get(k) for k in OBSERVED_ATTRS if k in r.attrs}})
    return {"resource_count": len(rows), "by_kind": dict(sorted(by_kind.items())), "resources": rows}


# ---------------------------------------------------------------------------------------------
# indicators from the records


def _load(d: Path, rel: str):
    p = d / rel
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except ValueError:
        return None


def _lock_providers(text: str) -> dict:
    return dict(re.findall(r'provider "registry\.terraform\.io/([\w/-]+)" \{\s*version\s*=\s*"([^"]+)"', text))


def repository_facts(root: Path = ROOT) -> dict:
    lock = json.loads((root / "upstream.lock").read_text())["pinned"]
    versions = (root / "infra/terraform/roots/campaign/versions.tf").read_text()
    tf = re.search(r'required_version\s*=\s*"([^"]+)"', versions)
    lockf = root / "infra/terraform/roots/campaign/.terraform.lock.hcl"
    docker = (root / "images/pipeline/Dockerfile").read_text()
    py = re.search(r"^FROM python:([\w.-]+)@", docker, re.MULTILINE)
    req = root / ".upstream/requirements.txt"
    dbt = re.search(r"^dbt-core==([\w.]+)", req.read_text(), re.MULTILINE) if req.exists() else None
    return {"upstream": f"{lock['version']} ({lock['commit'][:7]})", "terraform": tf.group(1) if tf else None,
            "providers": _lock_providers(lockf.read_text()) if lockf.exists() else {},
            "python": py.group(1) if py else None, "dbt": dbt.group(1) if dbt else None}


def workload_facts_of(d: Path) -> dict:
    """The facts files of the run's executions, merged (0.8-96)."""
    out: dict = {"facts": {}, "loaded": []}
    for p in sorted((d / "smoke/facts").glob("*.json")) if (d / "smoke/facts").is_dir() else []:
        doc = _load(d, f"smoke/facts/{p.name}") or {}
        out["facts"].update(doc.get("facts", {}))
        out["loaded"] += doc.get("loaded", [])
    return out


def release_of(ident: dict, stages: dict) -> str:
    """The release the run executed: the stage records' own field, else the tag the candidate check
    verified (0.8-58: the live records name it only there)."""
    tag = ((ident.get("identities") or {}).get("code") or {}).get("tag")
    return stages["preflight"].get("release") or stages["deploy"].get("release") or tag or "unknown"


def indicators(d: Path, phase: str, repo: dict, digests: dict | None) -> list[dict]:
    """Every indicator of the contract that applies to C1, from the stage records in d."""
    st = {s: (_load(d, f"{s}/{s}.json") or {}) for s in STAGES}
    ident = _load(d, "preflight/identity.json") or {}
    ids = ident.get("identities") or {}
    planned = _load(d, "deploy/infrastructure-planned.json")
    observed = _load(d, "destroy/infrastructure-observed.json")
    orch = [x for x in (_load(d, f"smoke/orchestration/{p.name}") for p in sorted((d / "smoke/orchestration").glob("*.json"))
                         if (d / "smoke/orchestration").is_dir()) if x]
    steps_docs = [x for x in (_load(d, f"smoke/steps/{p.name}") for p in sorted((d / "smoke/steps").glob("*.json"))
                              if (d / "smoke/steps").is_dir()) if x]
    steps = [s for doc in steps_docs for s in doc.get("steps", [])]
    dbt = [x for doc in steps_docs for x in doc.get("dbt", [])]
    facts = workload_facts_of(d)
    out = []
    M, E = "measured", "estimated"

    def add(name, value, cls=M, **kw):
        out.append(record(name, value, cls, **kw))

    def need(name, value, why, cls=M, **kw):
        out.append(record(name, value, cls, **kw) if value not in (None, [], {}) else missing(name, why))

    # identity
    add("run.cloud_provider", PROVIDER)
    add("run.region", "us-east-1")
    need("run.campaign", st["preflight"].get("campaign") or st["deploy"].get("campaign"), "no preflight record")
    need("run.deployment_id", st["deploy"].get("deployment_id"), "no deploy record")
    need("run.started_at", st["preflight"].get("started_at"), "no preflight record", timestamp=st["preflight"].get("started_at"))
    ends = [s.get("finished_at") for s in st.values() if s.get("finished_at")]
    need("run.finished_at", max(ends) if ends else None, "no stage finished")
    code, auth, wf = ids.get("code") or {}, ids.get("authorization") or {}, ids.get("workflow") or {}
    why = "no candidate identity record (a final release, or the gate step did not run)"
    need("code.commit", code.get("commit"), why)
    need("code.tag", code.get("tag"), why)
    need("authorization.commit", auth.get("commit"), why)
    need("authorization.approval_row", auth.get("approval_row"), why)
    need("workflow.ref", wf.get("ref"), "no workflow context recorded")
    need("workflow.run_id", wf.get("run_id"), "no workflow context recorded")
    img = ((digests or {}).get("images") or {}).get("pipeline") or {}
    need("image.pipeline.digest", img.get("digest"), "no digest record", source="images/digests.json")
    need("upstream.version", repo.get("upstream"), "upstream.lock unreadable")
    need("toolchain.terraform_version", repo.get("terraform"), "versions.tf unreadable")
    need("toolchain.providers", repo.get("providers"), "no provider lock file")
    need("toolchain.python_version", repo.get("python"), "Dockerfile unreadable")
    ran = facts["facts"].get("dbt.version")  # what ran, before what was pinned
    need("toolchain.dbt_version", ran or repo.get("dbt"), "not printed in the task logs collected, and upstream's "
         "requirements were not fetched where the package was built", **({"source": "task logs"} if ran else {}))
    need("dataset.generator", workload_facts.generator(facts), "the generator's settings were not found in the task logs",
         source="task logs")
    # infrastructure
    why = "no planned infrastructure record (deploy did not reach the plan)"
    p = planned or {}
    need("infra.planned.resource_count", p.get("resource_count"), why)
    need("infra.planned.by_type", p.get("by_type"), why)
    need("infra.planned.compute", p.get("compute"), why)
    need("infra.planned.database", p.get("database"), why)
    need("infra.planned.orchestration", p.get("orchestration"), why)
    ret = sorted({x.get("retention_in_days") for x in p.get("logs", []) if x.get("retention_in_days") is not None})
    need("infra.planned.log_retention_days", ret, why)
    timings = st["deploy"].get("timings") or {}
    need("provision.plan_seconds", timings.get("plan_seconds"), "no timing in the deploy record")
    need("provision.apply_seconds", timings.get("apply_seconds"), "no timing in the deploy record")
    need("provision.total_seconds", seconds(st["deploy"].get("started_at"), st["deploy"].get("finished_at")),
         "deploy record incomplete")
    # orchestration
    why = "no orchestration record (the smoke stage did not run or could not read the history)"
    need("orchestration.executions", [{k: o.get(k) for k in ("machine", "status", "started_at", "stopped_at", "seconds")}
                                      for o in orch], why)
    need("orchestration.states", [{"machine": o["machine"], **s} for o in orch for s in o.get("states", [])], why)
    tasks = [{"machine": o["machine"], **t} for o in orch for t in o.get("tasks", [])]
    need("orchestration.task_exit_codes", [{"family": t["family"], "exit_codes": t["exit_codes"]} for t in tasks],
         why + "; or no task description in the history")
    need("orchestration.task_startup_seconds", [{"family": t["family"], "seconds": t["startup_seconds"],
                                                  "pull_seconds": t["pull_seconds"]} for t in tasks], why)
    need("orchestration.task_run_seconds", [{"family": t["family"], "seconds": t["run_seconds"]} for t in tasks], why)
    for name, key in (("orchestration.failures", "errors"), ("orchestration.retries", "retries"),
                      ("orchestration.throttling", "throttling"), ("orchestration.timeouts", "timeouts")):
        vals = [len(o.get(key, [])) if key == "errors" else o.get(key, 0) for o in orch]
        out.append(record(name, sum(vals), M) if orch else missing(name, why))
    stops = [a for a in st["smoke"].get("actions", []) if a.get("action") == "StopExecution"]
    out.append(record("orchestration.cancellations", sum(o.get("aborted", False) for o in orch) + len(stops), M)
               if orch or st["smoke"] else missing("orchestration.cancellations", why))
    secs = [o.get("seconds") for o in orch]
    need("campaign.workload_seconds", round(sum(secs), 3) if orch and None not in secs else None,
         why + "; or an execution did not finish")
    add("campaign.stage_outcomes", {s: st[s].get("outcome", "not run") for s in STAGES if s != "report"} |
        ({"report": st["report"].get("outcome")} if phase == "final" and st["report"] else {}))
    # steps, data, quality
    why = "no step result in the task logs (the steps did not run, or their logs were not readable)"
    need("steps.results", steps, why)
    executions_ok = bool(orch) and all(o.get("status") == "SUCCEEDED" for o in orch)
    steps_ok = bool(steps) and all(s.get("exit_code") == 0 for s in steps)
    out.append(record("quality.functional", executions_ok and steps_ok, M) if orch and steps
               else missing("quality.functional", "executions or step results missing"))
    pub = {s["step"]: s["artifacts_published"] for s in steps if s.get("artifacts_published")}
    need("data.artifacts_published", pub, "no producing step reported published artifacts")
    need("quality.dbt_summary", dbt, "dbt's summary line was not found in the task logs")
    need("fhir.resources_by_type", workload_facts.fhir_by_type(facts), "the raw load's lines were not found in the task logs")
    kw = [o for o in orch if o.get("machine") == "smart-key-writer"]
    need("smart.key_writer", kw[0].get("status") if kw else None, "the SMART key writer did not run")
    out.append(record("fhir.validation", None, "not_applicable", limitations=["reserved for C2"]))
    out.append(record("interop.crd_dtr_pas", None, "not_applicable", limitations=["reserved for C3"]))
    # performance
    need("performance.memory_peak_mb", {s["step"]: s.get("cgroup_memory_peak_mb") or s.get("peak_rss_mb") for s in steps},
         why)
    cpu = {s["step"]: s["mean_cpu_pct"] for s in steps if s.get("mean_cpu_pct") is not None}
    need("performance.cpu_mean_pct", cpu, "no cgroup CPU sample in the step results")
    thr = {s["step"]: round(s["artifacts_published"]["bytes"] / s["seconds"], 1) for s in steps
           if s.get("artifacts_published") and s.get("seconds")}
    out.append(record("performance.throughput_bytes_per_s", thr, M, limitations=["derived: published bytes over the step's seconds"])
               if thr else missing("performance.throughput_bytes_per_s", "no published bytes"))
    out.append(record("performance.latency", None, "not_applicable", limitations=["reserved for C3 (k6)"]))
    out.append(missing("performance.database_metrics", "needs cloudwatch:GetMetricData, not granted to any campaign role"))
    # security
    roles = {s: next((g.get("ok") for g in st[s].get("guards", []) if g.get("guard") == "identity"), None)
             for s in STAGES if st[s].get("guards")}
    need("security.stage_identities", roles, "no stage record with an identity guard")
    need("security.image_scan", img.get("scan"), "no digest record")
    need("security.sbom_and_provenance", {"sbom_sha256": img.get("sbom_sha256"), "provenance": img.get("provenance")}
         if img else None, "no digest record")
    lease = {"deploy": (st["deploy"].get("lease_handoff") or {}).get("generation"),
             "destroy": (st["destroy"].get("lease") or {}).get("generation"),
             "audit": (st["audit"].get("lease") or {}).get("status")}
    need("security.lease", lease if any(v is not None for v in lease.values()) else None, "no lease in the records")
    add("security.historical_controls", {"A1a": "docs/evidence/v0.8.0/a1a-results.md", "A1b": "29/29 (D-88)",
                                         "A2, watchdog, F-12": "docs/evidence/v0.8.0/o1-results.md"},
        limitations=["historical: validated before this run, against the controls at that time; not observed here"])
    # costs
    est = st["preflight"].get("estimate") or st["deploy"].get("costs") or {}
    need("cost.estimate_usd", est.get("estimate_usd"), "no estimate in the records", cls=E)
    need("cost.guard", st["smoke"].get("cost"), "no cost guard in the smoke record", cls=E)
    ec = st["report"].get("execution_cost") or {}
    if phase == "final":
        need("cost.infrastructure_hours", ec.get("infrastructure_hours"), "report without hours")
        need("cost.execution_estimate_usd", ec.get("estimate_usd"), "report without estimate", cls=E)
    out.append(missing("cost.billed_usd", "billing data arrives after the campaign (Cost Explorer reconciliation, 0.8-05)"))
    # cleanup and audit (final phase; pending before)
    if phase == "final":
        o = observed or {}
        need("infra.observed.resource_count", o.get("resource_count"), "no inventory before destroy")
        need("infra.observed.by_kind", o.get("by_kind"), "no inventory before destroy")
        need("cleanup.seconds", seconds(st["destroy"].get("started_at"), st["destroy"].get("finished_at")), "no destroy record")
        need("cleanup.outcome", {"outcome": st["destroy"].get("outcome"), "registry": st["destroy"].get("registry_status")
                                 or (st["destroy"].get("registry") or {}).get("status")} if st["destroy"] else None,
             "no destroy record")
        # ADR 0015 S-1: without a verified export, the destroy record states the retention decision
        retention = st["destroy"].get("evidence_retention") or {}
        need("cleanup.evidence_bucket", st["destroy"].get("evidence_verification")
             or (f"{retention['decision']}: {retention.get('reason', '')}".rstrip(": ") if retention.get("decision") else None),
             "the destroy record does not say")
        audit = st["audit"].get("audit") or {}
        need("audit.residual_count", len(audit["residual"]) if "residual" in audit else None, "no audit record")
        need("audit.result", {"outcome": st["audit"].get("outcome"), "agreement": st["audit"].get("agreement")}
             if st["audit"] else None, "no audit record")
        need("audit.lease_status", (st["audit"].get("lease") or {}).get("status"), "no audit record")
        need("audit.audited_clean", st["report"].get("clean") if "clean" in st["report"] else None, "no report")
    return out


def completeness(recs: list[dict], phase: str) -> dict:
    req = [r for r in recs if r["tier"] == REQUIRED]
    gaps = [r["name"] for r in req if r["classification"] not in SATISFIED
            and not (r["classification"] == "not_applicable" and BY_NAME[r["name"]].get("not_applicable_when"))]
    pending = [n for n in (i["name"] for i in CONTRACT["indicators"] if i["tier"] == REQUIRED)
               if n not in {r["name"] for r in recs}]
    return {"phase": phase, "required": len(req) + len(pending), "satisfied": len(req) - len(gaps),
            "simulated": sum(r["classification"] == "simulated" for r in req),
            "gaps": gaps, "pending_after_cleanup": pending if phase != "final" else [],
            "complete": phase == "final" and not gaps and not pending}


def simulated(recs: list[dict]) -> list[dict]:
    """A fixture's records: every observed or estimated value is simulated, never measured."""
    return [{**r, "classification": "simulated", "limitations": [*r["limitations"], "offline fixture"]}
            if r["classification"] in ("measured", "estimated") else r for r in recs]


def summary_csv(recs: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["name", "category", "scope", "tier", "classification", "unit", "value", "source", "timestamp", "limitations"])
    for r in recs:
        w.writerow([r["name"], r["category"], r["scope"], r["tier"], r["classification"], r["unit"],
                    json.dumps(r["value"], sort_keys=True), r["source"], r["timestamp"] or "", "; ".join(r["limitations"])])
    return buf.getvalue()


def summary_md(recs: list[dict], comp: dict, ident: dict, fixture: bool) -> str:
    lines = ["# Evidence summary", ""]
    if fixture:
        lines += ["> **FIXTURE: offline simulation, not evidence of an AWS run.** Every value is classified `simulated`.", ""]
    lines += [f"- Provider: {PROVIDER}; campaign: {ident.get('campaign')}; deployment: {ident.get('deployment_id')}",
              f"- Contract: {CONTRACT['contract']} {CONTRACT['version']}; phase: {comp['phase']}",
              f"- Required C1 indicators satisfied: {comp['satisfied']} of {comp['required']}"
              + ("" if comp["complete"] else f"; **incomplete** (gaps: {', '.join(comp['gaps']) or 'none'}"
                 + (f"; pending after the cleanup: {len(comp['pending_after_cleanup'])}" if comp["pending_after_cleanup"] else "") + ")"),
              "", "| Indicator | Tier | Classification | Value |", "|---|---|---|---|"]
    for r in recs:
        v = json.dumps(r["value"], sort_keys=True)
        lines.append(f"| {r['name']} | {r['tier']} | {r['classification']} | {v if len(v) <= 80 else v[:77] + '...'} |")
    return "\n".join(lines) + "\n"


def default_digests() -> dict | None:
    """The reviewed digest record the campaign deployed (images/digests.json at the executing commit)."""
    p = ROOT / "images/digests.json"
    return json.loads(p.read_text()) if p.exists() else None


def build(d: Path, out_root: Path, phase: str = "final", repo: dict | None = None, digests: dict | None = None,
          fixture: bool = False, pkg_dir: Path | None = None) -> tuple[Path, dict, list[str]]:
    """The package for the records in d; returns its directory, its completeness and the problems."""
    if phase not in ("pre-cleanup", "final"):
        raise ValueError("phase: pre-cleanup or final")
    repo = repo if repo is not None else repository_facts()
    digests = digests if digests is not None else default_digests()
    recs = indicators(d, phase, repo, digests)
    if fixture:
        recs = simulated(recs)
    comp = completeness(recs, phase)
    st = {s: (_load(d, f"{s}/{s}.json") or {}) for s in STAGES}
    ident = {"provider": PROVIDER, "campaign": st["preflight"].get("campaign") or st["deploy"].get("campaign") or "unknown",
             "release": release_of(_load(d, "preflight/identity.json") or {}, st),
             "deployment_id": st["deploy"].get("deployment_id") or "unknown"}
    run = f"{PROVIDER}/{ident['release']}/{ident['campaign']}/{ident['deployment_id']}"
    recs = [{**r, "run": run} for r in recs]  # every record names its run
    release = ident["release"] if re.fullmatch(r"v[\w.-]+", ident["release"]) else "unknown"
    pkg = pkg_dir or out_root / "aws" / release / ident["campaign"] / ident["deployment_id"]
    by_cat: dict[str, list] = {}
    for r in recs:
        by_cat.setdefault(r["category"], []).append(r)
    files = {
        "provenance.json": json.dumps({"identities": _load(d, "preflight/identity.json"), "digests": digests,
                                       "repository": repo}, indent=2, sort_keys=True),
        "environment.json": json.dumps(ident | {"region": "us-east-1", "phase": phase, "fixture": fixture}, indent=2),
        "contract.json": CONTRACT_PATH.read_text(),
        "summary.json": json.dumps({"identity": ident, "completeness": comp, "indicators": recs}, indent=2, sort_keys=True),
        "summary.csv": summary_csv(recs),
        "summary.md": summary_md(recs, comp, ident, fixture),
    }
    for cat, rs in by_cat.items():
        files[f"{cat}/indicators.json"] = json.dumps(rs, indent=2, sort_keys=True)
    for rel in ("deploy/infrastructure-planned.json", "destroy/infrastructure-observed.json"):
        if (d / rel).exists():
            files[f"infrastructure/{Path(rel).name}"] = (d / rel).read_text()
    for sub, cat in (("smoke/orchestration", "orchestration"), ("smoke/steps", "data-quality"), ("smoke/facts", "workload"),
                     ("smoke/exact", "exact")):
        for p in sorted((d / sub).glob("*.json")) if (d / sub).is_dir() else []:
            files[f"{cat}/{p.name}"] = p.read_text()
    for s in STAGES:
        if (d / s / f"{s}.json").exists():
            files[f"execution/{s}.json"] = (d / s / f"{s}.json").read_text()
    eef, eef_problems = eef_files(recs, ident, comp, st, phase, fixture, files)
    files.update(eef)
    facts = {"aws.region": evidence.fact("us-east-1", "recorded"),
             "aws.deployment_id": evidence.fact(ident["deployment_id"], "recorded"),
             "evidence.contract": evidence.fact(f"{CONTRACT['contract']} {CONTRACT['version']}", "recorded"),
             "evidence.phase": evidence.fact(phase, "recorded"),
             "evidence.fixture": evidence.fact(fixture, "recorded"),
             "evidence.complete": evidence.fact(comp["complete"], "recorded"),
             "eef.contract": evidence.fact("pdr.cec/1.0", "recorded"),
             "eef.valid": evidence.fact(not eef_problems, "recorded")}
    limitations = ["Estimates are at list prices (us-east-1, USD), never billed amounts; billing is reconciled later.",
                   "Database metrics and per-task CloudWatch metrics are not collected (no GetMetricData permission).",
                   "Historical controls (A1a, A1b, A2, F-12, watchdog) are referenced, not observed in this run."]
    if fixture:
        limitations.insert(0, "FIXTURE: produced offline from simulated records; not evidence of any cloud run.")
    _, problems = evidence.package(pkg, facts, files, {}, nested={}, reproduce="tools/evidence/collector.py package",
                                   limitations=limitations)
    return pkg, comp, problems + eef_problems


def eef_files(recs: list[dict], ident: dict, comp: dict, st: dict, phase: str, fixture: bool,
              files: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """results/eef/: the pdr.cec/1.0 document (eef/providers/aws), validated by the vendored
    EEF kit and the AWS platform schema (eef.providers.aws.platform), its report (eef.core.report)
    and its EEF manifest (eef.core.manifest)."""
    import hashlib
    import tempfile

    from eef.core import report
    from eef.core.manifest import Manifest
    from eef.core.sanitize import Sanitizer
    from eef.providers.aws import platform
    from eef.providers.aws.collectors import to_cec
    from eef.providers.aws.patterns import PACK
    from eef.providers.aws.style import STYLE

    sources = [{"path": f"results/{k}", "sha256": hashlib.sha256(v.encode()).hexdigest(), "role": "original"}
               for k, v in sorted(files.items()) if k == "summary.json" or k.startswith("execution/")]
    doc = to_cec(recs, ident, comp, st, phase, fixture, sources, f"{CONTRACT['contract']} {CONTRACT['version']}")
    problems = [f"eef: {e}" for e in platform.validate(doc)]
    out: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        written = report.generate(doc, root, STYLE)
        m = Manifest(root, {"name": "pdr-aws-evidence-collector", "version": CONTRACT["version"]},
                     doc["application"]["commit"], "pdr.cec/1.0", Sanitizer([PACK]))
        for f in written:
            if f.name == "cec.json":
                m.add(f, "original", "eef.providers.aws.collectors.to_cec")
            else:
                m.add(f, "derived", "eef.core.report.generate", derived_from=["cec.json"])
        when = (doc["experiment"].get("window") or {}).get("end") or "not recorded"
        m.write(root / "MANIFEST.json", generated_at=when)
        for f in sorted(root.iterdir()):
            out[f"eef/{f.name}"] = f.read_text()
    problems += [f"eef: {x['path']} {x['kind']}" for e in json.loads(out["eef/MANIFEST.json"])["entries"]
                 for x in e["sanitization"]["findings"]]
    return out, problems


# ---------------------------------------------------------------------------------------------
# offline fixture


def fixture_records(d: Path) -> None:
    """Stage records of a simulated C1 run (values invented for the example; classified simulated)."""
    t0 = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)

    def at(m):
        return iso(t0 + dt.timedelta(minutes=m))

    def w(rel, doc):
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, indent=2) + "\n")
    w("preflight/preflight.json", {"stage": "preflight", "campaign": "C1-smoke", "release": "v0.8.0-rc.1",
                                   "started_at": at(0), "finished_at": at(1), "outcome": "success",
                                   "estimate": {"estimate_usd": 2.48, "allocation_usd": 3}})
    w("preflight/identity.json", {"identities": {
        "code": {"commit": "0" * 40, "tag": "v0.8.0-rc.1", "tag_commit": "0" * 40},
        "authorization": {"commit": "1" * 40, "approval_row": "D-00"},
        "workflow": {"ref": "OWNER/REPO/.github/workflows/campaign.yml@refs/heads/main", "run_id": "1"}}})
    w("deploy/deploy.json", {"stage": "deploy", "campaign": "C1-smoke", "deployment_id": "smoke-01011000-fixture",
                             "started_at": at(1), "finished_at": at(16), "outcome": "success",
                             "guards": [{"guard": "identity", "ok": True}],
                             "timings": {"plan_seconds": 60.0, "apply_seconds": 780.0},
                             "lease_handoff": {"generation": 3}})
    w("deploy/infrastructure-planned.json", planned_infrastructure({"resource_changes": [
        {"type": "aws_ecs_task_definition", "change": {"actions": ["create"], "after": {
            "family": "fixture-pipeline", "cpu": "1024", "memory": "4096", "runtime_platform": [{"cpu_architecture": "ARM64"}]}}},
        {"type": "aws_db_instance", "change": {"actions": ["create"], "after": {
            "instance_class": "db.t4g.micro", "allocated_storage": 20, "engine": "postgres", "multi_az": False}}},
        {"type": "aws_sfn_state_machine", "change": {"actions": ["create"], "after": {"name": "fixture-prepare"}}},
        {"type": "aws_cloudwatch_log_group", "change": {"actions": ["create"], "after": {"name": "/pdr/fixture/pipeline",
                                                                                         "retention_in_days": 3}}}]}))
    orch = {"prepare": ("seed", "pbm", "synthea"), "lakehouse-full-refresh": ("lakehouse",), "smart-key-writer": ("fhir-clients",)}
    m, steps = 16, []
    for machine, names in orch.items():
        states, tasks = [], []
        start = m
        for n in names:
            states.append({"name": n, "entered_at": at(m), "exited_at": at(m + 4), "seconds": 240.0})
            tasks.append({"state": n, "result": "TaskSucceeded", "family": f"fixture-{n}", "cpu": "1024", "memory": "4096",
                          "startup_seconds": 45.0, "pull_seconds": 30.0, "run_seconds": 190.0, "exit_codes": [0]})
            steps.append({"step": n, "exit_code": 0, "seconds": 185.0, "cgroup_memory_peak_mb": 900.0, "mean_cpu_pct": 60.0,
                          "artifacts_published": {"files": 10, "bytes": 1048576} if n in ("seed", "pbm", "synthea") else None})
            m += 4
        w(f"smoke/orchestration/{machine}.json", {"machine": machine, "status": "SUCCEEDED", "started_at": at(start),
                                                  "stopped_at": at(m), "seconds": (m - start) * 60.0, "states": states,
                                                  "tasks": tasks, "errors": [], "retries": 0, "throttling": 0,
                                                  "timeouts": 0, "aborted": False})
    w("smoke/steps/all.json", {"steps": steps, "dbt": [{"pass": 120, "warn": 0, "error": 0, "skip": 0, "no_op": None,
                                                         "total": 120}]})
    w("smoke/smoke.json", {"stage": "smoke", "started_at": at(16), "finished_at": at(m), "outcome": "success",
                           "guards": [{"guard": "identity", "ok": True}],
                           "cost": [{"state": "ok", "projected_usd": 1.1, "allocation_usd": 3}], "actions": []})
    w("export/export.json", {"stage": "export", "started_at": at(m), "finished_at": at(m + 2), "outcome": "success"})
    w("destroy/destroy.json", {"stage": "destroy", "started_at": at(m + 2), "finished_at": at(m + 20), "outcome": "success",
                               "lease": {"adopted": True, "generation": 5}, "registry_status": "audited-clean",
                               "evidence_verification": "verified", "guards": [{"guard": "identity", "ok": True}]})
    w("destroy/infrastructure-observed.json", {"resource_count": 4, "by_kind": {"db-instance": 1, "log-group": 1,
                                                                                 "state-machine": 1, "task-definition": 1},
                                               "resources": []})
    w("audit/audit.json", {"stage": "audit", "started_at": at(m + 21), "finished_at": at(m + 22), "outcome": "success",
                           "audit": {"residual": [], "listing_errors": []}, "agreement": "consistent",
                           "lease": {"status": "released"}, "guards": [{"guard": "identity", "ok": True}]})
    w("report/report.json", {"stage": "report", "outcome": "success", "clean": True, "finished_at": at(m + 23),
                             "execution_cost": {"infrastructure_hours": 0.75, "estimate_usd": 1.2}})


FIXTURE_DIGESTS = {"schema": "pdr-image-digests/1", "release": "v0.8.0-rc.1", "commit": "0" * 40,
                   "images": {"pipeline": {"repository": "pdr-images/pipeline", "digest": "sha256:" + "f" * 64,
                                           "tag": "v0.8.0-rc.1", "scan": {"status": "COMPLETE", "critical": 0, "high": 0},
                                           "sbom_sha256": "e" * 64, "provenance": "attested"}}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("package")
    p.add_argument("--dir", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--phase", choices=("pre-cleanup", "final"), default="final")
    f = sub.add_parser("fixture")
    f.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "fixture":
        recs = a.out / "records"
        fixture_records(recs)
        pkg, comp, problems = build(recs, a.out, "final", repo=repository_facts(), digests=FIXTURE_DIGESTS, fixture=True)
    else:
        pkg, comp, problems = build(a.dir, a.out, a.phase)
    print(json.dumps({"package": str(pkg), "completeness": comp, "problems": problems}, indent=2))
    return 0 if not problems and evidence.verify(pkg) == [] else 1


if __name__ == "__main__":
    sys.exit(main())
