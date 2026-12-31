#!/usr/bin/env python3
"""The campaign controller (0.8-14, D-80, document 22): the `aws` backend of the lifecycle stages
that `tools/lifecycle/simulate.py` runs against the fake cloud.

    campaign.py preflight --release R --campaign C --account A [--out DIR]
    campaign.py deploy    --release R --campaign C --images FILE --out DIR
    campaign.py smoke     --campaign C --deployment-id D --out DIR
    campaign.py benchmark --campaign C --deployment-id D --out DIR
    campaign.py export    --campaign C --deployment-id D --out DIR
    campaign.py destroy   --campaign C --deployment-id D --export-result R [--evidence-sums FILE] --out DIR
    campaign.py audit     --campaign C --deployment-id D --out DIR
    campaign.py report    --campaign C --deployment-id D --dir DIR

**Offline only.** Nothing here has run against AWS. The template that calls it
(`infra/github/templates/campaign.yml`) cannot run (D-38). C1 needs its own authorization.

Each stage runs in its own job, with its own role (document 17). What one job leaves for the next:

- in the state bucket (deploy and cleanup roles):
  - `campaigns/<id>.campaign.json`: the campaign record, with the lease ownership;
  - `campaigns/<id>.tfvars.json`: the variables, needed by any later destroy (A-65);
  - the Terraform state;
- in the campaign's evidence bucket (run role): the stage records `stages/<stage>.json`;
- the deployment ID, as a job output (not a secret).

The lease (A-71, A-72, A-77): the deploy job acquires the campaign lease with a TTL covering the
run jobs. The run role can neither read nor write leases, so the smoke, benchmark and export jobs
do not renew it. The destroy job adopts the lease, renews it while it works and releases it.
Holding the lease is checked before every mutating step: an intent write before `terraform
apply`, and before every deletion (through the cleanup's executor). A lost lease interrupts
Terraform (`tools/lifecycle/supervise.py`), records the operations that may have started, keeps
the state and evidence, never reports the deployment clean, and hands it to the emergency cleanup
(`cleanup.yml`, document 19).

Not relying on `if: always()` alone: if export, destroy or audit never run (a runner lost, the
workflow cancelled twice), the registry entry written before any resource, its expiry, the
lease's expiry with the run's terminal state, the watchdog (cost) and the emergency cleanup
(removal) remain. A stage that finds the deployment in an unexpected state refuses and says so;
it never guesses.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import cleanup as C
from pdr_lifecycle import inventory, teardown
from pdr_lifecycle import lease as L
from pdr_lifecycle.tags import PROJECT

from tools.evidence import collector
from tools.inputs import campaign as campaign_inputs
from tools.lifecycle import evidence, preflight
from tools.lifecycle import image_digests as D
from tools.lifecycle import supervise as S
from tools.security import publication
from tools.security.sanitize import Sanitizer

REGION = C.REGION
ROLES = {"deploy": "pdr-github-deploy", "smoke": "pdr-github-run", "benchmark": "pdr-github-run",
         "export": "pdr-github-run", "destroy": "pdr-github-cleanup", "audit": "pdr-github-audit",
         "reconcile": "pdr-github-cleanup"}
# Job timeouts of campaign.yml (the platform bounds); no new operation starts after the internal
# deadline, which leaves time to interrupt Terraform and to record what happened.
JOB_TIMEOUT_S = {"deploy": 55 * 60, "smoke": 55 * 60, "benchmark": 600 * 60, "export": 55 * 60,
                 "destroy": 55 * 60, "audit": 30 * 60, "reconcile": 10 * 60}
DEADLINE_MARGIN_S = 10 * 60
# The campaign lease (A-77): it must outlive the run jobs, which cannot renew it. Its expiry plus
# the run's terminal state is what lets the emergency cleanup take over if the run dies.
RUN_JOBS_WITHOUT_LEASE = ("smoke", "export")  # benchmark adds 600 min: refused without A-80
QUEUE_MARGIN_S = 35 * 60
# smoke: 55 min since B2 (D-89): prepare (4 tasks) then lakehouse-full-refresh (7 tasks), each a new
# Fargate task (estimate 25 to 40 min at 1x); still inside one 3600 s role session.
LEASE_TTL_S = sum(JOB_TIMEOUT_S[j] for j in RUN_JOBS_WITHOUT_LEASE) + QUEUE_MARGIN_S  # 2 h 25 min
LEASE_SAFETY_S, HEARTBEAT_S, MIN_VALIDITY_S = 600, 300, 300
MAX_RUNTIME_MARGIN_S = 900  # holder max_runtime = seconds to the registry expiry plus this
AUTH_ERRORS = {"ExpiredToken", "ExpiredTokenException", "InvalidClientTokenId", "UnrecognizedClientException",
               "RequestExpired", "InvalidToken"}
FORBIDDEN_TYPES = {"aws_iam_user", "aws_iam_access_key", "aws_iam_openid_connect_provider", "aws_budgets_budget",
                   "aws_cloudtrail", "aws_iam_user_policy", "aws_organizations_account", "aws_default_vpc"}
JOB_OUTPUT = "deployment.json"
CLEANUP_STAGES = ("destroy", "audit", "reconcile")
EXIT = {"success": 0, "skipped": 0, "failure": 1, "refused": 2, "recovery": 3, "cancelled": 130}
# ADR 0014 D5: the deploy's phases. `apply_started` turns true, and is written to deployment.json
# (a job artifact), before `terraform apply` is called, so a record that still says false after a
# recovery is evidence that nothing was applied. A missing or unreadable record proves nothing.
PRE_APPLY_PHASES = ("registry", "lease", "records", "init", "plan", "plan-checks")
DEPLOY_STATES = ("applied", "failed before apply", "apply interrupted", "partial provisioning possible", "unknown")


@dataclass(frozen=True)
class Spec:
    """What the controller needs to know about a campaign beyond the cost model."""
    campaign: str
    profile: str  # infra/terraform/profiles/<profile>.tfvars.json
    workload: tuple  # (state machine definition name, input) run in order by the smoke stage
    benchmark: bool  # whether the benchmark job has work (C2 and later)
    images: tuple = ("pipeline",)  # images pulled from the persistent registry (A-81); never k6 before C3


# The C1 workload (A-79, D-81; B2, D-89): prepare (seed, pbm, synthea), one full lakehouse refresh
# on the data it published to the deployment's artifacts, then the SMART key writer (it reads the
# lakehouse).
SPECS = {"C1-smoke": Spec("C1-smoke", "smoke", (("prepare", {}), ("lakehouse-full-refresh", {}),
                                               ("smart-key-writer", {})), False)}


class Refused(RuntimeError):
    pass


class Recovery(RuntimeError):
    """The deployment must go to controlled recovery (the emergency cleanup)."""


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def error_code(exc: Exception) -> str:
    return getattr(exc, "response", {}).get("Error", {}).get("Code", "") if hasattr(exc, "response") else ""


def is_auth_error(exc: Exception) -> bool:
    return error_code(exc) in AUTH_ERRORS


# --- cost model ------------------------------------------------------------------------------------

def campaign_costs(campaign: str, model: dict | None = None, estimate: dict | None = None) -> dict:
    """Allocation, window and estimated hourly rate of a campaign, from the cost model (estimates at
    list prices, never billed amounts)."""
    model = model or json.loads((ROOT / "cost/cost-model.json").read_text())
    c = next((x for x in model["campaigns"] if x["id"] == campaign), None)
    if c is None:
        raise Refused(f"campaign {campaign} is not in the cost model")
    alloc = model["budget"]["allocations_usd"][c["allocation"]]
    hours = float(c["params"]["infra_hours"])
    est = estimate or preflight.estimate_now()
    total = next(x for x in est["campaigns"] if x["id"] == campaign)["total_with_contingency_usd"]
    return {"allocation_usd": float(alloc), "window_hours": min(hours, model["budget"]["max_lifetime_hours"]),
            "estimate_usd": float(total), "hourly_usd": float(total) / hours}


def cost_guard(costs: dict, deployed_at: dt.datetime, at: dt.datetime, limit_usd: float | None = None) -> dict:
    """Projected spend from elapsed time and the estimated hourly rate. An estimate: the billed
    amount arrives later (Cost Explorer, 0.8-05), and an AWS budget alert is not a hard cap.
    0.8-86: the limit is this run's budget (run_budget, recorded by the preflight and the deploy),
    which counts every earlier attempt; the campaign allocation applies only when no limit is given."""
    hours = max(0.0, (at - deployed_at).total_seconds() / 3600)
    projected = hours * costs["hourly_usd"]
    limit = costs["allocation_usd"] if limit_usd is None else limit_usd
    state = "stop" if projected >= STOP_FRACTION * limit else "ok"
    return {"elapsed_hours": round(hours, 3), "projected_usd": round(projected, 4),
            "allocation_usd": costs["allocation_usd"], "limit_usd": limit, "state": state, "basis": "estimate"}


# --- deployment identity, variables and plan checks -------------------------------------------------

EXPERIMENT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,15}$")  # modules/context
CONTEXT_DEPLOYMENT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{3,39}$")  # modules/context


def new_deployment_id(profile: str, at: dt.datetime, token: str | None = None) -> tuple[str, str]:
    """A unique ID per deployment: profile, UTC minute and a random suffix. The lease's
    If-None-Match create and the registry check make a collision refuse, never share."""
    token = token or secrets.token_hex(2)
    experiment = f"{at.strftime('%m%d%H%M')}-{token}"
    dep = f"{profile}-{experiment}"
    if not (EXPERIMENT_ID.match(experiment) and CONTEXT_DEPLOYMENT_ID.match(dep) and C.DEPLOYMENT_ID.match(dep)):
        raise Refused("generated deployment ID is not valid")
    return dep, experiment


def name_prefix(profile: str, experiment_id: str) -> str:
    return f"pdr-{profile}-{experiment_id}"


IMAGE = re.compile(r"^[a-z0-9.-]+(:[0-9]+)?/[a-z0-9._/-]+@sha256:[0-9a-f]{64}$")


def check_images(images: dict) -> list[str]:
    problems = [f"image {k}: not pinned by digest" for k, v in sorted(images.items()) if not IMAGE.match(str(v))]
    if "pipeline" not in images:
        problems.append("image pipeline: missing")
    return problems


def build_tfvars(spec: Spec, dep: str, experiment_id: str, account: str, release: str, expires: dt.datetime,
                 images: dict, owner: str, repository_arns: dict | None = None) -> dict:
    profile = json.loads((ROOT / f"infra/terraform/profiles/{spec.profile}.tfvars.json").read_text())
    pin = json.loads((ROOT / "upstream.lock").read_text())["pinned"]["version"]
    return {**profile, "account_id": account, "region": REGION, "environment": spec.profile,
            "experiment_id": experiment_id, "deployment_id": dep, "release": release, "upstream": pin,
            "owner": owner, "expires_at": iso(expires), "task_images": images,
            # A-81: with the persistent registry, Terraform refuses any image that is not one of its digests
            **({"image_repository_arns": repository_arns, "require_persistent_images": True} if repository_arns else {})}


def check_plan(plan: dict, dep: str, prefix: str) -> list[str]:
    """A deploy plan creates only: no update, replacement or deletion of anything that exists, no
    forbidden type, and every tagged resource carries this deployment's tags."""
    problems, creates = [], 0
    for rc in plan.get("resource_changes", []):
        actions, addr = rc["change"]["actions"], rc["address"]
        if rc.get("mode") == "data" or actions in (["no-op"], ["read"]):
            continue
        if actions != ["create"]:
            problems.append(f"{addr}: {'/'.join(actions)} (a deploy plan only creates)")
            continue
        creates += 1
        if rc["type"] in FORBIDDEN_TYPES:
            problems.append(f"{addr}: type {rc['type']} is never created by a campaign")
        after = rc["change"].get("after") or {}
        tags = after.get("tags_all")
        if isinstance(tags, dict) and (tags.get("pdr:deployment-id") != dep or tags.get("pdr:project") != PROJECT):
            problems.append(f"{addr}: tags do not name this deployment")
        for key in ("name", "bucket", "identifier", "family"):
            v = after.get(key)
            if isinstance(v, str) and v.startswith("pdr-") and not v.startswith(prefix):
                problems.append(f"{addr}: {key} is outside the campaign prefix")
    if not creates:
        problems.append("the plan creates nothing")
    return problems


# --- context -----------------------------------------------------------------------------------------

class Context:
    def __init__(self, args, session, clock=now, monotonic=time.monotonic, terraform="terraform",
                 cancel: threading.Event = S.CANCEL, sleep=time.sleep):
        self.args, self.session, self.clock, self.monotonic = args, session, clock, monotonic
        self.terraform, self.cancel, self.sleep = terraform, cancel, sleep
        self.started = monotonic()
        self.deadline = self.started + JOB_TIMEOUT_S[args.stage] - DEADLINE_MARGIN_S \
            if args.stage in JOB_TIMEOUT_S else self.started + 600
        # D-117: records are made in a private place; publish() moves the checked copy to the job's artifact
        self.public, self.out = Path(args.out), publication.private_dir("pdr-stage-")
        self.withheld = True  # until a publication succeeds
        self.record: dict = {"stage": args.stage, "campaign": args.campaign, "started_at": iso(clock()),
                             "guards": [], "actions": [], "outcome": None}

    def guard(self, name: str, ok: bool, detail: str = "") -> None:
        self.record["guards"].append({"guard": name, "ok": ok, "detail": "" if ok else detail})
        if not ok:
            raise Refused(f"{name}: {detail}")

    def check_cancel(self, before: str) -> None:
        if self.cancel.is_set():
            raise Recovery(f"cancelled before {before}")
        if self.monotonic() >= self.deadline:
            raise Recovery(f"internal deadline reached before {before}")

    def identity(self) -> str:
        """The assumed role of this stage, in the account named by the role ARN secret."""
        account = account_from_arn(os.environ.get("PDR_ROLE_ARN", ""))
        ident = self.session.client("sts").get_caller_identity()
        errors = C.check_identity(ident, account, ROLES[self.args.stage])
        self.guard("identity", not errors, "; ".join(errors))
        return account

    def write(self, name: str, doc: dict) -> Path:
        self.out.mkdir(parents=True, exist_ok=True)
        p = self.out / name
        p.write_text(json.dumps(doc, indent=2, default=str) + "\n")
        return p


    def job_output(self, doc: dict) -> None:
        """deployment.json, which the destroy and audit jobs need whatever happens to the other records: published
        at once, and kept when they are withheld, because only these fields and forms are accepted."""
        if not publication.is_job_record(JOB_OUTPUT, json.dumps(doc), {}):
            raise Refused("deployment.json: a field or a form that is not expected")
        self.write(JOB_OUTPUT, doc)
        self.public.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.out / JOB_OUTPUT, self.public / JOB_OUTPUT)

    def publish(self) -> str:
        """The records reach the job's artifact sanitized and checked, or not at all. Never raises."""
        try:
            publication.publish(self.out, self.public)
            self.withheld = False
            return ""
        except publication.Withheld as exc:
            return str(exc)
        except Exception as exc:  # noqa: BLE001
            try:
                publication.withhold(self.public, f"publication failed: {type(exc).__name__}",
                                     publication.job_records([self.public], {}))
            except OSError:
                shutil.rmtree(self.public, ignore_errors=True)
            return f"publication failed: {type(exc).__name__}"


def account_from_arn(arn: str) -> str:
    m = re.fullmatch(r"arn:aws:iam::" r"(\d{12}):role/[\w+=,.@/-]+", arn or "")
    return m.group(1) if m else ""


def s3_json(s3, bucket: str, key: str) -> tuple[dict | None, str | None]:
    try:
        got = s3.get_object(Bucket=bucket, Key=key)
    except Exception as exc:
        if isinstance(L.S3Store._classify(exc), L.NotFound):
            return None, None
        raise
    return json.loads(got["Body"].read()), got["ETag"]


def put_json(s3, bucket: str, key: str, doc: dict, *, if_match: str | None = None, create: bool = False) -> str:
    kw = {"IfMatch": if_match} if if_match else {"IfNoneMatch": "*"} if create else {}
    return s3.put_object(Bucket=bucket, Key=key, Body=(json.dumps(doc, indent=2, default=str) + "\n").encode(),
                         ContentType="application/json", **kw)["ETag"]


def unresolved_deployments(doc: dict | None) -> str:
    """Why no new deployment may start, or "". Another deployment active; or (A-78) an earlier
    one that is not audited clean: a destroyed or audit-failed entry may still hold resources, and
    the cleanup resolves it before any new execution."""
    deployments = (doc or {}).get("deployments", [])
    active = [d for d in deployments if d.get("status", "active") == "active"]
    if active:
        return f"another deployment is active in the registry ({len(active)})"
    open_ = [d for d in deployments if d.get("status") != "audited-clean"]
    if open_:
        return f"an earlier deployment is not audited clean ({len(open_)}): resolve it with cleanup.yml first"
    return ""


def register(s3, bucket: str, dep: str, prefix: str, expires: dt.datetime, attempts: int = 3,
             run_limit_usd: float | None = None) -> str:
    """Add this deployment to the registry before any resource exists (ADR 0008), with a
    conditional write; refuse if another deployment is active."""
    for _ in range(attempts):
        doc, etag = s3_json(s3, bucket, C.REGISTRY_KEY)
        doc = doc or {"deployments": []}
        refusal = unresolved_deployments(doc)
        if refusal:
            raise Refused(refusal)
        if any(d.get("deployment_id") == dep for d in doc["deployments"]):
            raise Refused("the deployment ID is already in the registry")
        entry = {"project": PROJECT, "deployment_id": dep, "region": REGION, "name_prefix": prefix,
                 "expires_at": iso(expires), "status": "active"}
        if run_limit_usd is not None:
            entry["run_limit_usd"] = run_limit_usd  # 0.8-86: read by the in-run cost guard
        doc["deployments"].append(entry)
        try:
            put_json(s3, bucket, C.REGISTRY_KEY, doc, if_match=etag, create=etag is None)
            return "registered"
        except Exception as exc:
            if isinstance(L.S3Store._classify(exc), L.PreconditionFailed):
                continue
            raise
    raise Refused("the registry changed on every attempt")


def holder_for(run_id: str, expires: dt.datetime, at: dt.datetime, owner_id: str = "") -> L.Holder:
    """The campaign holder's platform bound is its whole window: no takeover by runtime alone
    before the registry expiry; before it only the run's terminal state proves it gone (A-72)."""
    bound = int((expires - at).total_seconds()) + MAX_RUNTIME_MARGIN_S
    return L.Holder("campaign", run_id, max(bound, LEASE_TTL_S), owner_id=owner_id)


def run_id() -> str:
    return os.environ.get("GITHUB_RUN_ID", "local")


# --- Terraform ---------------------------------------------------------------------------------------

def log_tail(text: str, limit: int = 20000) -> str:
    """The end of an output, sanitized before it is cut: half a value no longer has the form the sanitizer knows (D-125)."""
    text = Sanitizer(publication.live_values()).text(text)
    if len(text) <= limit:
        return text
    return "[earlier output left out]\n" + text[-limit:].partition("\n")[2]


def tf(ctx: Context, *args: str, log: str) -> subprocess.CompletedProcess:
    root = str(ROOT / "infra/terraform/roots/campaign")
    r = subprocess.run([ctx.terraform, f"-chdir={root}", *args], capture_output=True, text=True)
    (ctx.out / log).write_text(log_tail(r.stdout) + log_tail(r.stderr))
    return r


def supervised(ctx: Context, lease: L.Lease, args: list[str], log: str) -> dict:
    """terraform apply or destroy under the heartbeat; interrupted on lease loss, deadline or
    cancellation (supervise.py)."""
    lost = threading.Event()

    def on_lost(reason: str):
        ctx.record.setdefault("lease_events", []).append(reason)
        lost.set()
    root = str(ROOT / "infra/terraform/roots/campaign")
    with L.Heartbeat(lease, HEARTBEAT_S, on_lost):
        result = S.supervise([ctx.terraform, f"-chdir={root}", *args], log=ctx.out / log, deadline=ctx.deadline,
                             lost=lost, cancel=ctx.cancel, monotonic=ctx.monotonic)
    ctx.record["actions"].append({"action": f"terraform {args[0]}", **{k: result[k] for k in (
        "exit", "interrupted", "signals", "potentially_started")}})
    return result


# --- stages -------------------------------------------------------------------------------------------

def stage_preflight(ctx: Context) -> str:
    """No AWS credentials (environment aws-preflight holds only the account ID): the release gate,
    the account and region, the estimate, the lease coverage of the run jobs and the spec. The
    registry is read again by deploy, under its own role."""
    a = ctx.args
    spec = SPECS.get(a.campaign)
    ctx.guard("campaign known to the controller", spec is not None, f"{a.campaign} has no controller spec")
    ctx.guard("lease covers the run jobs", not spec.benchmark,
              "the benchmark job outlives the campaign lease: run-role lease renewal (A-80) is required")
    costs = campaign_costs(a.campaign)
    ctx.guard("estimate within allocation", costs["estimate_usd"] <= costs["allocation_usd"],
              f"USD {costs['estimate_usd']:.2f} over USD {costs['allocation_usd']:.2f}")
    gates = json.loads((ROOT / "release-gates.json").read_text())
    for name, (ok, msg) in (("release gate", preflight.gate_condition(gates, a.release, "aws", a.campaign)),
                            ("account and region", preflight.account_condition(a.account, REGION, "aws", REGION))):
        ctx.guard(name, ok, msg)
    ctx.record["costs"] = costs
    ctx.guard("planned execution", a.execution in (1, 2),
              f"execution {a.execution}: at most two planned executions; a retry needs a new authorization")
    if a.execution == 2:
        gate = second_execution_gate(Path(a.previous_dir) if a.previous_dir else None, costs["allocation_usd"],
                                     billed_usd=a.previous_billed_usd, finance=load_finance(a.release, a.campaign))
        ctx.record["second_execution"] = gate
        for name, ok, detail in gate["conditions"]:
            ctx.guard(f"second execution: {name}", ok, detail)
    else:
        ctx.guard("no previous execution given for the first", not a.previous_dir,
                  "--previous-dir is only for --execution 2")
    # 0.8-86: this run's budget, handed to the deploy (registry entry) and used by the in-run guard
    budget = run_budget(load_finance(a.release, a.campaign), a.execution,
                        e1=(ctx.record.get("second_execution") or {}).get("e1_usd"), billed_usd=a.previous_billed_usd)
    ctx.record["run_budget"] = budget
    name, ok, detail = budget["condition"]
    ctx.guard(name, ok, detail)
    return "success"


# --- the second planned execution (owner's financial controls, 2026-12-11) -------------------------
# One execution at the planned activity: USD 1.08 with contingency at 3 infrastructure hours, about
# USD 0.10 more per extra hour (estimates at list prices; docs/evidence/v0.8.0/c1-cost-reassessment.md
# section 5, tests/test_campaign.py checks them against cost/estimate.py).
EXECUTION_USD_AT_3H, EXTRA_HOUR_USD, PLANNED_HOURS = 1.08, 0.10, 3.0
RESERVE_USD = 0.30  # cleanup, audit and reconciliation; never used to start work
MAX_FIRST_EXECUTION_HOURS = 5.0


def execution_cost_estimate(hours: float) -> float:
    """Conservative cost of one execution from its measured infrastructure hours: the model's
    figure, never below the planned execution, rounded up to the cent."""
    import math
    cents = (EXECUTION_USD_AT_3H + EXTRA_HOUR_USD * max(0.0, hours - PLANNED_HOURS)) * 100
    return math.ceil(round(cents, 6)) / 100  # round first: 1.18 must not become 1.19 through float error


def infrastructure_hours(stages: dict) -> float | None:
    """From the deploy stage's start (before the first create) to the destroy stage's end (after
    the deletions were confirmed): an over-estimate, never an under-estimate."""
    try:
        start = dt.datetime.fromisoformat(stages["deploy"]["started_at"])
        end = dt.datetime.fromisoformat(stages["destroy"]["finished_at"])
    except (KeyError, AttributeError, ValueError):
        return None
    return max(0.0, (end - start).total_seconds() / 3600)


# --- cumulative financial control across candidates (0.8-74, D-102) -------------------------------
LEDGER = ROOT / "cost" / "campaign-ledger.json"
CLOSED = ("retired", "consumed")  # an earlier candidate's spend is final only when it is closed


def _usd(x) -> bool:
    """A non-negative, finite amount (NaN and infinity are never a limit or a spend)."""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x >= 0


def load_finance(version: str, campaign: str) -> dict:
    """The financial evidence the cumulative control reads: release gates (each candidate's recorded
    spend), the cost model (allocations) and the campaign ledger (billed gross amounts). A missing or
    unreadable file is kept as None: the control then refuses."""
    def read(path):
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return None
    return {"version": version, "campaign": campaign, "gates": read(ROOT / "release-gates.json"),
            "model": read(ROOT / "cost" / "cost-model.json"), "ledger": read(LEDGER)}


def finance_basis(finance: dict | None, billed_usd: float | None = None) -> dict:
    """The evidence every financial limit reads (0.8-74, 0.8-86): the limits, what earlier candidates
    of the campaign cost, and what the whole project has spent. Shared by the second-execution gate,
    the preflight's run budget and, through it, the in-run cost guard. Fail-closed: any problem
    leaves the figures None."""
    f = finance or {}
    gates, model, ledger = f.get("gates"), f.get("model"), f.get("ledger")
    version, campaign = f.get("version"), f.get("campaign")
    problems = []
    if not all(isinstance(x, dict) for x in (gates, model, ledger)):
        problems.append("release gates, cost model or campaign ledger missing or unreadable")
        gates, model, ledger = gates or {}, model or {}, ledger or {}
    alloc = (model.get("budget") or {}).get("allocations_usd") or {}
    camp = next((c for c in model.get("campaigns", []) if c.get("id") == campaign), None)
    cap_campaign = alloc.get(camp["allocation"]) if camp else None
    total, reserve_global = alloc.get("total"), alloc.get("contingency")
    if not (_usd(cap_campaign) and _usd(total) and _usd(reserve_global)):
        problems.append(f"no allocation, total or contingency for {campaign} in the cost model")
    elif round(sum(v for k, v in alloc.items() if k != "total"), 2) != round(total, 2):
        problems.append("the allocations do not add up to the total")
    cands = gates.get("candidates", [])
    mine = [c for c in cands if c.get("version") == version]
    if len(mine) != 1 or mine[0].get("status") != "authorized" or campaign not in mine[0].get("campaigns", []):
        problems.append(f"{version} is not one authorized candidate of {campaign}")
    cap_candidate = mine[0].get("max_authorized_aws_spend_usd") if len(mine) == 1 else None
    if not _usd(cap_candidate):
        problems.append(f"{version} has no spend cap")
    others = [c for c in cands if c.get("version") != version]
    unrecorded = [str(c.get("version")) for c in others if not _usd(c.get("recorded_aws_spend_usd"))]
    if unrecorded:
        problems.append(f"recorded spend missing or negative: {', '.join(unrecorded)}")
    earlier = {c["version"]: c.get("recorded_aws_spend_usd") for c in others if campaign in c.get("campaigns", [])}
    still_open = sorted(c["version"] for c in others if campaign in c.get("campaigns", []) and c.get("status") not in CLOSED)
    if still_open:
        problems.append(f"earlier candidates not closed, their spend is not final: {', '.join(still_open)}")
    if ledger.get("basis") != "gross":
        problems.append("the campaign ledger is not gross (credits are never deducted)")
    if billed_usd is not None and not _usd(billed_usd):
        problems.append(f"billed amount {billed_usd!r} is not a gross amount")
    groups, covered = [], set()
    for g in ledger.get("billed", []):
        if g.get("campaign") != campaign:
            continue
        cov = g.get("covers") or []
        if not _usd(g.get("billed_gross_usd")) or not cov or any(v not in earlier for v in cov) or covered & set(cov):
            problems.append(f"ledger entry {g.get('id')!r}: needs a gross amount and earlier candidates covered once")
            continue
        covered |= set(cov)
        groups.append((g["billed_gross_usd"], cov))
    b = {"problems": problems, "cap_campaign": cap_campaign, "cap_candidate": cap_candidate, "prior_usd": None,
         "global_prior_usd": None, "global_free_usd": None}
    if not problems:
        def booked(vs):
            return sum(earlier[v] for v in vs)
        above = sum(max(0.0, g - booked(cov)) for g, cov in groups)  # billing above the booked figures
        operations = sum(x.get("gross_usd", 0) for x in ledger.get("outside_campaigns", []) if _usd(x.get("gross_usd")))
        b.update(prior_usd=round(sum(max(g, booked(cov)) for g, cov in groups) + booked(set(earlier) - covered), 2),
                 global_prior_usd=round(sum(c.get("recorded_aws_spend_usd") for c in others) + above + operations, 2),
                 global_free_usd=round(total - reserve_global, 2), total_usd=total, reserve_global_usd=reserve_global)
    return b


def cumulative_finance(e1: float | None, finance: dict | None, billed_usd: float | None = None) -> dict:
    """0.8-74: the second execution only within every limit, counting what every earlier attempt cost.

    - Earlier attempts: each earlier candidate of the campaign must be closed (retired or consumed)
      with a recorded spend; that booked figure is a floor. A billed gross amount in the ledger
      replaces the booked figures of the candidates it covers only when it is higher: billing that
      cannot be split, or that arrives low (credits, a partial month), never lowers the count.
    - The next execution: max(USD 1.08, E1); a reserve of USD 0.30 for cleanup, audit and
      reconciliation.
    - Limits: the campaign's allocation (the C1 cap), the candidate's own cap, and the overall
      budget without its contingency reserve (all campaigns' recorded spend plus project operations).
    - Gross only: the ledger must say `basis: gross`; credits are never deducted. Missing or
      inconsistent evidence refuses."""
    b = finance_basis(finance, billed_usd)
    problems, cap_campaign, cap_candidate = b["problems"], b["cap_campaign"], b["cap_candidate"]
    out = {"prior_usd": b["prior_usd"], "next_usd": None, "reserve_usd": RESERVE_USD, "campaign_total_usd": None,
           "global_total_usd": None, "problems": problems}
    if not problems and e1 is not None:
        nxt = max(EXECUTION_USD_AT_3H, e1)
        run = round(e1 + nxt + RESERVE_USD, 2)
        out.update(next_usd=nxt, run_usd=run, campaign_total_usd=round(b["prior_usd"] + run, 2),
                   global_total_usd=round(b["global_prior_usd"] + run, 2))
    computed = out["campaign_total_usd"] is not None
    out["conditions"] = [
        ("financial evidence complete", not problems, "; ".join(problems) or "complete"),
        ("cumulative spend within the campaign allocation", computed and out["campaign_total_usd"] <= cap_campaign,
         (f"earlier {out['prior_usd']} + this run and the next with the reserve {out.get('run_usd')} = "
          f"{out['campaign_total_usd']} against USD {cap_campaign}")),
        ("within the candidate's cap", computed and out["run_usd"] <= cap_candidate,
         f"{out.get('run_usd')} against the cap USD {cap_candidate}"),
        ("overall budget outside the reserve", computed and out["global_total_usd"] <= b["global_free_usd"],
         f"{out['global_total_usd']} against USD {b.get('total_usd')} less the USD {b.get('reserve_global_usd')} reserve"),
    ]
    return out


STOP_FRACTION = 0.9  # the in-run guard stops before the limit: its projection is checked between steps


def run_budget(finance: dict | None, execution: int, e1: float | None = None, billed_usd: float | None = None) -> dict:
    """0.8-86: what this execution may spend, from the same basis as the second-execution gate.

    The tightest of the candidate's cap, the campaign allocation less earlier candidates, and the
    overall budget without its reserve less the project's spend; for execution 2, less E1 too. The
    USD 0.30 reserve is held back for stopping work, the destroy, the audit and reconciliation, so
    an exhausted run budget never leaves the cleanup without room. Billing arrives hours to a day
    late, so the guard works from estimates (elapsed hours at the model's rate), never from bills,
    and stops at 90 % of the limit. Fail-closed: a problem, or less than one planned execution
    (USD 1.08), refuses."""
    b = finance_basis(finance, billed_usd)
    problems = list(b["problems"])
    if execution not in (1, 2):
        problems.append(f"execution {execution} is not planned")
    if execution == 2 and not _usd(e1):
        problems.append("execution 2 needs E1, the first execution's cost")
    limit = None
    if not problems:
        spent = e1 if execution == 2 else 0.0
        room = min(b["cap_candidate"] - spent, b["cap_campaign"] - b["prior_usd"] - spent,
                   b["global_free_usd"] - b["global_prior_usd"] - spent)
        limit = round(room - RESERVE_USD, 2)
    ok = limit is not None and limit >= EXECUTION_USD_AT_3H
    return {"run_limit_usd": limit, "stop_at_usd": None if limit is None else round(STOP_FRACTION * limit, 2),
            "reserve_usd": RESERVE_USD, "problems": problems,
            "condition": ("run budget for one planned execution", ok,
                          "; ".join(problems) or f"limit USD {limit} after the USD {RESERVE_USD} reserve, "
                                                  f"against USD {EXECUTION_USD_AT_3H} for one planned execution")}


def second_execution_gate(prev: Path | None, allocation_usd: float, billed_usd: float | None = None,
                          finance: dict | None = None) -> dict:
    """Every condition the owner set for the second execution, from the first execution's records
    (its report, destroy, audit and reconcile stage records). Fail-closed: a missing record is a
    failed condition. E1 is the larger of the model's estimate at the measured hours and the billed
    amount when one is given (billing arrives late; the estimate never waits for it)."""
    stages = {}
    for name in ("report", "deploy", "smoke", "destroy", "audit", "reconcile"):
        p = (prev / name / f"{name}.json") if prev else None
        stages[name] = json.loads(p.read_text()) if p and p.exists() else {}
    report, destroy, audit = stages["report"], stages["destroy"], stages["audit"]
    hours = infrastructure_hours(stages)
    e1 = None if hours is None else max(execution_cost_estimate(hours), billed_usd or 0.0)
    projection = None if e1 is None else round(e1 + max(EXECUTION_USD_AT_3H, e1) + RESERVE_USD, 2)
    residual = (audit.get("audit") or {}).get("residual")
    conditions = [
        ("records of the first execution", bool(report and destroy and audit), "report, destroy or audit record missing"),
        ("first execution passed", report.get("outcome") == "success" and report.get("clean") is True
         and stages["smoke"].get("outcome") == "success", "the workload, destroy or audit did not succeed"),
        ("independent audit completed and agrees", audit.get("outcome") == "success"
         and audit.get("agreement") == "consistent", f"audit {audit.get('outcome')}, agreement {audit.get('agreement')}"),
        ("no residual", residual == [] and not (audit.get("audit") or {}).get("listing_errors")
         and not stages["reconcile"].get("registry"), "a residual, a listing error or an audit-failed registry entry"),
        ("required evidence preserved", (report.get("evidence") or {}).get("complete") is True,
         f"evidence gaps: {', '.join((report.get('evidence') or {}).get('gaps', [])) or 'no evidence record'}"),
        ("at most 5 infrastructure hours", hours is not None and hours <= MAX_FIRST_EXECUTION_HOURS,
         f"{'unknown' if hours is None else f'{hours:.2f}'} h"),
        ("projection within the allocation", projection is not None and projection <= allocation_usd,
         f"E1 {e1} + max(1.08, E1) + {RESERVE_USD} = {projection} against USD {allocation_usd:.2f}"),
    ]
    # 0.8-74: the same projection, counting every earlier attempt, against every limit
    cumulative = cumulative_finance(e1, finance, billed_usd)
    conditions += cumulative.pop("conditions")
    return {"infrastructure_hours": None if hours is None else round(hours, 3), "e1_usd": e1, "cumulative": cumulative,
            "e1_basis": "billed" if billed_usd and e1 == billed_usd else "estimate (model at the measured hours)",
            "projection_usd": projection, "allocation_usd": allocation_usd, "reserve_usd": RESERVE_USD,
            "conditions": conditions, "eligible": all(ok for _, ok, _ in conditions)}


def stage_deploy(ctx: Context) -> str:
    # the fetched inputs live in a temporary folder that is removed on success, failure and refusal
    with tempfile.TemporaryDirectory(prefix="pdr-inputs-") as tmp:
        return deploy_with_inputs(ctx, Path(tmp))


def provisioned_databases(rds, prefix: str) -> dict:
    """What RDS really created, by instance: the campaign asks for major version 16 only."""
    out = {}
    for name in ("legacy", "catalog"):
        db = rds.describe_db_instances(DBInstanceIdentifier=f"{prefix}-{name}")["DBInstances"][0]
        out[name] = {"engine_version": db["EngineVersion"],
                     "parameters": [g["ParameterApplyStatus"] for g in db["DBParameterGroups"]]}
    return out


def wal2json_problem(version: str) -> str | None:
    """0.8-93: PostgreSQL 16.15 and later refuses wal2json by default, and cdc-sync needs it."""
    major, _, minor = version.partition(".")
    if major == "16" and minor.isdigit() and int(minor) < 15:
        return None
    return f"PostgreSQL {version} is not a version known to allow wal2json (16.0 to 16.14)"


def deploy_with_inputs(ctx: Context, inputs_dir: Path) -> str:
    a = ctx.args
    spec = SPECS.get(a.campaign)
    ctx.guard("campaign known to the controller", spec is not None, f"{a.campaign} has no controller spec")
    record = json.loads(Path(a.images).read_text()) if a.images else {}
    # A-81: the digest record of publish.yml (images/digests.json, reviewed into the repository); the
    # earlier map of full references stays for the offline simulation only.
    persistent = isinstance(record, dict) and "schema" in record
    problems = D.validate(record, spec.images) if persistent else check_images(record)
    if persistent and record.get("release") != a.release:
        problems.append(f"digest record is for {record.get('release')}, not {a.release}")
    if persistent and preflight.is_candidate(a.release):
        # B3 (D-89): a candidate's images are those built at the commit it pins
        gates = json.loads((ROOT / "release-gates.json").read_text())
        cand = next((c for c in gates.get("candidates", []) if c.get("version") == a.release), {})
        if not cand.get("commit") or record.get("commit") != cand.get("commit"):
            problems.append(f"digest record commit is not the commit pinned by candidate {a.release}")
    ctx.guard("images pinned by digest", not problems, "; ".join(problems))
    costs = campaign_costs(a.campaign)
    ctx.guard("estimate within allocation", costs["estimate_usd"] <= costs["allocation_usd"],
              f"USD {costs['estimate_usd']:.2f} over USD {costs['allocation_usd']:.2f}")
    account = ctx.identity()
    run_limit = parse_run_limit(a.run_limit_usd)
    ctx.guard("run budget from the preflight", run_limit is not None,
              f"--run-limit-usd {a.run_limit_usd!r}: the preflight's run budget, at least USD {EXECUTION_USD_AT_3H}, "
              "is required (0.8-86)")
    # 0.8-24: the workload's external files first. One that is missing or not the locked one stops the
    # campaign here, before the lease, the registry entry and any resource.
    input_files = campaign_inputs.lock()
    try:
        ctx.record["inputs"] = campaign_inputs.fetch(inputs_dir, input_files)
    except campaign_inputs.InputError as exc:
        ctx.guard("workload inputs", False, str(exc))
    s3 = ctx.session.client("s3")
    bucket = C.find_state_bucket(s3)
    at = ctx.clock()
    dep, experiment = new_deployment_id(spec.profile, at, a.token)
    prefix = name_prefix(spec.profile, experiment)
    expires = at + dt.timedelta(hours=costs["window_hours"])
    ctx.record.update(deployment_id=dep, name_prefix=prefix, expires_at=iso(expires), costs=costs)
    ctx.record.update(phase="registry", apply_started=False)
    ctx.job_output({"deployment_id": dep, "apply_started": False})  # the job output, before anything else
    # 0. a read-only look at the registry first: a deploy that the registry will refuse must not
    #    leave a lease behind (a lease can never be deleted, W4)
    ctx.guard("registry allows a new deployment", not (why := unresolved_deployments(s3_json(s3, bucket, C.REGISTRY_KEY)[0])),
              why)
    # 1. the lease, created with If-None-Match: a second campaign for the same ID cannot start
    ctx.record["phase"] = "lease"
    lease = L.Lease(L.S3Store(s3, bucket), dep, holder_for(run_id(), expires, at), LEASE_TTL_S, LEASE_SAFETY_S,
                    monotonic=ctx.monotonic)
    try:
        lease.acquire()
    except L.LeaseError as exc:
        ctx.guard("lease", False, str(exc))
    # 2. the registry entry, before any resource (the watchdog and the cleanup can find it)
    ctx.record["registry"] = register(s3, bucket, dep, prefix, expires, run_limit_usd=run_limit)
    # 3. the campaign record and the variables (any later destroy needs them, A-65)
    ctx.record["phase"] = "records"
    images, repository_arns = D.resolve(record, account) if persistent else (record, None)
    tfvars = build_tfvars(spec, dep, experiment, account, a.release, expires, images,
                          os.environ.get("GITHUB_REPOSITORY_OWNER", "owner"), repository_arns)
    put_json(s3, bucket, f"campaigns/{dep}.tfvars.json", tfvars, create=True)
    put_json(s3, bucket, f"campaigns/{dep}.campaign.json", {
        "deployment_id": dep, "campaign": a.campaign, "release": a.release, "run_id": run_id(),
        "name_prefix": prefix, "deployed_at": iso(at), "expires_at": iso(expires), "lease": lease.ownership()},
        create=True)
    # 4. plan, checked, then apply of that saved plan
    ctx.check_cancel("terraform init")
    ctx.record["phase"] = "init"
    init = tf(ctx, "init", "-input=false", "-no-color", "-reconfigure", *C.backend_args(bucket, dep), log="init.log")
    if init.returncode != 0:
        raise Recovery("terraform init failed")
    with tempfile.TemporaryDirectory() as tmp:
        vf, plan_file = Path(tmp) / "campaign.tfvars.json", Path(tmp) / "campaign.tfplan"
        vf.write_text(json.dumps(tfvars))
        ctx.check_cancel("terraform plan")
        ctx.record["phase"] = "plan"
        lease.ensure(MIN_VALIDITY_S)
        t_plan = ctx.monotonic()
        plan = tf(ctx, "plan", "-input=false", "-no-color", "-lock-timeout=5m", f"-var-file={vf}",
                  f"-out={plan_file}", log="plan.log")
        if plan.returncode != 0:
            raise Recovery("terraform plan failed")
        ctx.record.setdefault("timings", {})["plan_seconds"] = round(ctx.monotonic() - t_plan, 3)
        ctx.record["phase"] = "plan-checks"
        shown = tf(ctx, "show", "-json", str(plan_file), log="plan-show.log")
        problems = check_plan(json.loads(shown.stdout), dep, prefix) if shown.returncode == 0 else ["show failed"]
        if shown.returncode == 0:
            evidence_write(ctx, "infrastructure-planned.json", lambda: collector.planned_infrastructure(json.loads(shown.stdout)))
        ctx.record["plan_problems"] = problems
        if problems:
            raise Recovery("the plan failed its checks; nothing was applied")
        ctx.check_cancel("terraform apply")
        lease.intent("terraform apply", MIN_VALIDITY_S)
        # D5: recorded before the call; from here on the deployment may hold resources
        ctx.record.update(phase="apply", apply_started=True)
        ctx.job_output({"deployment_id": dep, "apply_started": True})
        t_apply = ctx.monotonic()
        result = supervised(ctx, lease, ["apply", "-input=false", "-no-color", "-lock-timeout=5m", str(plan_file)],
                            "apply.log")
        ctx.record["timings"]["apply_seconds"] = round(ctx.monotonic() - t_apply, 3)
    if result["interrupted"] or result["exit"] != 0:
        raise Recovery(f"terraform apply {'interrupted: ' + result['interrupted'] if result['interrupted'] else 'failed'}")
    # Before anything is processed: a database cdc-sync cannot use ends the campaign here (destroy follows).
    ctx.record["phase"] = "databases"
    ctx.record["databases"] = provisioned_databases(ctx.session.client("rds", region_name=REGION), prefix)
    problem = wal2json_problem(ctx.record["databases"]["legacy"]["engine_version"])
    if problem:
        raise Recovery(problem)
    # The inputs go to this deployment's own bucket, under the lease; the smoke job checks them there.
    ctx.record["phase"] = "inputs"
    shown = tf(ctx, "output", "-json", "bucket_names", log="bucket-names.log")
    names = json.loads(shown.stdout) if shown.returncode == 0 else {}
    if not str(names.get("input", "")).startswith(prefix + "-"):
        raise Recovery("no input bucket of this deployment in the Terraform outputs")
    lease.intent("upload the workload inputs", MIN_VALIDITY_S)
    try:
        ctx.record["inputs"] = campaign_inputs.upload(s3, names["input"], dep, inputs_dir, input_files, ctx.check_cancel)
    except (campaign_inputs.InputError, OSError) as exc:
        raise Recovery(f"workload inputs not uploaded: {exc}") from exc
    ctx.record["phase"] = "applied"
    handoff = lease_handoff(lease.renew())  # the TTL now covers the run jobs (A-77)
    ctx.record["lease_handoff"] = handoff
    ctx.job_output({"deployment_id": dep, "apply_started": True, "lease_valid_until": handoff["valid_until"]})
    return "success"


def deploy_state(records: Path, deployment_id: str) -> tuple[str, list[str]]:
    """ADR 0014 D5: what the deploy job's records (downloaded artifacts in `records`) prove about
    the deployment. "failed before apply" needs every piece of evidence to agree: the stage record
    and the job output both say apply never started, the last phase is a pre-apply one, the outcome
    is a recovery or refusal of that deployment, and there is no apply log. Anything missing,
    unreadable or contradictory is "unknown"; the cleanup then assumes resources may exist."""
    def load(rel):
        try:
            doc = json.loads((records / rel).read_text())
            return doc if isinstance(doc, dict) else None
        except (OSError, ValueError):
            return None
    rec, out = load("deploy/deploy.json"), load("deploy/deployment.json")
    if rec is None or out is None:
        return "unknown", ["the deploy job's records are missing or unreadable"]
    why = []
    if rec.get("stage") != "deploy" or rec.get("deployment_id") != deployment_id or out.get("deployment_id") != deployment_id:
        why.append("the deploy records are not this deployment's")
    if rec.get("outcome") == "success" and rec.get("phase") == "applied":
        return ("applied", []) if not why else ("unknown", why)
    started = (rec.get("apply_started"), out.get("apply_started"))
    if started == (False, False):
        if rec.get("phase") not in PRE_APPLY_PHASES:
            why.append(f"last phase {rec.get('phase')!r} is not a pre-apply phase")
        if rec.get("outcome") not in ("recovery", "refused"):
            why.append(f"deploy outcome {rec.get('outcome')!r}")
        if (records / "deploy/apply.log").exists():
            why.append("an apply log exists")
        return ("failed before apply", []) if not why else ("unknown", why)
    if True in started:
        if why or rec.get("phase") != "apply":
            return "unknown", why or [f"apply started but the last phase is {rec.get('phase')!r}"]
        if str(rec.get("reason", "")).startswith("terraform apply interrupted"):
            return "apply interrupted", []
        return "partial provisioning possible", [str(rec.get("reason") or "apply did not finish")]
    return "unknown", why or ["the records do not say whether apply started"]


def evidence_write(ctx: Context, rel: str, make) -> None:
    """Evidence Collector: write one evidence file into the stage's records. A collection failure is
    recorded and never changes the stage's outcome (the cleanup is never held back by evidence)."""
    try:
        doc = make()
        p = ctx.out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, indent=2, default=str) + "\n")
    except Exception as exc:  # noqa: BLE001  recorded; the gap shows in the evidence completeness
        ctx.record.setdefault("evidence_errors", []).append(f"{rel}: {error_code(exc) or type(exc).__name__}")


def collect_execution(ctx: Context, sfn, name: str, arn: str, prefix: str, started_ms: int) -> None:
    """During the run, right after each execution: its history and its steps' final log lines."""
    evidence_write(ctx, f"orchestration/{name}.json",
                   lambda: collector.summarize_history(collector.fetch_history(sfn, arn), name))
    logs = ctx.session.client("logs", region_name=REGION)
    end_ms = int(ctx.clock().timestamp() * 1000) + 60_000
    evidence_write(ctx, f"steps/{name}.json",
                   lambda: collector.parse_step_lines(collector.fetch_step_lines(logs, prefix, started_ms, end_ms)))
    # apart from the steps' lines, which required indicators need: a refusal here costs only these (0.8-96)
    evidence_write(ctx, f"facts/{name}.json", lambda: collector.workload_facts.parse(collector.fetch_step_lines(
        logs, prefix, started_ms, end_ms, collector.workload_facts.FILTER)))
    # what the approved C1 baseline compares (tools/contract/compare_aws.py); the logs are deleted with the deployment (0.8-104)
    evidence_write(ctx, f"exact/{name}.json", lambda: collector.workload_record(collector.fetch_step_lines(
        logs, prefix, started_ms, end_ms, "")))


def lease_handoff(rec: dict) -> dict:
    """What the run jobs inherit (A-77): the lease is not handed to them (the run role cannot read or
    write leases, A-80 deferred); they get the end of the window in which no other holder can take
    it over, and check it before every mutating step. The lease itself stays with the campaign
    holder until destroy adopts it with the recorded owner ID and generation."""
    expires = dt.datetime.fromisoformat(rec["expires_at"])
    return {"generation": rec["generation"], "expires_at": iso(expires),
            "valid_until": iso(expires - dt.timedelta(seconds=LEASE_SAFETY_S))}


def check_handoff(ctx: Context, before: str) -> None:
    """A run job (smoke, export) may mutate only inside the campaign lease's window (A-77). Without
    the window, or past it, it refuses: the destroy job and the recovery path take over from there.
    Within the window no other holder can take the lease over: a takeover needs the expiry plus a
    proof that the campaign run has ended (its terminal state, or the registry expiry plus the margin)."""
    raw = ctx.args.lease_valid_until
    try:
        until = dt.datetime.fromisoformat(raw) if raw else None
    except ValueError:
        until = None
    ctx.guard("campaign lease window known", until is not None and until.tzinfo is not None,
              "--lease-valid-until is missing or invalid (the deploy job's output)")
    left = (until - ctx.clock()).total_seconds()
    ctx.record.setdefault("lease_window", []).append({"before": before, "seconds_left": int(left)})
    ctx.guard("inside the campaign lease window", left >= MIN_VALIDITY_S,
              f"{int(left)} s left before {before}; at least {MIN_VALIDITY_S} s are required")


def parse_run_limit(text: str | None) -> float | None:
    """The deploy's --run-limit-usd (a job output, so text): a finite amount of at least one planned
    execution, otherwise None (refused)."""
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if _usd(v) and v >= EXECUTION_USD_AT_3H else None


def registry_run_limit(doc: dict | None, dep: str) -> float | None:
    """The run budget the deploy recorded in this deployment's registry entry (0.8-86)."""
    found = [d for d in (doc or {}).get("deployments", []) if d.get("deployment_id") == dep]
    v = found[0].get("run_limit_usd") if len(found) == 1 else None
    return float(v) if _usd(v) and v > 0 else None


def check_registry_entry(ctx: Context, s3, bucket: str, dep: str) -> C.Entry:
    doc, _ = s3_json(s3, bucket, C.REGISTRY_KEY)
    ctx.guard("registry", doc is not None, "registry not found")
    try:
        entry = C.registry_entry(doc, dep)
    except C.Refused as exc:
        ctx.guard("registry entry", False, str(exc))
    ctx.guard("deployment active", entry.status == "active", f"status {entry.status}")
    ctx.guard("deployment not expired", ctx.clock() < entry.expires_at, "the registry expiry has passed")
    return entry


def campaign_bucket(ctx: Context, prefix: str, purpose: str) -> str:
    """The campaign's input or evidence bucket, found by the run role's tag query (tags of this
    deployment and `pdr:bucket`, as modules/s3 sets them); exactly one, under the prefix."""
    tagging = ctx.session.client("resourcegroupstaggingapi", region_name=REGION)
    filters = [{"Key": "pdr:deployment-id", "Values": [ctx.args.deployment_id]},
               {"Key": "pdr:project", "Values": [PROJECT]}, {"Key": "pdr:bucket", "Values": [purpose]}]
    arns = [m["ResourceARN"] for page in tagging.get_paginator("get_resources").paginate(
        ResourceTypeFilters=["s3"], TagFilters=filters) for m in page["ResourceTagMappingList"]]
    names = [a.rsplit(":", 1)[-1] for a in arns]
    ctx.guard(f"{purpose} bucket", len(names) == 1 and names[0].startswith(prefix + "-"),
              f"{len(names)} {purpose} bucket(s) found under the prefix")
    return names[0]


def stage_smoke(ctx: Context) -> str:
    """Run role: the deployment's state machines exist, then the campaign's workload runs and
    succeeds. A timeout stops the executions it started (their tasks follow)."""
    a = ctx.args
    spec = SPECS[a.campaign]
    ctx.identity()
    s3, sfn = ctx.session.client("s3"), ctx.session.client("stepfunctions", region_name=REGION)
    ctx.guard("state bucket named", a.state_bucket.startswith(C.STATE_BUCKET_PREFIX),
              "--state-bucket is required (the run role cannot list buckets)")
    entry = check_registry_entry(ctx, s3, a.state_bucket, a.deployment_id)
    costs = campaign_costs(a.campaign)
    limit = registry_run_limit(s3_json(s3, a.state_bucket, C.REGISTRY_KEY)[0], a.deployment_id)
    ctx.guard("run budget recorded", limit is not None, "the registry entry has no run_limit_usd (0.8-86)")
    machines = {m["name"]: m["stateMachineArn"] for page in sfn.get_paginator("list_state_machines").paginate()
                for m in page["stateMachines"] if m["name"].startswith(entry.name_prefix + "-")}
    # 0.8-24: without its inputs, as locked, the workload is not started (no task, no useless retry)
    try:
        ctx.record["inputs"] = campaign_inputs.verify(s3, campaign_bucket(ctx, entry.name_prefix, "input"),
                                                      a.deployment_id, campaign_inputs.lock())
    except campaign_inputs.InputError as exc:
        ctx.guard("workload inputs on S3", False, str(exc))
    started: list[str] = []
    try:
        for name, payload in spec.workload:
            arn = machines.get(f"{entry.name_prefix}-{name}")
            ctx.guard(f"state machine {name}", arn is not None, "not deployed")
            ctx.check_cancel(f"starting {name}")
            check_handoff(ctx, f"starting {name}")
            guard = cost_guard(costs, entry.expires_at - dt.timedelta(hours=costs["window_hours"]), ctx.clock(), limit)
            ctx.record.setdefault("cost", []).append(guard)
            ctx.guard("projected spend under 90 % of the run budget", guard["state"] == "ok",
                      f"USD {guard['projected_usd']:.2f} of USD {guard['limit_usd']:.2f}")
            started_ms = int(ctx.clock().timestamp() * 1000)
            ex = sfn.start_execution(stateMachineArn=arn, name=f"{a.stage}-{name}-{run_id()}"[:80],
                                     input=json.dumps(payload))["executionArn"]
            started.append(ex)
            status = wait_execution(ctx, sfn, ex)
            ctx.record["actions"].append({"action": "StartExecution", "state_machine": name, "status": status})
            collect_execution(ctx, sfn, name, ex, entry.name_prefix, started_ms)
            if status != "SUCCEEDED":
                return "failure"
        return "success"
    except (Recovery, Refused):
        stop_executions(ctx, sfn, started)
        raise


def wait_execution(ctx: Context, sfn, arn: str, poll_s: float = 15) -> str:
    while True:
        status = sfn.describe_execution(executionArn=arn)["status"]
        if status != "RUNNING":
            return status
        ctx.check_cancel("the execution finished")
        ctx.sleep(poll_s)


def stop_executions(ctx: Context, sfn, arns: list[str]) -> None:
    for arn in arns:
        try:
            if sfn.describe_execution(executionArn=arn)["status"] == "RUNNING":
                sfn.stop_execution(executionArn=arn, cause="pdr campaign stopped")
                ctx.record["actions"].append({"action": "StopExecution", "execution": arn.rsplit(":", 1)[-1]})
        except Exception as exc:  # noqa: BLE001  (recorded; destroy stops whatever is left)
            ctx.record.setdefault("stop_errors", []).append(error_code(exc) or type(exc).__name__)


def stage_benchmark(ctx: Context) -> str:
    spec = SPECS[ctx.args.campaign]
    if not spec.benchmark:
        ctx.record["note"] = f"{spec.campaign} has no benchmark work"
        return "success"
    raise Refused("benchmark campaigns need A-80 (run-role lease renewal) and R4 (credentials)")


def stage_export(ctx: Context) -> str:
    """Run role: package the earlier stage records (downloaded job artifacts in --dir), sanitize,
    upload to the evidence bucket, download again and verify outside AWS (A-67). The SHA256SUMS
    file it leaves is what the destroy job checks before it may delete the evidence bucket."""
    a = ctx.args
    ctx.identity()
    if not a.lease_valid_until:
        # ADR 0014 D5: no lease window handed off. Only a verified pre-apply failure lets the export
        # end without error, and then nothing is uploaded (no evidence bucket was ever created);
        # every other case refuses below, as before, and the destroy and audit take over.
        state, why = deploy_state(Path(a.dir), a.deployment_id)
        ctx.record["deploy_state"] = {"state": state, "reasons": why}
        if state == "failed before apply":
            _, comp, problems = collector.build(Path(a.dir), ctx.out, "pre-cleanup", pkg_dir=ctx.out / "evidence")
            ctx.record["evidence"] = {k: comp[k] for k in ("phase", "required", "satisfied", "gaps")}
            ctx.record["evidence_problems"] = problems
            ctx.record["result"] = "skipped: nothing deployed (the deploy failed before terraform apply; " \
                                   "the stage records are packaged locally, not uploaded)"
            return "skipped"
    check_handoff(ctx, "the export")  # A-77: before anything, and again before every upload
    s3 = ctx.session.client("s3")
    ctx.guard("state bucket named", a.state_bucket.startswith(C.STATE_BUCKET_PREFIX),
              "--state-bucket is required (the run role cannot list buckets)")
    doc, _ = s3_json(s3, a.state_bucket, C.REGISTRY_KEY)
    entry = C.registry_entry(doc or {}, a.deployment_id)
    ev = campaign_bucket(ctx, entry.name_prefix, "evidence")
    pkg = ctx.out / "evidence"
    # Evidence Collector, pre-cleanup phase: every record so far, indicators against the contract
    # (cleanup and audit indicators follow in the report's final package)
    _, comp, problems = collector.build(Path(a.dir), ctx.out, "pre-cleanup", pkg_dir=pkg)
    ctx.record["evidence"] = {k: comp[k] for k in ("phase", "required", "satisfied", "gaps")}
    ctx.guard("package", not problems, "; ".join(problems))
    for p in sorted(pkg.rglob("*")):
        if p.is_file():
            ctx.check_cancel("uploading evidence")
            check_handoff(ctx, f"uploading {p.name}")
            s3.upload_file(str(p), ev, f"evidence/{p.relative_to(pkg)}")
    copy = ctx.out / "evidence-downloaded"
    for o in s3.list_objects_v2(Bucket=ev, Prefix="evidence/").get("Contents", []):
        dest = copy / o["Key"].removeprefix("evidence/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        s3.download_file(ev, o["Key"], str(dest))
    problems = evidence.verify(copy)
    ctx.record["verification"] = problems or "verified"
    return "success" if not problems else "failure"


def stage_destroy(ctx: Context) -> str:
    """Cleanup role: adopt the campaign lease, stop work, terraform destroy, the tag-scoped sweep
    (the emergency cleanup's executor, with its protections), the residual check, the registry
    status, then the logical release of the lease. The evidence bucket is kept unless the export
    succeeded and every object matches the exported sums (A-67)."""
    a = ctx.args
    from tools.lifecycle import cleanup as cli
    account = ctx.identity()
    s3 = ctx.session.client("s3")
    bucket = C.find_state_bucket(s3)
    record, _ = s3_json(s3, bucket, f"campaigns/{a.deployment_id}.campaign.json")
    doc, _ = s3_json(s3, bucket, C.REGISTRY_KEY)
    listed = [d for d in (doc or {}).get("deployments", []) if d.get("deployment_id") == a.deployment_id]
    if record is None and not listed:
        ctx.record["note"] = "nothing was registered under this ID: the deploy stopped before its registry entry"
        return "success"
    ctx.guard("campaign record", record is not None and record.get("deployment_id") == a.deployment_id,
              "the registry lists the deployment but its campaign record is missing")
    entry = C.registry_entry(doc or {}, a.deployment_id)
    expires = entry.expires_at
    own = record["lease"]
    holder = holder_for(run_id(), expires, ctx.clock(), owner_id=own["owner_id"])
    try:
        lease = L.Lease.adopt(L.S3Store(s3, bucket), own, holder, LEASE_TTL_S, LEASE_SAFETY_S,
                              monotonic=ctx.monotonic)
        lease.renew()
    except L.LeaseError as exc:
        # someone else holds it (the emergency cleanup or the watchdog), or S3 is unreachable
        raise Recovery(f"the campaign lease is not this campaign's any more: {exc}") from exc
    ctx.record["lease"] = {"adopted": True, "generation": lease.generation}
    state_text = cli.read_text(s3, bucket, f"campaigns/{a.deployment_id}.tfstate")
    state = C.parse_state(state_text) if state_text else None
    inv = inventory.collect(ctx.session, REGION, entry.deployment_id, entry.name_prefix)
    asm = C.assess(entry, inv, state, account, cli.default_vpcs(ctx.session), bucket, cli.probe_factory(ctx.session),
                   cli.task_definition_describer(ctx.session))
    evidence_write(ctx, "infrastructure-observed.json", lambda: collector.observed_infrastructure(inv.resources))
    if asm.inconsistencies:
        ctx.record["inconsistencies"] = asm.inconsistencies
        raise Recovery("the deployment is not in a consistent state; nothing was removed")
    evid = [r for r in asm.eligible if C.is_evidence_bucket(r, entry.name_prefix)]
    keep = True
    if a.export_result == "success" and evid and a.evidence_sums and Path(a.evidence_sums).exists():
        problems = [p for r in evid for p in C.verify_evidence(s3, r.id, Path(a.evidence_sums).read_text())]
        keep = bool(problems)
        ctx.record["evidence_verification"] = problems or "verified"
    # ADR 0015 S-1: an empty evidence bucket holds nothing to keep; a non-empty one is kept for real.
    if keep and evid and all(C.bucket_is_empty(s3, r.id) for r in evid):
        keep = False
        ctx.record["evidence_retention"] = {"decision": "not retained", "reason": "the evidence bucket is empty"}
    elif keep and evid:
        ctx.record["evidence_retention"] = {"decision": "retained", "buckets": sorted(r.id for r in evid),
                                            "reason": f"export {a.export_result or 'not run'}; not verified against the exported sums"}
    targets = [r for r in asm.eligible if not (keep and C.is_evidence_bucket(r, entry.name_prefix))]
    ex = C.Executor(ctx.session, lease, ctx.deadline, MIN_VALIDITY_S, monotonic=ctx.monotonic)
    stopped = None
    try:
        lock = C.read_lock(s3, bucket, a.deployment_id)
        if lock is not None:  # never force-unlock here: the emergency cleanup decides (5.5)
            raise Recovery("a Terraform lock is present on the campaign state")
        ex.stop_work(targets)
        tfvars = cli.read_text(s3, bucket, f"campaigns/{a.deployment_id}.tfvars.json")
        if state is not None and tfvars is not None:
            init = tf(ctx, "init", "-input=false", "-no-color", "-reconfigure",
                      *C.backend_args(bucket, a.deployment_id), log="init.log")
            retained_ok = True
            if init.returncode == 0 and keep and evid:
                # ADR 0015 S-1: force_destroy would delete a kept bucket with the rest. It leaves the
                # state first, so terraform destroy leaves it in place; the sweep skips it as before.
                retained_ok = retain_in_state(ctx)
            if init.returncode == 0 and not retained_ok:
                ctx.record["destroy"] = "skipped: the kept evidence bucket could not leave the state; the sweep keeps it"
            elif init.returncode == 0:
                with tempfile.TemporaryDirectory() as tmp:
                    vf = Path(tmp) / "campaign.tfvars.json"
                    vf.write_text(tfvars)
                    ctx.check_cancel("terraform destroy")
                    lease.intent("terraform destroy", MIN_VALIDITY_S)
                    result = supervised(ctx, lease, ["destroy", "-auto-approve", "-input=false", "-no-color",
                                                     "-lock-timeout=5m", f"-var-file={vf}"], "destroy.log")
                if result["interrupted"]:
                    raise Recovery(f"terraform destroy interrupted: {result['interrupted']}")
            else:
                ctx.record["destroy"] = "skipped: terraform init failed; the sweep continues"
        allowed = set(asm.keys())

        def refresh():
            return [r for r in inventory.collect(ctx.session, REGION, entry.deployment_id, entry.name_prefix).resources
                    if not (keep and C.is_evidence_bucket(r, entry.name_prefix))]
        ex.sweep(targets, allowed, refresh)
        for arn in asm.task_definitions:
            if cli.task_definition_describer(ctx.session)(arn):
                ex.delete_task_definition(arn)
    except (L.LeaseLost, L.LeaseUnavailable) as exc:
        stopped = f"lease: {exc}"
    except C.DeadlineReached as exc:
        stopped = str(exc)
    ctx.record.update(journal=ex.journal.as_dict(), stopped=stopped)
    if stopped:
        raise Recovery(stopped)
    audit = wait_gone(ctx, entry, bucket, keep)
    # 0.8-70: the campaign roles leave with terraform destroy only, and the inventory lists no IAM.
    after = cli.read_text(s3, bucket, f"campaigns/{a.deployment_id}.tfstate")
    roles = C.roles_left(C.parse_state(after) if after else None)
    audit = {**audit, "residual": audit["residual"] + roles, "roles_left": roles}
    ctx.record["audit"] = audit
    result, status = destroy_result(audit, ex.journal.failures, keep, evid, s3)
    ctx.record["result"] = result
    ctx.record["registry"] = {"status": status, "result": C.update_registry(s3, bucket, a.deployment_id, status)}
    lease.release({"destroyed completely": "clean", "evidence retained": "retained"}.get(result, "residual"))
    ctx.record["lease"]["released"] = True
    return "success" if status == "audited-clean" else "failure"


def retain_in_state(ctx: Context) -> bool:
    """Remove the evidence bucket and its configuration from the campaign state, so that terraform
    destroy keeps the bucket. False when that fails: the caller then skips terraform destroy, and the
    tag-scoped sweep removes the rest and keeps the bucket (the same rule as cleanup.yml)."""
    listed = tf(ctx, "state", "list", "-no-color", log="state-list.log")
    addresses = C.evidence_addresses(listed.stdout) if listed.returncode == 0 else []
    removed = tf(ctx, "state", "rm", "-no-color", "-lock-timeout=5m", *addresses, log="state-rm.log") if addresses else None
    ok = removed is not None and removed.returncode == 0
    ctx.record["evidence_retention"] = {**ctx.record.get("evidence_retention", {}), "state_removed": addresses if ok else []}
    return ok


def destroy_result(audit: dict, failures, keep: bool, evid: list, s3) -> tuple[str, str]:
    """ADR 0015 S-1: the outcome follows what the audit observed, not what was intended.

    - destroyed completely: no residual, no error, no kept bucket -> audited-clean;
    - evidence retained: only a kept evidence bucket remains, and it exists -> destroyed (never
      audited-clean while it exists; cleanup.yml closes it, A-67);
    - cleanup incomplete: anything else -> destroyed, the recovery path applies.
    """
    clean = not audit["residual"] and not audit.get("listing_errors") and not failures
    kept = [r.id for r in evid if keep and C.bucket_exists(s3, r.id)]
    if clean and not kept:
        return "destroyed completely", "audited-clean"
    if clean:
        return "evidence retained", "destroyed"
    return "cleanup incomplete", "destroyed"


def wait_gone(ctx: Context, entry: C.Entry, bucket: str, keep_evidence: bool, budget_s: int = 900) -> dict:
    """Asynchronous deletions (RDS, NAT, endpoints, clusters) must be gone, not just deleting."""
    from tools.lifecycle import cleanup as cli
    waited = 0
    while True:
        audit = teardown.audit(ctx.session, REGION, entry.deployment_id, entry.name_prefix)
        inv = inventory.collect(ctx.session, REGION, entry.deployment_id, entry.name_prefix)
        kept = {r.id for r in inv.resources if C.protected_reason(r, bucket, cli.default_vpcs(ctx.session)) or
                (keep_evidence and C.is_evidence_bucket(r, entry.name_prefix))}
        pending = sorted(r.key() for r in inv.resources if r.state in teardown.GONE and r.state not in cli.FINAL)
        if not pending or waited >= budget_s or ctx.monotonic() >= ctx.deadline:
            break
        ctx.sleep(30)
        waited += 30
    residual = [r for r in audit["residual"] if r["id"] not in kept]
    residual += [{"id": k, "state": "deletion still in progress"} for k in pending]
    return {**audit, "residual": residual, "retained": sorted(kept), "waited_s": waited}


CAMPAIGN_ROLE_PATH = "/pdr/"  # modules/iam-campaign: local.role_path


def campaign_roles(session, name_prefix: str) -> tuple[list[dict], dict[str, str]]:
    """The deployment's IAM roles still present in AWS, read from IAM itself (0.8-73).

    The inventory lists no IAM, and 0.8-70 reads the roles left from the Terraform state, so a
    missing, stale or inconsistent state (an interrupted apply) would hide them. The independent
    audit lists them instead: the campaign path and the deployment's name prefix (the permanent
    roles, pdr-github-* and pdr-watchdog*, never match it). Read only. A failed listing is a listing
    error, so the audit is never clean without having read IAM (fail-closed)."""
    found: list[dict] = []
    try:
        for page in session.client("iam").get_paginator("list_roles").paginate(PathPrefix=CAMPAIGN_ROLE_PATH):
            found += [{"service": "iam", "kind": "role", "id": r["RoleName"], "state": "present in IAM"}
                      for r in page.get("Roles", []) if r["RoleName"].startswith(name_prefix + "-")]
    except Exception as exc:  # noqa: BLE001 - any failure leaves the audit unclean
        return [], {"iam": f"{type(exc).__name__}: {error_code(exc) or exc}"[:500]}
    return found, {}


def stage_audit(ctx: Context) -> str:
    """Audit role (read only): an independent residual check by tag, the registry status and the
    lease released. It writes nothing in AWS; it never makes a deployment clean by itself."""
    a = ctx.args
    ctx.identity()
    s3 = ctx.session.client("s3")
    bucket = C.find_state_bucket(s3)
    doc, _ = s3_json(s3, bucket, C.REGISTRY_KEY)
    entry = C.registry_entry(doc or {}, a.deployment_id)
    audit = teardown.audit(ctx.session, REGION, entry.deployment_id, entry.name_prefix)
    roles, role_errors = campaign_roles(ctx.session, entry.name_prefix)  # 0.8-73: from IAM, not the state
    audit = {**audit, "residual": audit["residual"] + roles, "roles_present": roles,
             "listing_errors": {**(audit.get("listing_errors") or {}), **role_errors}}
    rec = L.read(L.S3Store(s3, bucket), a.deployment_id)
    ctx.record.update(audit=audit, registry_status=entry.status,
                      lease={k: (rec or {}).get(k) for k in ("status", "generation")})
    consistent = entry.status == "audited-clean" and (rec or {}).get("status") == "released"
    clean = not audit["residual"] and not audit.get("listing_errors")
    ctx.record["agreement"] = "consistent" if clean == consistent else "disagrees with the destroy job"
    return "success" if clean and consistent else "failure"


def stage_reconcile(ctx: Context) -> str:
    """Cleanup role (A-78), after the independent audit: if the audit did not succeed (a residual,
    a disagreement, an error, or no audit at all) and the registry still says audited-clean, the
    entry is demoted to audit-failed, with the transition appended to its history. Then the
    watchdog watches it again and cleanup.yml may act on it. Writes nothing else; removes nothing."""
    a = ctx.args
    ctx.identity()
    s3 = ctx.session.client("s3")
    bucket = C.find_state_bucket(s3)
    doc, _ = s3_json(s3, bucket, C.REGISTRY_KEY)
    listed = [d for d in (doc or {}).get("deployments", []) if d.get("deployment_id") == a.deployment_id]
    ctx.record.update(audit_result=a.audit_result or "unknown")
    if not listed:
        ctx.record["note"] = "nothing was registered under this ID"
        return "success"
    entry = C.registry_entry(doc, a.deployment_id)
    ctx.record["registry_status"] = entry.status
    if a.audit_result == "success":
        ctx.record["note"] = "the independent audit confirmed the destroy job's result; nothing to reconcile"
        return "success"
    if entry.status != "audited-clean":
        ctx.record["note"] = f"the registry does not claim audited-clean ({entry.status}); the recovery path applies as it is"
        return "failure"
    result = C.update_registry(s3, bucket, a.deployment_id, C.AUDIT_FAILED, by=f"campaign reconcile, run {run_id()}",
                               reason=f"independent audit result: {a.audit_result or 'unknown'}", at=ctx.clock())
    ctx.record["registry"] = {"status": C.AUDIT_FAILED, "result": result}
    ctx.record["next"] = "cleanup.yml for this deployment: the registry no longer says audited-clean"
    return "failure"


def stage_report(ctx: Context) -> str:
    """No AWS call: the final record from the stage records in DIR. Clean only when destroy and
    audit both say so; any recovery or lease loss keeps it unclean."""
    d = Path(ctx.args.dir)
    stages = {}
    for name in ("preflight", "deploy", "smoke", "benchmark", "export", "destroy", "audit", "reconcile"):
        p = d / name / f"{name}.json"
        stages[name] = json.loads(p.read_text()) if p.exists() else {"outcome": "not run"}
    # A-78: clean only when the destroy job's check and the independent audit agree, and nothing
    # demoted the registry entry afterwards
    clean = stages["destroy"].get("outcome") == "success" and stages["audit"].get("outcome") == "success" \
        and stages["audit"].get("agreement") == "consistent" and not stages["reconcile"].get("registry")
    hours = infrastructure_hours(stages)
    ctx.record["execution_cost"] = {
        "infrastructure_hours": None if hours is None else round(hours, 3),
        "estimate_usd": None if hours is None else execution_cost_estimate(hours),
        "basis": "estimate at list prices from the measured hours; the billed amount comes later (0.8-05)"}
    recovery = [n for n, s in stages.items() if s.get("outcome") in ("recovery", "cancelled")]
    ctx.record.update(stages={n: s.get("outcome") for n, s in stages.items()}, clean=clean,
                      recovery_needed=bool(recovery) and not clean, recovery_stages=recovery,
                      cost="reconciliation pending: billed cost from Cost Explorer (0.8-05) after the campaign")
    # Evidence Collector, final phase: cleanup and audit included; never a full success without
    # every required C1 indicator (the cleanup already ran; this never holds it back)
    ctx.write("report.json", {**ctx.record, "outcome": "success" if clean else "failure"})
    ctx.publish()  # the package below reads it with the other stage records; the last publication decides
    try:
        _, comp, problems = collector.build(d, ctx.out, "final", pkg_dir=ctx.out / "evidence")
        ctx.record["evidence"] = {k: comp[k] for k in ("phase", "required", "satisfied", "gaps", "complete")}
        ctx.record["evidence"]["problems"] = problems
    except Exception as exc:  # noqa: BLE001  recorded: the evidence is then incomplete
        ctx.record["evidence"] = {"complete": False, "error": error_code(exc) or type(exc).__name__}
    complete = ctx.record["evidence"].get("complete") is True and not ctx.record["evidence"].get("problems")
    if clean and not complete:
        ctx.record["reason"] = "clean, but the required C1 evidence is incomplete: not a full success"
    return "success" if clean and complete else "failure"


STAGES = {"preflight": stage_preflight, "deploy": stage_deploy, "smoke": stage_smoke, "benchmark": stage_benchmark,
          "reconcile": stage_reconcile,
          "export": stage_export, "destroy": stage_destroy, "audit": stage_audit, "report": stage_report}


def run_stage(ctx: Context) -> int:
    stage = ctx.args.stage
    try:
        outcome = STAGES[stage](ctx)
    except (Refused, C.Refused) as exc:
        outcome, ctx.record["reason"] = "refused", str(exc)
    except (Recovery, L.LeaseError) as exc:
        outcome = "cancelled" if ctx.cancel.is_set() else "recovery"
        ctx.record["reason"] = (f"lease: {exc}" if isinstance(exc, L.LeaseError) else str(exc))
        ctx.record["next"] = "controlled recovery: cleanup.yml for this deployment (document 19); the state, " \
                             "the lease history and the evidence are kept"
    except Exception as exc:  # noqa: BLE001
        outcome = "recovery"
        ctx.record["reason"] = ("authentication lost: " if is_auth_error(exc) else "unexpected error: ") + \
            (error_code(exc) or type(exc).__name__)
        ctx.record["next"] = "controlled recovery: cleanup.yml for this deployment (document 19)"
    ctx.record.update(outcome=outcome, finished_at=iso(ctx.clock()))
    ctx.write(f"{stage}.json", ctx.record)
    print(Sanitizer(publication.live_values()).text(
        f"{stage}: {outcome}" + (f" ({ctx.record['reason']})" if ctx.record.get("reason") else "")))
    if withheld := ctx.publish():
        print(f"{stage}: the records are withheld, nothing of them is published: {withheld}")
        # a removal or an audit that worked stays so (the report still ends unclean without its record);
        # any other stage stops the campaign, and the destroy and audit jobs run
        if stage not in CLEANUP_STAGES and EXIT[outcome] == 0:
            return EXIT["failure"]
    return EXIT[outcome]


def main(argv=None, session=None, clock=now, monotonic=time.monotonic, terraform="terraform", sleep=time.sleep) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("stage", choices=tuple(STAGES))
    ap.add_argument("--campaign", required=True)
    ap.add_argument("--release", default="")
    ap.add_argument("--account", default="")
    ap.add_argument("--deployment-id", default="")
    ap.add_argument("--lease-valid-until", default="", help="the deploy job's output (A-77): end of the lease window")
    ap.add_argument("--execution", type=int, default=1, help="planned execution of the campaign: 1 or 2")
    ap.add_argument("--previous-dir", default="", help="execution 2: the first execution's stage records")
    ap.add_argument("--previous-billed-usd", type=float, default=None,
                    help="execution 2: the first execution's billed amount, when known (never lowers E1)")
    ap.add_argument("--run-limit-usd", default="",
                    help="deploy: the preflight's run budget (0.8-86), recorded in the registry entry")
    ap.add_argument("--audit-result", default="", help="reconcile: the audit job's result")
    ap.add_argument("--images", default="", help="deploy: JSON of digest-pinned images by family")
    ap.add_argument("--export-result", default="", help="destroy: the export job's result")
    ap.add_argument("--evidence-sums", default="", help="destroy: SHA256SUMS of the verified export")
    ap.add_argument("--state-bucket", default="", help="run jobs: the state bucket (they cannot list buckets)")
    ap.add_argument("--token", default=None, help=argparse.SUPPRESS)  # tests: a fixed deployment ID suffix
    ap.add_argument("--out", default="campaign-out")
    ap.add_argument("--dir", default="campaign-out")
    args = ap.parse_args(argv)
    args.out = str(Path(args.out) / args.stage) if args.stage != "report" else str(Path(args.dir) / "report")
    if args.stage not in ("preflight", "deploy", "report") and not C.DEPLOYMENT_ID.match(args.deployment_id):
        print(f"{args.stage}: refused (--deployment-id is required and must be valid)")
        return EXIT["refused"]
    if session is None and args.stage not in ("preflight", "report"):
        from tools.lifecycle import endpoints
        why = endpoints.refusal()
        if why:
            print(f"{args.stage}: refused ({why})")
            return EXIT["refused"]
        import boto3
        session = boto3.Session(region_name=REGION)
    if args.stage in ("deploy", "destroy"):
        S.install_signal_handlers()
    ctx = Context(args, session, clock=clock, monotonic=monotonic, terraform=terraform, cancel=S.CANCEL, sleep=sleep)
    try:
        return run_stage(ctx)
    except KeyboardInterrupt:  # a cancelled stage without its own handler: what it recorded so far, checked
        ctx.publish()
        raise
    finally:
        if not ctx.withheld:  # what was withheld stays where it is, for whoever runs this outside a workflow
            shutil.rmtree(ctx.out, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
