"""The campaign controller (tools/lifecycle/campaign.py, D-80, document 22) offline.

Pure functions and the Terraform supervisor run with the standard library. The stages run
against moto in process, with a fake `terraform` program, never against AWS: no test provisions
an AWS resource. Skipped without moto (the `adapters` CI job installs it).
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import lease as L

from tools.lifecycle import campaign as K
from tools.lifecycle import evidence
from tools.lifecycle import supervise as S

try:
    import boto3
    from moto import mock_aws
except ImportError:  # pragma: no cover
    mock_aws = None

REGION = "us-east-1"
ACCOUNT = "1" * 12  # moto account (MOTO_ACCOUNT_ID): the documented placeholder
STATE_BUCKET = "pdr-tfstate-sim"
DIGEST = "registry.example/pdr-pipeline@sha256:" + "a" * 64
AT = dt.datetime(2026, 12, 11, 15, 40, tzinfo=dt.UTC)

# The workload's external inputs (0.8-24), small and local: no test downloads the real ones.
INPUT_DATA = {"https://inputs.example/jar": b"synthea", "https://inputs.example/ndc": b"ndc"}
INPUTS = {key: {"kind": kind, "url": url, "target": f"tools/{kind}", "bytes": len(INPUT_DATA[url]),
                "sha256": hashlib.sha256(INPUT_DATA[url]).hexdigest()}
          for key, kind, url in (("synthea/s.jar", "synthea", "https://inputs.example/jar"),
                                 ("terminology/n.zip", "ndc", "https://inputs.example/ndc"))}

# A fake terraform: init and show succeed; plan writes the plan given in FAKE_PLAN; apply and
# destroy follow FAKE_APPLY / FAKE_DESTROY (ok, fail, hang, hang-ignore-int). Every call is logged.
FAKE_TF = r'''#!/usr/bin/env python3
import json, os, signal, sys, time
args = [a for a in sys.argv[1:] if not a.startswith("-chdir=")]
with open(os.environ["FAKE_TF_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")
cmd = args[0]
if cmd == "plan" and os.environ.get("FAKE_PLAN_FAIL"):
    sys.exit(1)
if cmd == "plan":
    out = next(a.split("=", 1)[1] for a in args if a.startswith("-out="))
    open(out, "w").write(open(os.environ["FAKE_PLAN"]).read())
elif cmd == "show":
    print(open(args[-1]).read())
elif cmd == "state" and args[1] == "list":  # ADR 0015 S-1: the addresses retain_in_state filters
    print("\n".join(["module.network.aws_vpc.this", 'module.s3.aws_s3_bucket.this["evidence"]',
                     'module.s3.aws_s3_bucket_versioning.this["evidence"]', 'module.s3.aws_s3_bucket.this["lakehouse"]']))
elif cmd == "state" and args[1] == "rm" and os.environ.get("FAKE_STATE_RM") == "fail":
    sys.exit(1)
elif cmd == "output":
    print(json.dumps({"input": os.environ["FAKE_INPUT_BUCKET"]}))
elif cmd in ("apply", "destroy"):
    print(os.environ.get("FAKE_PRINT", ""), flush=True)
    mode = os.environ.get("FAKE_APPLY" if cmd == "apply" else "FAKE_DESTROY", "ok")
    verb = ("Creating", "Creation") if cmd == "apply" else ("Destroying", "Destruction")
    print(f"module.network.aws_vpc.this: {verb[0]}...", flush=True)
    if mode == "fail":
        sys.exit(1)
    if mode.startswith("hang"):
        if mode == "hang-ignore-int":
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        else:
            signal.signal(signal.SIGINT, lambda *a: (print("Interrupt received", flush=True), sys.exit(1)))
        time.sleep(60)
        sys.exit(1)
    print(f"module.network.aws_vpc.this: {verb[1]} complete after 1s", flush=True)
sys.exit(0)
'''


def anchored_clock() -> tuple[dt.datetime, object]:
    """A controller clock that starts at the beginning of the current UTC minute and then advances in
    real time. The deployment ID carries the UTC minute (new_deployment_id), and a test that read the
    real clock before the controller once crossed a minute boundary in CI: the plan's tags named the
    previous minute and the controller refused it, correctly. Anchoring removes the race."""
    start = dt.datetime.now(dt.UTC).replace(second=0, microsecond=0)
    t0 = time.monotonic()
    return start, lambda: start + dt.timedelta(seconds=time.monotonic() - t0)


def plan_doc(dep: str, prefix: str, actions=("create",), rtype="aws_vpc", tags=None, name=None) -> dict:
    after = {"tags_all": tags if tags is not None else {"pdr:project": "payer-data-readiness", "pdr:deployment-id": dep}}
    if name:
        after["name"] = name
    return {"resource_changes": [{"address": f"module.network.{rtype}.this", "type": rtype, "mode": "managed",
                                  "change": {"actions": list(actions), "after": after}}]}


# --- pure functions -----------------------------------------------------------------------------


def finance_fixture(cap=3.0, alloc=3.0, earlier=(), billed=(), ledger_basis="gross", operations=(), other_campaigns=(),
                    allocations=None, version="v0.8.0-rc.9", status="authorized"):
    """Financial evidence for the cumulative control (0.8-74): earlier C1 candidates as
    (version, status, recorded), billed groups as (gross, covers), other campaigns' candidates as recorded."""
    cands = [{"version": v, "campaigns": ["C1-smoke"], "status": s, "recorded_aws_spend_usd": r} for v, s, r in earlier]
    cands += [{"version": f"v0.9.0-rc.{i}", "campaigns": ["C2-benchmark"], "status": "retired", "recorded_aws_spend_usd": r}
              for i, r in enumerate(other_campaigns, 1)]
    cands.append({"version": version, "campaigns": ["C1-smoke"], "status": status, "max_authorized_aws_spend_usd": cap,
                  "recorded_aws_spend_usd": 0})
    alloc_all = allocations or {"smoke_test": alloc, "main_benchmark": 15.0 - alloc, "optimization": 10,
                                "reliability_load": 10, "contingency": 15, "total": 50}
    model = {"budget": {"allocations_usd": alloc_all},
             "campaigns": [{"id": "C1-smoke", "allocation": "smoke_test"}, {"id": "C2-benchmark", "allocation": "main_benchmark"}]}
    ledger = {"basis": ledger_basis, "billed": [{"id": f"b{i}", "campaign": "C1-smoke", "billed_gross_usd": b, "covers": list(c)}
                                                for i, (b, c) in enumerate(billed)],
              "outside_campaigns": [{"item": f"o{i}", "gross_usd": x} for i, x in enumerate(operations)]}
    return {"version": version, "campaign": "C1-smoke", "gates": {"candidates": cands}, "model": model, "ledger": ledger}


C1_SO_FAR = (("v0.8.0-rc.1", "retired", 0.01), ("v0.8.0-rc.2", "retired", 0.01), ("v0.8.0-rc.3", "retired", 0.25),
             ("v0.8.0-rc.4", "retired", 0.25))

class PureTest(unittest.TestCase):
    def test_deployment_id_fits_every_constraint(self):
        dep, exp = K.new_deployment_id("smoke", AT, "ab12")
        self.assertEqual((dep, exp), ("smoke-12111540-ab12", "12111540-ab12"))
        self.assertTrue(K.EXPERIMENT_ID.match(exp) and K.CONTEXT_DEPLOYMENT_ID.match(dep))
        self.assertLessEqual(len(K.name_prefix("smoke", exp) + "-ev-"), 37)  # bucket_prefix limit
        ids = {K.new_deployment_id("smoke", AT)[0] for _ in range(50)}
        self.assertGreater(len(ids), 40)  # random suffix

    def test_campaign_roles_fail_closed_when_iam_cannot_be_read(self):
        # 0.8-73: a failed IAM listing is a listing error, so the independent audit is never clean
        class Denied:
            def client(self, _service):
                return self

            def get_paginator(self, _op):
                return self

            def paginate(self, **_kw):
                raise RuntimeError("AccessDenied")

        roles, errors = K.campaign_roles(Denied(), "pdr-smoke-12111540-ab12")
        self.assertEqual(roles, [])
        self.assertIn("AccessDenied", errors.get("iam", ""))

    def test_deployment_id_refuses_an_invalid_profile(self):
        with self.assertRaises(K.Refused):
            K.new_deployment_id("Smoke_Profile", AT, "ab12")

    def test_plan_check_accepts_only_creations_of_this_deployment(self):
        dep, prefix = "smoke-12111540-ab12", "pdr-smoke-12111540-ab12"
        self.assertEqual(K.check_plan(plan_doc(dep, prefix), dep, prefix), [])
        for bad, expect in ((plan_doc(dep, prefix, ("delete",)), "delete"),
                            (plan_doc(dep, prefix, ("delete", "create")), "delete/create"),
                            (plan_doc(dep, prefix, ("update",)), "update"),
                            (plan_doc(dep, prefix, rtype="aws_iam_user"), "never created"),
                            (plan_doc(dep, prefix, tags={"pdr:project": "payer-data-readiness",
                                                         "pdr:deployment-id": "other"}), "tags"),
                            (plan_doc(dep, prefix, tags={}), "tags"),
                            (plan_doc(dep, prefix, name="pdr-smoke-other-x"), "outside the campaign prefix"),
                            ({"resource_changes": []}, "creates nothing")):
            problems = K.check_plan(bad, dep, prefix)
            self.assertTrue(any(expect in p for p in problems), (expect, problems))

    def test_images_must_be_pinned_by_digest(self):
        self.assertEqual(K.check_images({"pipeline": DIGEST}), [])
        self.assertTrue(K.check_images({"pipeline": "registry.example/pdr-pipeline:latest"}))
        self.assertTrue(K.check_images({}))

    def test_cost_guard_stops_before_the_allocation(self):
        costs = {"allocation_usd": 3.0, "hourly_usd": 0.36, "window_hours": 6, "estimate_usd": 2.16}
        self.assertEqual(K.cost_guard(costs, AT, AT + dt.timedelta(hours=6))["state"], "ok")  # 2.16
        self.assertEqual(K.cost_guard(costs, AT, AT + dt.timedelta(hours=8))["state"], "stop")  # 2.88
        self.assertEqual(K.cost_guard(costs, AT, AT + dt.timedelta(hours=7.5))["basis"], "estimate")

    def test_c1_costs_from_the_model(self):
        costs = K.campaign_costs("C1-smoke")
        self.assertEqual(costs["allocation_usd"], 4.0)  # D-102 (USD 3 under D-72)
        self.assertEqual(costs["window_hours"], 6.0)
        self.assertLessEqual(costs["estimate_usd"], 4.0)

    # The second planned execution (owner's financial controls, 2026-12-11)
    def first_execution(self, hours=3.0, outcome="success", clean=True, audit="success", agreement="consistent",
                        residual=(), reconcile=None, smoke="success", drop=(), evidence=True):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        end = AT + dt.timedelta(hours=hours)
        recs = {"deploy": {"outcome": "success", "started_at": K.iso(AT)},
                "smoke": {"outcome": smoke},
                "destroy": {"outcome": "success", "finished_at": K.iso(end)},
                "audit": {"outcome": audit, "agreement": agreement, "audit": {"residual": list(residual), "listing_errors": {}}},
                "report": {"outcome": outcome, "clean": clean, "evidence": {"complete": evidence, "gaps": [] if evidence
                                                                                             else ["steps.results"]}}}
        if reconcile:
            recs["reconcile"] = reconcile
        for name, rec in recs.items():
            if name in drop:
                continue
            (d / name).mkdir()
            (d / name / f"{name}.json").write_text(json.dumps(rec))
        return d

    def gate(self, d, billed=None, finance=None):
        g = K.second_execution_gate(d, 3.0, billed_usd=billed, finance=finance or finance_fixture())
        return g, [name for name, ok, _ in g["conditions"] if not ok]

    def test_second_execution_the_approved_examples(self):
        """docs/evidence/v0.8.0/c1-cost-reassessment.md, section 5.4."""
        for hours, billed, e1, projection, failed in (
                (3.0, None, 1.08, 2.46, []),
                (5.0, None, 1.28, 2.86, []),
                (5.5, None, 1.33, 2.96, ["at most 5 infrastructure hours"]),
                (4.0, 1.68, 1.68, 3.66, ["projection within the allocation",  # costlier activity, before 5 h
                                         "cumulative spend within the campaign allocation", "within the candidate's cap"])):
            with self.subTest(hours=hours, billed=billed):
                g, bad = self.gate(self.first_execution(hours), billed)
                self.assertEqual((g["e1_usd"], g["projection_usd"], bad), (e1, projection, failed))
                self.assertEqual(g["eligible"], not failed)

    def test_second_execution_needs_a_passed_clean_audited_first(self):
        for kw, condition in (({"outcome": "failure", "clean": False}, "first execution passed"),
                              ({"smoke": "failure"}, "first execution passed"),
                              ({"audit": "failure"}, "independent audit completed and agrees"),
                              ({"agreement": "disagrees with the destroy job"}, "independent audit completed and agrees"),
                              ({"residual": [{"id": "vpc-1"}]}, "no residual"),
                              ({"reconcile": {"registry": {"status": "audit-failed"}}}, "no residual"),
                              ({"drop": ("audit",)}, "records of the first execution"),
                              ({"drop": ("destroy",)}, "at most 5 infrastructure hours")):
            with self.subTest(kw=kw):
                g, bad = self.gate(self.first_execution(**kw))
                self.assertIn(condition, bad)
                self.assertFalse(g["eligible"])

    def test_second_execution_without_records_is_refused(self):
        g, bad = self.gate(None)
        self.assertFalse(g["eligible"])
        self.assertIn("records of the first execution", bad)

    def test_billing_never_lowers_e1(self):
        g, _ = self.gate(self.first_execution(4.0), billed=0.40)  # credits or a partial bill
        self.assertEqual((g["e1_usd"], g["e1_basis"]), (1.18, "estimate (model at the measured hours)"))

    def test_execution_cost_constants_are_conservative_against_the_estimator(self):
        """The controller's per-execution figure never falls below cost/estimate.py with the
        per-execution parameters of the reassessment, from 0 to 8 infrastructure hours."""
        sys.path.insert(0, str(ROOT / "cost"))
        import estimate as E
        per_execution = ["C1-smoke.busy_db_hours=1", "C1-smoke.pipeline_task_hours=0.5",
                         "C1-smoke.utility_task_hours=0.5", "C1-smoke.log_gb=0.15", "C1-smoke.s3_put=10000",
                         "C1-smoke.s3_get=100000", "C1-smoke.sm_requests=1000", "C1-smoke.kms_requests=1000",
                         "C1-smoke.lambda_requests=1500", "C1-smoke.lambda_gb_seconds=1500",
                         "C1-smoke.sfn_transitions=300", "C1-smoke.egress_gb=0.1", "C1-smoke.schedule_invocations=50"]
        for hours in (3, 3.5, 4, 5, 5.5, 6, 7, 8):
            est = E.run(ROOT / "cost" / "cost-model.json", [f"C1-smoke.infra_hours={hours}", *per_execution])
            model = next(c for c in est["campaigns"] if c["id"] == "C1-smoke")["total_with_contingency_usd"]
            with self.subTest(hours=hours):
                self.assertGreaterEqual(K.execution_cost_estimate(hours), model)
                self.assertLess(K.execution_cost_estimate(hours) - model, 0.02)

    def test_preflight_allows_two_planned_executions_only(self):
        args = {"stage": "preflight", "campaign": "C1-smoke", "out": tempfile.mkdtemp(), "release": "v0.8.0",
                    "account": "111111111111", "previous_dir": "", "previous_billed_usd": None}
        for execution, prev, expect in ((3, "", "at most two planned executions"),
                                        (2, "", "records of the first execution"),
                                        (1, "somewhere", "only for --execution 2")):
            with self.subTest(execution=execution):
                ctx = K.Context(mock.Mock(**{**args, "execution": execution, "previous_dir": prev}), None)
                with mock.patch.object(K.preflight, "gate_condition", return_value=(True, "")), \
                        mock.patch.object(K.preflight, "account_condition", return_value=(True, "")):
                    K.run_stage(ctx)
                self.assertEqual(ctx.record["outcome"], "refused")
                self.assertIn(expect, ctx.record["reason"])

    def test_lease_outlives_the_run_jobs_and_the_holder_its_window(self):
        self.assertGreaterEqual(K.LEASE_TTL_S, K.JOB_TIMEOUT_S["smoke"] + K.JOB_TIMEOUT_S["export"])
        self.assertLess(K.LEASE_SAFETY_S, K.LEASE_TTL_S)
        h = K.holder_for("1", AT + dt.timedelta(hours=6), AT)
        self.assertGreaterEqual(h.max_runtime_s, 6 * 3600)  # no takeover by runtime inside the window
        self.assertEqual(h.kind, "campaign")

    def test_benchmark_campaigns_are_refused_without_a80(self):
        self.assertFalse(K.SPECS["C1-smoke"].benchmark)
        args = mock.Mock(stage="preflight", campaign="C2-benchmark", out=tempfile.mkdtemp(), release="v0.8.0",
                         account="1" * 12)
        ctx = K.Context(args, None)
        self.assertEqual(K.run_stage(ctx), K.EXIT["refused"])


class DeployStateTest(unittest.TestCase):
    """ADR 0014 D5: only agreeing records prove a failure before apply; anything else is not that."""

    DEP = "smoke-12131709-1158"

    def records(self, rec=None, out=None, apply_log=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "deploy").mkdir()
        base = {"stage": "deploy", "deployment_id": self.DEP, "outcome": "recovery", "phase": "plan",
                "apply_started": False, "reason": "terraform plan failed"}
        if rec is not False:
            (d / "deploy/deploy.json").write_text(json.dumps({**base, **(rec or {})}))
        if out is not False:
            (d / "deploy/deployment.json").write_text(json.dumps({"deployment_id": self.DEP, "apply_started": False,
                                                                  **(out or {})}))
        if apply_log:
            (d / "deploy/apply.log").write_text("Creating...")
        return K.deploy_state(d, self.DEP)

    def test_the_attempt_1_shape_is_a_failure_before_apply(self):
        self.assertEqual(self.records(), ("failed before apply", []))
        for phase in K.PRE_APPLY_PHASES:
            self.assertEqual(self.records({"phase": phase})[0], "failed before apply")
        self.assertEqual(self.records({"outcome": "refused"})[0], "failed before apply")

    def test_anything_missing_or_contradictory_is_unknown(self):
        cases = {
            "no stage record": {"rec": False}, "no job output": {"out": False},
            "rc.1 job output without the flag": {"out": {"apply_started": None}},
            "record without the flag": {"rec": {"apply_started": None}},
            "the two disagree": {"out": {"apply_started": True}},
            "apply log present": {"apply_log": True}, "phase apply": {"rec": {"phase": "apply"}},
            "phase unknown": {"rec": {"phase": "whatever"}}, "cancelled": {"rec": {"outcome": "cancelled"}},
            "other deployment": {"rec": {"deployment_id": "smoke-12131709-0000"}},
            "other job output": {"out": {"deployment_id": "smoke-12131709-0000"}},
            "success without apply": {"rec": {"outcome": "success"}},
        }
        for name, kw in cases.items():
            with self.subTest(name):
                self.assertEqual(self.records(**kw)[0], "unknown")

    def test_states_after_apply_started(self):
        both = {"apply_started": True}
        self.assertEqual(self.records({**both, "phase": "apply", "reason": "terraform apply failed"}, both)[0],
                         "partial provisioning possible")
        self.assertEqual(self.records({**both, "phase": "apply", "outcome": "cancelled",
                                       "reason": "terraform apply interrupted: cancelled"}, both)[0], "apply interrupted")
        self.assertEqual(self.records({**both, "phase": "applied", "outcome": "success"}, both)[0], "applied")
        self.assertEqual(self.records({**both, "phase": "plan"}, both)[0], "unknown")
        self.assertEqual(set(K.DEPLOY_STATES), {"applied", "failed before apply", "apply interrupted",
                                                "partial provisioning possible", "unknown"})


class SuperviseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.tf = self.dir / "terraform"
        self.tf.write_text(FAKE_TF)
        self.tf.chmod(0o755)
        self.env = {**os.environ, "FAKE_TF_LOG": str(self.dir / "calls"), "FAKE_PLAN": "/dev/null"}

    def tearDown(self):
        self.tmp.cleanup()

    def run_tf(self, mode, *, lost=None, cancel=None, deadline=None, grace=5):
        env = {**self.env, "FAKE_APPLY": mode}
        lost, cancel = lost or threading.Event(), cancel or threading.Event()
        return S.supervise([str(self.tf), "apply"], log=self.dir / "apply.log", lost=lost, cancel=cancel,
                           deadline=deadline or time.monotonic() + 30, grace_s=grace, kill_after_s=2, env=env,
                           poll_s=0.05)

    def test_completed_apply_has_nothing_potentially_started(self):
        r = self.run_tf("ok")
        self.assertEqual((r["exit"], r["interrupted"], r["potentially_started"]), (0, None, []))
        self.assertIn("module.network.aws_vpc.this", r["completed"])

    def test_lease_loss_interrupts_and_records_the_started_operation(self):
        lost = threading.Event()
        threading.Timer(0.5, lost.set).start()
        r = self.run_tf("hang", lost=lost)
        self.assertEqual(r["interrupted"], "lease lost")
        self.assertEqual(r["signals"], ["SIGINT"])
        self.assertEqual(r["potentially_started"], [{"address": "module.network.aws_vpc.this", "operation": "Creating"}])
        self.assertNotEqual(r["exit"], 0)

    def test_deadline_and_cancellation_interrupt(self):
        self.assertEqual(self.run_tf("hang", deadline=time.monotonic() + 0.5)["interrupted"], "deadline")
        cancel = threading.Event()
        threading.Timer(0.5, cancel.set).start()
        self.assertEqual(self.run_tf("hang", cancel=cancel)["interrupted"], "cancelled")

    def test_escalates_when_sigint_is_ignored(self):
        lost = threading.Event()
        threading.Timer(0.5, lost.set).start()
        r = self.run_tf("hang-ignore-int", lost=lost, grace=0.5)
        self.assertEqual(r["signals"], ["SIGINT", "SIGTERM"])

    def test_progress_parser(self):
        p = S.Progress()
        for line in ("\x1b[0mmodule.a.aws_db_instance.this: Creating...", "module.b.aws_s3_bucket.this[\"ev\"]: Creating...",
                     "module.b.aws_s3_bucket.this[\"ev\"]: Creation complete after 2s [id=x]",
                     "module.a.aws_db_instance.this: Still creating... [10s elapsed]"):
            p.feed(line)
        self.assertEqual(p.potentially_started(), [{"address": "module.a.aws_db_instance.this", "operation": "Creating"}])


# --- stages against moto ----------------------------------------------------------------------------

@unittest.skipIf(mock_aws is None, "moto not installed (adapters job)")
class StageTest(unittest.TestCase):
    def setUp(self):
        os.environ.update({k: "testing" for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")})
        os.environ.update(AWS_DEFAULT_REGION=REGION, MOTO_ACCOUNT_ID=ACCOUNT, PDR_FAKE_CLOUD="moto-in-process",
                          GITHUB_RUN_ID="4242")
        os.environ.pop("AWS_PROFILE", None)
        self.m = mock_aws()
        self.m.start()
        self.s3 = boto3.client("s3", region_name=REGION)
        self.s3.create_bucket(Bucket=STATE_BUCKET)
        self.s3.put_bucket_versioning(Bucket=STATE_BUCKET, VersioningConfiguration={"Status": "Enabled"})
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.tf = self.dir / "terraform"
        self.tf.write_text(FAKE_TF)
        self.tf.chmod(0o755)
        self.images = self.dir / "images.json"
        self.images.write_text(json.dumps({"pipeline": DIGEST}))
        os.environ.update(FAKE_TF_LOG=str(self.dir / "tf-calls"), FAKE_APPLY="ok", FAKE_DESTROY="ok")
        self.cancel = threading.Event()
        self.start, self.clock = anchored_clock()
        self.costs = mock.patch.object(K, "campaign_costs", return_value={
            "allocation_usd": 3.0, "window_hours": 6.0, "estimate_usd": 2.16, "hourly_usd": 0.36})
        self.costs.start()
        self.input_data = dict(INPUT_DATA)
        fetch, upload = K.campaign_inputs.fetch, K.campaign_inputs.upload

        def uploaded(s3, bucket, *a, **k):  # the bucket the real apply would have created
            self.s3.create_bucket(Bucket=bucket)
            return upload(s3, bucket, *a, **k)

        def get(url):
            if url not in self.input_data:
                raise OSError("unreachable")
            return self.input_data[url], None
        self.databases = {n: {"engine_version": "16.13", "parameters": ["in-sync"]} for n in ("legacy", "catalog")}
        self.read_databases = K.provisioned_databases
        self.rds = mock.patch.object(K, "provisioned_databases", side_effect=lambda rds, prefix: self.databases)
        self.rds.start()
        self.inputs = mock.patch.multiple(K.campaign_inputs, lock=lambda: INPUTS, upload=mock.Mock(side_effect=uploaded),
                                          fetch=lambda dest, files: fetch(dest, files, get))
        self.inputs.start()

    def tearDown(self):
        self.inputs.stop()
        self.rds.stop()
        self.costs.stop()
        self.m.stop()
        self.tmp.cleanup()
        for k in ("FAKE_TF_LOG", "FAKE_APPLY", "FAKE_DESTROY", "FAKE_PLAN", "FAKE_PLAN_FAIL", "PDR_ROLE_ARN", "GITHUB_RUN_ID"):
            os.environ.pop(k, None)

    # helpers
    def session(self, role: str):
        iam = boto3.client("iam", region_name=REGION)
        try:
            arn = iam.get_role(RoleName=role)["Role"]["Arn"]
        except iam.exceptions.NoSuchEntityException:
            arn = iam.create_role(RoleName=role, Path="/pdr/", AssumeRolePolicyDocument="{}")["Role"]["Arn"]
        cr = boto3.client("sts", region_name=REGION).assume_role(RoleArn=arn, RoleSessionName="test")["Credentials"]
        os.environ["PDR_ROLE_ARN"] = arn
        names = (("access_key_id", "AccessKeyId"), ("secret_access_key", "SecretAccessKey"),
                 ("session_token", "SessionToken"))
        return boto3.Session(region_name=REGION, **{f"aws_{k}": cr[v] for k, v in names})

    def destroy_via_terraform(self, *extra):
        """ADR 0015 S-1: a campaign state is present, so the destroy runs terraform; the cross-check
        against that state is the same as without one (the fake deploy keeps no Terraform state)."""
        orig = K.C.assess
        with mock.patch.object(K.C, "assess", side_effect=lambda entry, inv, state, *a: orig(entry, inv, None, *a)):
            return self.stage("destroy", *extra)

    def stage(self, stage, *extra, role=None, **kw):
        role = role or K.ROLES.get(stage, "pdr-github-deploy")
        argv = [stage, "--campaign", "C1-smoke", "--out", str(self.dir / "out"), *extra]
        args = None

        original = K.Context

        def ctx_factory(*a, **k):
            return original(*a, **{**k, "cancel": self.cancel, "sleep": lambda s: None})
        with mock.patch.object(K, "Context", side_effect=ctx_factory):
            code = K.main(argv, session=self.session(role), terraform=str(self.tf), **kw)
        rec = json.loads((self.dir / "out" / stage / f"{stage}.json").read_text())
        return code, rec, args

    def tf_argv(self):
        p = self.dir / "tf-calls"
        return [[a for a in json.loads(x) if not a.startswith("-")] for x in p.read_text().splitlines()] if p.exists() else []

    def tf_calls(self):
        p = self.dir / "tf-calls"
        return [json.loads(x)[0] for x in p.read_text().splitlines()] if p.exists() else []

    def registry(self):
        return json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key="registry/deployments.json")["Body"].read())

    def lease(self, dep):
        return L.read(L.S3Store(self.s3, STATE_BUCKET), dep)

    def dep(self, token="ab12"):
        return f"smoke-{self.start.strftime('%m%d%H%M')}-{token}"

    def when_applying(self, action, timeout_s=30.0):
        """Run `action` once the fake terraform apply has started (its call is logged before it
        hangs), never on a fixed timer: the event then happens during the apply on any machine."""
        def wait():
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                if "apply" in self.tf_calls():
                    action()
                    return
                time.sleep(0.05)
        threading.Thread(target=wait, daemon=True).start()

    def deploy(self, plan=None, token="ab12", release="v0.8.0", run_limit="2.10"):
        dep = self.dep(token)
        prefix = f"pdr-{dep}"
        p = self.dir / "plan.json"
        p.write_text(json.dumps(plan or plan_doc(dep, prefix)))
        os.environ.update(FAKE_PLAN=str(p), FAKE_INPUT_BUCKET=f"{prefix}-inputs")
        limit = () if run_limit is None else ("--run-limit-usd", run_limit)
        code, rec, _ = self.stage("deploy", "--release", release, "--images", str(self.images), "--token", token,
                                  *limit, clock=self.clock)
        return code, rec

    # deploy
    def test_deploy_registers_leases_and_applies_the_checked_plan(self):
        code, rec = self.deploy()
        dep = rec["deployment_id"]
        self.assertEqual((code, rec["outcome"]), (0, "success"), rec.get("reason"))
        self.assertEqual(self.tf_calls(), ["init", "plan", "show", "apply", "output"])
        entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
        self.assertEqual(entry["status"], "active")
        lease = self.lease(dep)
        self.assertEqual((lease["status"], lease["holder"]["kind"], lease["holder"]["run_id"]), ("held", "campaign", "4242"))
        record = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=f"campaigns/{dep}.campaign.json")["Body"].read())
        self.assertEqual(record["lease"]["owner_id"], lease["holder"]["owner_id"])
        tfvars = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=f"campaigns/{dep}.tfvars.json")["Body"].read())
        self.assertEqual((tfvars["deployment_id"], tfvars["environment"]), (dep, "smoke"))
        self.assertEqual(json.loads((self.dir / "out/deploy/deployment.json").read_text())["deployment_id"], dep)

    def test_deploy_with_the_persistent_registry_record(self):
        """A-81: the digest record resolves to pdr-images digests of the caller's account; Terraform gets
        the repository ARNs and the digest guard."""
        from tools.lifecycle import image_digests as D
        doc = {"schema": D.SCHEMA, "release": "v0.8.0", "commit": "c" * 40, "images": {"pipeline": {
            "repository": "pdr-images/pipeline", "digest": "sha256:" + "a" * 64, "tag": "v0.8.0",
            "scan": {"status": "COMPLETE", "critical": 0}, "sbom_sha256": "b" * 64, "provenance": "attested"}}}
        self.images.write_text(json.dumps(doc))
        code, rec = self.deploy()
        self.assertEqual((code, rec["outcome"]), (0, "success"), rec.get("reason"))
        dep = rec["deployment_id"]
        tfvars = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=f"campaigns/{dep}.tfvars.json")["Body"].read())
        self.assertTrue(tfvars["require_persistent_images"])
        self.assertTrue(tfvars["task_images"]["pipeline"].endswith("/pdr-images/pipeline@sha256:" + "a" * 64))
        self.assertTrue(tfvars["image_repository_arns"]["pipeline"].endswith(":repository/pdr-images/pipeline"))

    def test_deploy_refuses_a_record_for_another_release_or_with_k6(self):
        from tools.lifecycle import image_digests as D
        img = {"repository": "pdr-images/pipeline", "digest": "sha256:" + "a" * 64, "tag": "v0.7.0",
               "scan": {"status": "COMPLETE", "critical": 0}, "sbom_sha256": "b" * 64, "provenance": "attested"}
        for doc in ({"schema": D.SCHEMA, "release": "v0.7.0", "commit": "c" * 40, "images": {"pipeline": img}},
                    {"schema": D.SCHEMA, "release": "v0.8.0", "commit": "c" * 40, "images": {
                        "pipeline": dict(img, tag="v0.8.0"), "k6": dict(img, repository="pdr-images/k6", tag="v0.8.0")}}):
            self.images.write_text(json.dumps(doc))
            _code, rec = self.deploy()
            self.assertEqual(rec["outcome"], "refused")
            self.assertEqual(self.tf_calls(), [])

    def test_b3_deploy_refuses_candidate_images_not_built_at_its_pinned_commit(self):
        # The repository's v0.8.0-rc.1 pins no commit yet (proposed): no digest record matches it.
        from tools.lifecycle import image_digests as D
        doc = {"schema": D.SCHEMA, "release": "v0.8.0-rc.1", "commit": "c" * 40, "images": {"pipeline": {
            "repository": "pdr-images/pipeline", "digest": "sha256:" + "a" * 64, "tag": "v0.8.0-rc.1",
            "scan": {"status": "COMPLETE", "critical": 0}, "sbom_sha256": "b" * 64, "provenance": "attested"}}}
        self.assertEqual(D.validate(doc), [])
        self.images.write_text(json.dumps(doc))
        _code, rec = self.deploy(release="v0.8.0-rc.1")
        self.assertEqual(rec["outcome"], "refused")
        self.assertIn("pinned by candidate", rec["reason"])
        self.assertEqual(self.tf_calls(), [])

    def test_deploy_refuses_while_another_deployment_is_active(self):
        self.s3.put_object(Bucket=STATE_BUCKET, Key="registry/deployments.json", Body=json.dumps({"deployments": [
            {"project": "payer-data-readiness", "deployment_id": "other-01", "region": REGION,
             "name_prefix": "pdr-smoke-other", "expires_at": "2099-01-01T00:00:00Z", "status": "active"}]}).encode())
        _code, rec = self.deploy()
        self.assertEqual(rec["outcome"], "refused")
        # the diagnosis tells the operator to wait for it, not to run the cleanup (A-78's refusal)
        self.assertIn("another deployment is active", rec["reason"])
        self.assertEqual(self.tf_calls(), [])
        self.assertEqual(len(self.registry()["deployments"]), 1)
        self.assertIsNone(self.lease(rec["deployment_id"]), "a refused deploy leaves no lease behind")

    def test_deploy_refuses_images_without_digest_before_any_write(self):
        self.images.write_text(json.dumps({"pipeline": "registry.example/pdr-pipeline:latest"}))
        _code, rec = self.deploy()
        self.assertEqual(rec["outcome"], "refused")
        self.assertNotIn("Contents", self.s3.list_objects_v2(Bucket=STATE_BUCKET))

    def test_deploy_refuses_the_wrong_role(self):
        p = self.dir / "plan.json"
        p.write_text("{}")
        os.environ["FAKE_PLAN"] = str(p)
        _code, rec, _ = self.stage("deploy", "--release", "v0.8.0", "--images", str(self.images), role="pdr-github-run")
        self.assertEqual(rec["outcome"], "refused")
        self.assertIn("identity", rec["reason"])

    def test_a_plan_that_deletes_is_never_applied(self):
        dep = self.dep()
        code, rec = self.deploy(plan=plan_doc(dep, f"pdr-{dep}", ("delete", "create")))
        self.assertEqual((code, rec["outcome"]), (K.EXIT["recovery"], "recovery"))
        self.assertNotIn("apply", self.tf_calls())
        self.assertEqual(self.lease(rec["deployment_id"])["status"], "held")  # destroy takes it from here
        self.assertTrue(rec["plan_problems"])

    def test_lease_loss_during_apply_interrupts_terraform(self):
        os.environ["FAKE_APPLY"] = "hang"

        def steal():
            for key in [o["Key"] for o in self.s3.list_objects_v2(Bucket=STATE_BUCKET, Prefix="leases/")["Contents"]]:
                rec = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=key)["Body"].read())
                rec["holder"] = {**rec["holder"], "kind": "cleanup", "owner_id": "x" * 32}
                rec["generation"] += 1
                self.s3.put_object(Bucket=STATE_BUCKET, Key=key, Body=json.dumps(rec).encode())
        self.when_applying(steal)
        with mock.patch.object(K, "HEARTBEAT_S", 0.3):
            _code, rec = self.deploy()
        self.assertEqual(rec["outcome"], "recovery")
        apply = next(a for a in rec["actions"] if a["action"] == "terraform apply")
        self.assertEqual(apply["interrupted"], "lease lost")
        self.assertEqual(apply["potentially_started"][0]["address"], "module.network.aws_vpc.this")
        self.assertIn("cleanup.yml", rec["next"])

    def test_lease_lost_before_apply_means_no_apply(self):
        real = K.check_plan

        def check_then_lose(plan, dep, prefix):
            key = f"leases/{dep}.json"
            rec = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=key)["Body"].read())
            rec.update(generation=rec["generation"] + 1, holder={**rec["holder"], "owner_id": "z" * 32})
            self.s3.put_object(Bucket=STATE_BUCKET, Key=key, Body=json.dumps(rec).encode())
            return real(plan, dep, prefix)
        with mock.patch.object(K, "check_plan", side_effect=check_then_lose):
            _code, rec = self.deploy()
        self.assertEqual(rec["outcome"], "recovery")
        self.assertTrue(rec["reason"].startswith("lease:"), rec["reason"])
        self.assertNotIn("apply", self.tf_calls())

    def test_cancellation_during_apply(self):
        os.environ["FAKE_APPLY"] = "hang"
        self.when_applying(self.cancel.set)
        code, rec = self.deploy()
        self.assertEqual((code, rec["outcome"]), (K.EXIT["cancelled"], "cancelled"), rec.get("reason"))
        apply = next(a for a in rec["actions"] if a["action"] == "terraform apply")
        self.assertEqual(apply["interrupted"], "cancelled")  # during the apply, not before it
        self.assertEqual(self.lease(rec["deployment_id"])["status"], "held")

    def test_a_failed_apply_goes_to_recovery_with_the_lease_held(self):
        os.environ["FAKE_APPLY"] = "fail"
        _code, rec = self.deploy()
        self.assertEqual(rec["outcome"], "recovery")
        self.assertEqual(self.lease(rec["deployment_id"])["status"], "held")

    # ADR 0014 D5: early failures
    def export_without_window(self, dep):
        return self.stage("export", "--deployment-id", dep, "--state-bucket", STATE_BUCKET,
                          "--dir", str(self.dir / "out"), "--lease-valid-until", "")

    def test_d5_failure_before_apply_is_recorded_and_cleaned_by_the_usual_path(self):
        """C1 attempt 1 (run 49138425217): the plan failed and export refused for want of a lease
        window. Now export records that nothing was deployed; the destroy still inventories
        (missing state proves nothing), and only its residual check releases the lease."""
        os.environ["FAKE_PLAN_FAIL"] = "1"
        code, rec = self.deploy()
        dep = rec["deployment_id"]
        self.assertEqual((code, rec["outcome"], rec["phase"], rec["apply_started"]),
                         (K.EXIT["recovery"], "recovery", "plan", False))
        self.assertNotIn("apply", self.tf_calls())
        self.assertEqual(json.loads((self.dir / "out/deploy/deployment.json").read_text()),
                         {"deployment_id": dep, "apply_started": False})
        self.assertEqual(self.lease(dep)["status"], "held", "no automatic release")
        buckets = {b["Name"] for b in self.s3.list_buckets()["Buckets"]}
        code, out, _ = self.export_without_window(dep)
        self.assertEqual((code, out["outcome"]), (0, "skipped"), out.get("reason"))
        self.assertEqual(out["deploy_state"]["state"], "failed before apply")
        self.assertTrue(out["result"].startswith("skipped: nothing deployed"))
        sums = self.dir / "out/export/evidence/SHA256SUMS"
        self.assertTrue(sums.exists(), "the stage records are packaged")
        self.assertEqual({b["Name"] for b in self.s3.list_buckets()["Buckets"]}, buckets, "nothing uploaded or created")
        entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
        self.assertEqual(entry["status"], "active", "export never changes the registry")
        self.assertEqual(self.lease(dep)["status"], "held", "export never releases the lease")
        _code, gone, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "success",
                                    "--evidence-sums", str(sums))
        self.assertEqual(gone["outcome"], "success", gone.get("reason"))
        self.assertNotIn("destroy", self.tf_calls(), "no state: no terraform destroy; the inventory decides")
        self.assertEqual(self.lease(dep)["status"], "released")
        _code, audit, _ = self.stage("audit", "--deployment-id", dep)
        self.assertEqual((audit["outcome"], audit["agreement"]), ("success", "consistent"), audit)

    def test_d5_a_resource_left_by_a_pre_apply_failure_is_still_found(self):
        """Missing state never proves absence: tagged resources of the deployment are still swept."""
        os.environ["FAKE_PLAN_FAIL"] = "1"
        _code, rec = self.deploy()
        dep, prefix = rec["deployment_id"], rec["name_prefix"]
        from pdr_lifecycle import fake
        fake.deploy(boto3.Session(region_name=REGION), REGION, dep, prefix,
                    dt.datetime.fromisoformat(rec["expires_at"]), tasks=0)
        # something to keep (an empty evidence bucket is not kept: ADR 0015 S-1)
        self.s3.put_object(Bucket=f"{prefix}-evidence", Key="evidence/partial.json", Body=b"{}")
        _code, gone, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "skipped")
        self.assertEqual(gone["outcome"], "failure", "the evidence bucket is kept without a verified export")
        removed = {a["id"] for a in gone["journal"]["actions"] if a["action"] == "delete"}
        self.assertIn(f"s3:bucket:{prefix}-inputs", removed, "the inventory found the leftovers without any state")
        self.assertIn(f"rds:db-instance:{prefix}-legacy", gone["journal"]["in_flight"])
        self.assertEqual(gone["registry"]["status"], "destroyed", "never audited-clean while anything is kept")
        self.assertEqual(self.lease(dep)["status"], "released")  # released as "retained" (ADR 0015 S-1)
        self.assertEqual(self.lease(dep)["outcome"], "retained")

    def test_d5_apply_failed_or_interrupted_still_refuses_the_export(self):
        for mode, token, state in (("fail", "ab13", "partial provisioning possible"), ("hang", "ab14", "apply interrupted")):
            with self.subTest(mode=mode):
                os.environ["FAKE_APPLY"] = mode
                if mode == "hang":
                    (self.dir / "tf-calls").unlink()  # when_applying watches for this deploy's apply only
                    self.when_applying(self.cancel.set)
                _code, rec = self.deploy(token=token)
                self.cancel.clear()
                self.assertEqual((rec["phase"], rec["apply_started"]), ("apply", True), rec.get("reason"))
                self.assertTrue(json.loads((self.dir / "out/deploy/deployment.json").read_text())["apply_started"])
                self.assertEqual(K.deploy_state(self.dir / "out", rec["deployment_id"])[0], state)
                _code, out, _ = self.export_without_window(rec["deployment_id"])
                self.assertEqual(out["outcome"], "refused", out)
                self.assertEqual(out["deploy_state"]["state"], state)
                self.assertEqual(list((self.dir / "out/export").rglob("SHA256SUMS")), [])
                self.set_status(rec["deployment_id"], "audited-clean")  # lets the next deploy start (A-78)

    # destroy and audit
    def deployed(self, token="cd34"):
        from pdr_lifecycle import fake
        _code, rec = self.deploy(token=token)
        dep, prefix = rec["deployment_id"], rec["name_prefix"]
        self.window = rec["lease_handoff"]["valid_until"]  # A-77: what the run jobs inherit
        ids = fake.deploy(boto3.Session(region_name=REGION), REGION, dep, prefix,
                          dt.datetime.fromisoformat(rec["expires_at"]), tasks=1)
        return dep, prefix, ids

    def test_destroy_removes_everything_and_releases_the_lease(self):
        dep, prefix, _ = self.deployed()
        body = b"evidence of the campaign\n"  # what the export would have uploaded, and its sums
        self.s3.put_object(Bucket=f"{prefix}-evidence", Key="evidence/report.md", Body=body)
        sums = self.dir / "SHA256SUMS"
        sums.write_text(f"{hashlib.sha256(body).hexdigest()}  report.md\n")
        _code, rec, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "success",
                                  "--evidence-sums", str(sums))
        self.assertEqual(rec["outcome"], "success", rec.get("reason") or rec.get("audit"))
        entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
        self.assertEqual(entry["status"], "audited-clean")
        self.assertEqual(self.lease(dep)["status"], "released")
        _code, audit, _ = self.stage("audit", "--deployment-id", dep)
        self.assertEqual(audit["outcome"], "success", audit)
        self.assertEqual(audit["agreement"], "consistent")

    # D-117: the publication barrier
    def published(self):
        return {p.relative_to(self.dir / "out").as_posix(): p.read_text() for p in (self.dir / "out").rglob("*") if p.is_file()}

    def coded(self, run):
        """The exit code of a stage, also when its record is withheld (the helpers read it back)."""
        codes, main = [], K.main
        with mock.patch.object(K, "main", side_effect=lambda *a, **k: codes.append(main(*a, **k)) or codes[-1]):
            try:
                run()
            except FileNotFoundError:
                pass
        return codes[-1]

    def test_d117_identifiers_in_the_terraform_log_never_reach_the_artifact(self):
        made_up = "9876" + "54321098"
        line = f"module.x: Creation complete [id=arn:aws:iam::{made_up}" + f":role/x] key ASIA{'Q' * 16}"
        with mock.patch.dict(os.environ, {"FAKE_PRINT": line}):
            dep, _prefix, _ = self.deployed()
            _code, rec, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "failure")
        self.assertEqual(rec["outcome"], "success", rec.get("reason"))
        files = self.published()
        self.assertIn("<arn-", files["deploy/apply.log"])
        for name, text in files.items():
            self.assertNotIn(made_up, text, name)
            self.assertNotIn("ASIA" + "Q" * 16, text, name)

    def test_d117_a_failing_sanitizer_withholds_the_records_and_never_the_cleanup(self):
        broken = mock.patch.object(K.publication, "clean_copy", side_effect=K.publication.Withheld("a.log: account"))
        with broken:
            code = self.coded(self.deploy)
        self.assertEqual(code, K.EXIT["failure"], "the campaign stops: smoke does not run")
        files = self.published()
        self.assertEqual(set(files), {"deploy/deployment.json", "deploy/WITHHELD.json"})
        dep = json.loads(files["deploy/deployment.json"])["deployment_id"]
        from pdr_lifecycle import fake
        listed = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
        fake.deploy(boto3.Session(region_name=REGION), REGION, dep, f"pdr-{dep}",
                    dt.datetime.fromisoformat(listed["expires_at"]), tasks=1)
        with broken:
            code = self.coded(lambda: self.stage("destroy", "--deployment-id", dep, "--export-result", "failure"))
            self.assertEqual(code, 0)
            code = self.coded(lambda: self.stage("audit", "--deployment-id", dep))
            self.assertEqual(code, 0)
        entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
        self.assertEqual(entry["status"], "audited-clean")
        self.assertEqual(self.lease(dep)["status"], "released")
        self.assertEqual({n for n in self.published() if n.startswith(("destroy", "audit"))},
                         {"destroy/WITHHELD.json", "audit/WITHHELD.json"})
        _code, rep, _ = self.stage("report", "--dir", str(self.dir / "out"))
        self.assertFalse(rep["clean"], "a campaign whose records are missing is never reported clean")

    def test_d117_an_error_in_the_barrier_itself_never_stops_the_cleanup(self):
        dep, _prefix, _ = self.deployed()
        with mock.patch.object(K.publication, "publish", side_effect=OSError("disk full")):
            code = self.coded(lambda: self.stage("destroy", "--deployment-id", dep, "--export-result", "failure"))
        self.assertEqual(code, 0)
        self.assertEqual({n for n in self.published() if n.startswith("destroy")}, {"destroy/WITHHELD.json"})

    def test_d117_a_cancelled_stage_publishes_only_checked_records(self):
        dep, _prefix, _ = self.deployed()
        with mock.patch.object(K, "wait_execution", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET, "--lease-valid-until", self.window)
        self.assertNotIn("smoke/WITHHELD.json", self.published())

    def test_destroy_with_roles_left_in_the_state_is_not_audited_clean(self):
        # 0.8-70: the sweep removes what the inventory lists; a campaign role still in the state was
        # not destroyed (the fake terraform here removes nothing), so the deployment is not clean.
        dep, prefix, _ = self.deployed()
        role = {"mode": "managed", "type": "aws_iam_role", "name": "this", "module": "module.iam",
                "instances": [{"attributes": {"id": f"{prefix}-states", "name": f"{prefix}-states"}}]}
        self.s3.put_object(Bucket=STATE_BUCKET, Key=f"campaigns/{dep}.tfstate",
                           Body=json.dumps({"version": 4, "resources": [role]}).encode())
        _code, rec, _ = self.destroy_via_terraform("--deployment-id", dep, "--export-result", "success")
        self.assertEqual((rec["outcome"], rec["result"]), ("failure", "cleanup incomplete"), rec)
        self.assertEqual([r["id"] for r in rec["audit"]["roles_left"]], [f"{prefix}-states"])
        self.assertEqual(self.status(dep), "destroyed")
        self.assertEqual(self.lease(dep)["status"], "released")

    def test_a_campaign_role_missing_from_the_state_fails_the_independent_audit(self):
        # 0.8-73: the destroy reads the roles left from the state (0.8-70); with no state (or an
        # inconsistent one) a live campaign role is still found by the independent audit, from IAM
        dep, prefix, _ = self.deployed()
        _code, rec, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "failure")
        self.assertEqual(self.status(dep), "audited-clean", rec)
        iam = boto3.client("iam", region_name=REGION)
        # this deployment's (under the campaign path) and another deployment's; the simulator's own
        # {prefix}-states sits at "/", a path the deploy role can never create a campaign role in
        for name in (f"{prefix}-task-pipeline", "pdr-smoke-12312359-ffff-task-pipeline"):
            iam.create_role(RoleName=name, Path="/pdr/", AssumeRolePolicyDocument="{}")
        _code, audit, _ = self.stage("audit", "--deployment-id", dep)
        self.assertEqual((audit["outcome"], audit["agreement"]), ("failure", "disagrees with the destroy job"), audit)
        self.assertEqual([r["id"] for r in audit["audit"]["roles_present"]], [f"{prefix}-task-pipeline"],
                         "only this deployment's roles; the permanent pdr-github-* roles never match")
        _code, out, _ = self.stage("reconcile", "--deployment-id", dep, "--audit-result", audit["outcome"])
        self.assertEqual(self.status(dep), "audit-failed", out)

    def status(self, dep):
        return next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)["status"]

    def buckets(self):
        return {b["Name"] for b in self.s3.list_buckets()["Buckets"]}

    def assert_retained(self, dep, prefix, rec):
        """ADR 0015 S-1: kept for real (out of the state, still present), never audited-clean, and the
        independent audit agrees with the destroy job."""
        self.assertEqual((rec["outcome"], rec["result"]), ("failure", "evidence retained"), rec)
        self.assertEqual(rec["evidence_retention"]["decision"], "retained")
        self.assertEqual(rec["evidence_retention"]["state_removed"],
                         ['module.s3.aws_s3_bucket.this["evidence"]', 'module.s3.aws_s3_bucket_versioning.this["evidence"]'])
        self.assertIn(f"{prefix}-evidence", self.buckets())
        self.assertEqual(self.status(dep), "destroyed")
        self.assertEqual(self.lease(dep)["outcome"], "retained")
        calls = self.tf_argv()
        rm = [i for i, c in enumerate(calls) if c[:2] == ["state", "rm"]]
        destroy = [i for i, c in enumerate(calls) if c[0] == "destroy"]
        self.assertTrue(rm and destroy and rm[-1] < destroy[-1], "state rm precedes destroy")
        _code, audit, _ = self.stage("audit", "--deployment-id", dep)
        self.assertEqual((audit["outcome"], audit["agreement"]), ("failure", "consistent"), audit)

    def with_evidence(self, prefix, body=b"partial export\n"):
        self.s3.put_object(Bucket=f"{prefix}-evidence", Key="evidence/report.md", Body=body)
        dep = prefix.removeprefix("pdr-")  # a campaign state, so the destroy runs terraform (S-1 path)
        self.s3.put_object(Bucket=STATE_BUCKET, Key=f"campaigns/{dep}.tfstate",
                           Body=json.dumps({"version": 4, "resources": []}).encode())
        return body

    def test_failed_export_with_an_empty_evidence_bucket_destroys_everything(self):
        # S-1, as measured in C1 rc.2 cycle 1: nothing to keep, so nothing is kept and the deployment is clean
        dep, prefix, _ids = self.deployed()
        _code, rec, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "failure")
        self.assertEqual((rec["outcome"], rec["result"]), ("success", "destroyed completely"), rec)
        self.assertEqual(rec["evidence_retention"]["decision"], "not retained")
        self.assertNotIn(f"{prefix}-evidence", self.buckets())
        self.assertEqual(self.status(dep), "audited-clean")
        self.assertFalse([c for c in self.tf_argv() if c[0] == "state"])
        _code, audit, _ = self.stage("audit", "--deployment-id", dep)
        self.assertEqual((audit["outcome"], audit["agreement"]), ("success", "consistent"), audit)

    def test_failed_export_keeps_the_evidence_bucket_and_the_deployment_unclean(self):
        dep, prefix, _ids = self.deployed()
        self.with_evidence(prefix)
        _code, rec, _ = self.destroy_via_terraform("--deployment-id", dep, "--export-result", "failure")
        self.assert_retained(dep, prefix, rec)

    def test_partial_or_interrupted_export_keeps_the_evidence(self):
        for result in ("cancelled", "skipped"):
            with self.subTest(export=result):
                dep, prefix, _ids = self.deployed(token={"cancelled": "ca11", "skipped": "5k1p"}[result])
                self.with_evidence(prefix)
                _code, rec, _ = self.destroy_via_terraform("--deployment-id", dep, "--export-result", result)
                self.assert_retained(dep, prefix, rec)
                self.set_status(dep, "audited-clean")  # lets the next deploy of the loop start (A-78)

    def test_checksum_mismatch_keeps_the_evidence(self):
        dep, prefix, _ids = self.deployed()
        self.with_evidence(prefix, b"what the bucket holds\n")
        sums = self.dir / "SHA256SUMS"
        sums.write_text(f"{hashlib.sha256(b'what the export recorded').hexdigest()}  report.md\n")
        _code, rec, _ = self.destroy_via_terraform("--deployment-id", dep, "--export-result", "success", "--evidence-sums", str(sums))
        self.assertTrue(rec["evidence_verification"] and rec["evidence_verification"] != "verified")
        self.assert_retained(dep, prefix, rec)

    def test_retention_that_cannot_leave_the_state_skips_terraform_and_keeps_the_evidence(self):
        # the sweep removes the rest and keeps the bucket: retention never blocks the other removals
        dep, prefix, _ids = self.deployed()
        self.with_evidence(prefix)
        os.environ["FAKE_STATE_RM"] = "fail"
        try:
            _code, rec, _ = self.destroy_via_terraform("--deployment-id", dep, "--export-result", "failure")
        finally:
            os.environ.pop("FAKE_STATE_RM")
        self.assertFalse([c for c in self.tf_argv() if c[0] == "destroy"])
        self.assertTrue(rec["destroy"].startswith("skipped: the kept evidence bucket"), rec)
        self.assertEqual(rec["evidence_retention"]["state_removed"], [])
        self.assertIn(f"{prefix}-evidence", self.buckets())
        self.assertEqual((rec["result"], self.status(dep)), ("evidence retained", "destroyed"), rec)
        self.assertFalse(rec["audit"]["residual"], "everything else was removed")

    def test_destroy_result_follows_the_observation(self):
        class S3:
            exceptions = boto3.client("s3", region_name=REGION).exceptions

            def __init__(self, present):
                self.present = present

            def head_bucket(self, Bucket):
                if not self.present:
                    raise self.exceptions.ClientError({"Error": {"Code": "404"}}, "HeadBucket")
        ev = [type("R", (), {"id": "pdr-smoke-x-evidence"})()]
        clean = {"residual": [], "listing_errors": {}}
        self.assertEqual(K.destroy_result(clean, {}, True, ev, S3(True)), ("evidence retained", "destroyed"))
        # the C1 rc.2 cycle 1 case: kept by intention, gone in fact -> clean, not "destroyed"
        self.assertEqual(K.destroy_result(clean, {}, True, ev, S3(False)), ("destroyed completely", "audited-clean"))
        self.assertEqual(K.destroy_result({"residual": [{"id": "x"}]}, {}, False, [], S3(False)), ("cleanup incomplete", "destroyed"))
        self.assertEqual(K.destroy_result(clean, {"x": "e"}, False, [], S3(False)), ("cleanup incomplete", "destroyed"))
        self.assertEqual(K.destroy_result({**clean, "listing_errors": {"s3": "e"}}, {}, False, [], S3(False)),
                         ("cleanup incomplete", "destroyed"))

    def test_destroy_never_fights_another_holder(self):
        dep, prefix, _ids = self.deployed()
        key = f"leases/{dep}.json"
        rec = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=key)["Body"].read())
        rec.update(generation=rec["generation"] + 1, holder={**rec["holder"], "kind": "cleanup", "owner_id": "y" * 32})
        self.s3.put_object(Bucket=STATE_BUCKET, Key=key, Body=json.dumps(rec).encode())
        _code, out, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "success")
        self.assertEqual(out["outcome"], "recovery")
        self.assertIn(f"{prefix}-legacy", {d["DBInstanceIdentifier"] for d in
                                           boto3.client("rds", region_name=REGION).describe_db_instances()["DBInstances"]})
        self.assertNotIn("destroy", self.tf_calls())

    def test_destroy_never_force_unlocks(self):
        dep, prefix, _ids = self.deployed()
        self.s3.put_object(Bucket=STATE_BUCKET, Key=f"campaigns/{dep}.tfstate.tflock",
                           Body=json.dumps({"ID": "lock-1", "Created": "2026-01-01T00:00:00Z"}).encode())
        _code, out, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "success")
        self.assertEqual(out["outcome"], "recovery")
        self.assertNotIn("force-unlock", self.tf_calls())
        self.assertEqual(len(boto3.client("ecs", region_name=REGION).list_tasks(cluster=prefix)["taskArns"]), 1)

    def test_destroy_with_nothing_registered(self):
        _code, out, _ = self.stage("destroy", "--deployment-id", "smoke-12111540-zz99", "--export-result", "skipped")
        self.assertEqual(out["outcome"], "success")
        self.assertIn("nothing was registered", out["note"])

    def test_smoke_refuses_without_the_state_bucket_and_without_the_state_machine(self):
        dep, _prefix, _ = self.deployed()
        _code, out, _ = self.stage("smoke", "--deployment-id", dep)
        self.assertEqual(out["outcome"], "refused")
        boto3.client("stepfunctions", region_name=REGION).delete_state_machine(
            stateMachineArn=next(m["stateMachineArn"] for m in boto3.client("stepfunctions", region_name=REGION)
                                 .list_state_machines()["stateMachines"] if m["name"].endswith("-prepare")))
        _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET)
        self.assertEqual(out["outcome"], "refused")
        self.assertIn("prepare", out["reason"])

    # 0.8-24: the workload's external inputs, before anything exists, on S3, and before the first task
    def test_c24_deploy_uploads_the_locked_inputs_and_their_manifest(self):
        code, rec = self.deploy()
        self.assertEqual((code, rec["outcome"]), (0, "success"), rec.get("reason"))
        bucket, prefix = f"{rec['name_prefix']}-inputs", f"staged/{rec['deployment_id']}/"
        got = {o["Key"]: self.s3.get_object(Bucket=bucket, Key=o["Key"])["Body"].read()
               for o in self.s3.list_objects_v2(Bucket=bucket)["Contents"]}
        self.assertEqual(json.loads(got.pop(prefix + "manifest.json"))["files"], INPUTS)
        self.assertEqual(got, {prefix + k: INPUT_DATA[e["url"]] for k, e in INPUTS.items()})

    def test_c24_a_missing_or_changed_input_stops_the_deploy_before_anything_exists(self):
        for i, (label, data) in enumerate((("missing", None), ("changed", b"synthex"))):
            with self.subTest(label):
                self.input_data = dict(INPUT_DATA)
                self.input_data.pop("https://inputs.example/jar")
                if data:
                    self.input_data["https://inputs.example/jar"] = data
                _code, rec = self.deploy(token=f"i{i}9z")
                self.assertEqual(rec["outcome"], "refused")
                self.assertIn("synthea/s.jar", rec["reason"])
                self.assertNotIn("Contents", self.s3.list_objects_v2(Bucket=STATE_BUCKET))
                self.assertEqual(self.tf_calls(), [])

    def test_c93_a_database_that_refuses_wal2json_ends_the_deploy_before_the_inputs(self):
        self.databases["legacy"]["engine_version"] = "16.15"
        _code, rec = self.deploy()
        self.assertEqual((rec["outcome"], rec["phase"], rec["apply_started"]), ("recovery", "databases", True))
        self.assertIn("16.15", rec["reason"])
        self.assertEqual(rec["databases"]["legacy"]["engine_version"], "16.15")
        K.campaign_inputs.upload.assert_not_called()

    def test_c93_the_provisioned_version_is_read_from_rds(self):
        import boto3
        rds = boto3.client("rds", region_name="us-east-1")
        for n in ("legacy", "catalog"):
            rds.create_db_instance(DBInstanceIdentifier=f"p-{n}", Engine="postgres", EngineVersion="16.13",
                                   DBInstanceClass="db.t4g.small", AllocatedStorage=20, MasterUsername="u", MasterUserPassword="x" * 12)
        got = self.read_databases(rds, "p")
        self.assertEqual({n: d["engine_version"] for n, d in got.items()}, {"legacy": "16.13", "catalog": "16.13"})

    def test_c93_only_versions_before_16_15_are_accepted(self):
        self.assertEqual([v for v in ("16.0", "16.13", "16.14", "16.15", "16.16", "17.1", "16", "15.9", "") if not K.wal2json_problem(v)],
                         ["16.0", "16.13", "16.14"])

    def test_c24_a_failed_upload_goes_to_recovery_with_the_lease_held(self):
        with mock.patch.object(K.campaign_inputs, "upload", side_effect=K.campaign_inputs.InputError("x: differs")):
            _code, rec = self.deploy()
        self.assertEqual((rec["outcome"], rec["phase"], rec["apply_started"]), ("recovery", "inputs", True))
        self.assertEqual(self.lease(rec["deployment_id"])["status"], "held")

    def test_c24_no_downloaded_input_is_left_after_success_failure_or_refusal(self):
        real, made = K.tempfile.TemporaryDirectory, []

        def tracked(*a, **k):
            made.append(real(*a, **k))
            return made[-1]
        changed = {**INPUT_DATA, "https://inputs.example/jar": b"synthex"}
        for i, (outcome, env, data) in enumerate((("success", {}, INPUT_DATA), ("recovery", {"FAKE_APPLY": "fail"}, INPUT_DATA),
                                                  ("refused", {}, changed))):
            with self.subTest(outcome), mock.patch.object(K.tempfile, "TemporaryDirectory", tracked), mock.patch.dict(os.environ, env):
                self.input_data = data
                for o in self.s3.list_objects_v2(Bucket=STATE_BUCKET).get("Contents", []):  # an empty registry each time
                    self.s3.delete_object(Bucket=STATE_BUCKET, Key=o["Key"])
                _code, rec = self.deploy(token=f"t{i}9z")
                self.assertEqual(rec["outcome"], outcome, rec.get("reason"))
                self.assertEqual([Path(d.name).exists() for d in made if "pdr-inputs-" in d.name], [False] * (i + 1))

    def test_c24_smoke_starts_nothing_without_the_locked_inputs(self):
        dep, prefix, _ = self.deployed()
        key = f"staged/{dep}/synthea/s.jar"
        for label, change in (("changed", lambda: self.s3.put_object(Bucket=f"{prefix}-inputs", Key=key, Body=b"synthex")),
                              ("missing", lambda: self.s3.delete_object(Bucket=f"{prefix}-inputs", Key=key))):
            change()
            with self.subTest(label), mock.patch.object(K, "wait_execution", return_value="SUCCEEDED"):
                _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET,
                                           "--lease-valid-until", self.window)
                self.assertEqual(out["outcome"], "refused")
                self.assertIn("synthea/s.jar", out["reason"])
                self.assertEqual(out["actions"], [], "no execution started")

    def test_smoke_cancelled_stops_its_execution(self):
        dep, _prefix, _ = self.deployed()
        with mock.patch.object(K, "wait_execution", side_effect=K.Recovery("cancelled before the execution finished")):
            _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET,
                                       "--lease-valid-until", self.window)
        self.assertEqual(out["outcome"], "recovery")
        self.assertEqual([a["action"] for a in out["actions"]], ["StopExecution"])

    # 0.8-86: the run budget, from the preflight through the deploy to the in-run guard
    def test_c86_deploy_requires_the_run_budget(self):
        for i, limit in enumerate((None, "", "0.50", "1.07", "nan", "inf", "-2")):
            with self.subTest(limit=limit):
                code, rec = self.deploy(token=f"r{i}9z", run_limit=limit)
                self.assertNotEqual(code, 0)
                self.assertIn(rec["outcome"], ("refused", "configuration-error"), rec)
                self.assertNotIn("registry", rec, "refused before anything is registered or created")
        self.assertFalse(any(d["deployment_id"].endswith("9z") for d in self.registry_or_empty()["deployments"]))

    def test_c86_deploy_records_the_run_budget_at_the_boundary(self):
        code, rec = self.deploy(run_limit="1.08")  # one planned execution: the least admitted
        self.assertEqual(code, 0, rec.get("reason"))
        entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == rec["deployment_id"])
        self.assertEqual(entry["run_limit_usd"], 1.08)

    def test_c86_smoke_refuses_without_a_recorded_run_budget(self):
        dep, _prefix, _ = self.deployed()
        doc = self.registry()
        next(d for d in doc["deployments"] if d["deployment_id"] == dep).pop("run_limit_usd")
        self.s3.put_object(Bucket=STATE_BUCKET, Key="registry/deployments.json", Body=json.dumps(doc))
        with mock.patch.object(K, "wait_execution", return_value="SUCCEEDED"):
            _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET,
                                       "--lease-valid-until", self.window)
        self.assertEqual(out["outcome"], "refused")
        self.assertIn("run_limit_usd", out["reason"])
        self.assertEqual(out["actions"], [], "nothing started")

    def test_c86_smoke_stops_at_90_percent_of_the_run_budget_not_of_the_allocation(self):
        dep, _prefix, _ = self.deployed()  # run budget USD 2.10: the guard stops at 1.89
        # A faster rate than the stub's, so both checks fall inside the lease window (about 2.2 h here)
        costs = {"allocation_usd": 3.0, "window_hours": 6.0, "estimate_usd": 2.16, "hourly_usd": 1.2}
        for hours, outcome in ((1.5, "success"), (1.6, "refused")):  # USD 1.80 and 1.92
            with self.subTest(hours=hours), mock.patch.object(K, "wait_execution", return_value="SUCCEEDED"), \
                    mock.patch.object(K, "campaign_costs", return_value=costs):
                late = functools.partial(lambda h: self.clock() + dt.timedelta(hours=h), hours)
                _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET,
                                           "--lease-valid-until", self.window, clock=late)
                self.assertEqual(out["outcome"], outcome, out.get("reason"))
                self.assertEqual(out["cost"][0]["limit_usd"], 2.1)
                if outcome == "refused":  # the allocation's 90 % (USD 2.70) would still have allowed it
                    self.assertIn("run budget", out["reason"])
                    self.assertLess(out["cost"][0]["projected_usd"], 0.9 * 3.0)

    def test_c86_cleanup_never_needs_the_run_budget(self):
        dep, _prefix, _ = self.deployed()
        doc = self.registry()
        next(d for d in doc["deployments"] if d["deployment_id"] == dep).pop("run_limit_usd")
        self.s3.put_object(Bucket=STATE_BUCKET, Key="registry/deployments.json", Body=json.dumps(doc))
        _code, rec, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "skipped")
        self.assertEqual(rec["outcome"], "success", rec.get("reason") or rec.get("audit"))
        entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
        self.assertEqual(entry["status"], "audited-clean")

    def registry_or_empty(self):
        try:
            return self.registry()
        except self.s3.exceptions.NoSuchKey:
            return {"deployments": []}

    # A-77: one campaign lease across the jobs
    def test_a77_deploy_hands_the_lease_window_to_the_run_jobs(self):
        dep, _prefix, _ = self.deployed()
        rec = self.lease(dep)
        handoff = json.loads((self.dir / "out" / "deploy" / "deploy.json").read_text())["lease_handoff"]
        expires = dt.datetime.fromisoformat(rec["expires_at"])
        self.assertEqual(handoff["valid_until"], K.iso(expires - dt.timedelta(seconds=K.LEASE_SAFETY_S)))
        self.assertEqual(handoff["generation"], rec["generation"])
        job_output = json.loads((self.dir / "out" / "deploy" / "deployment.json").read_text())
        self.assertEqual(job_output, {"deployment_id": dep, "apply_started": True, "lease_valid_until": handoff["valid_until"]})
        self.assertEqual((rec["status"], rec["holder"]["kind"]), ("held", "campaign"))

    def test_a77_a_run_job_mutates_only_inside_the_window(self):
        dep, _prefix, _ = self.deployed()
        sfn = boto3.client("stepfunctions", region_name=REGION)

        def executions():
            return sum(len(sfn.list_executions(stateMachineArn=m["stateMachineArn"])["executions"])
                       for m in sfn.list_state_machines()["stateMachines"])
        past = K.iso(dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1))
        soon = K.iso(dt.datetime.now(dt.UTC) + dt.timedelta(seconds=K.MIN_VALIDITY_S - 30))
        for window, why in (("", "missing"), ("not-a-time", "invalid"), (past, "past"), (soon, "too short")):
            with self.subTest(why), mock.patch.object(K, "wait_execution", return_value="SUCCEEDED"):
                _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET,
                                           "--lease-valid-until", window)
                self.assertEqual(out["outcome"], "refused", out)
                self.assertEqual(executions(), 0, "nothing may start outside the window")
        with mock.patch.object(K, "wait_execution", return_value="SUCCEEDED"):
            _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET,
                                       "--lease-valid-until", self.window)
        self.assertEqual(out["outcome"], "success", out.get("reason"))
        # C1 since B2 (D-89): prepare, lakehouse-full-refresh, smart-key-writer; the window is
        # checked before each one starts.
        self.assertEqual(executions(), len(K.SPECS["C1-smoke"].workload))
        self.assertEqual(len(out["lease_window"]), len(K.SPECS["C1-smoke"].workload))
        self.assertTrue(all(w["seconds_left"] > K.MIN_VALIDITY_S for w in out["lease_window"]))

    def test_a77_export_refuses_outside_the_window(self):
        dep, _prefix, _ = self.deployed()
        past = K.iso(dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1))
        for window in ("", past):
            with self.subTest(window=window or "missing"):
                _code, out, _ = self.stage("export", "--deployment-id", dep, "--state-bucket", STATE_BUCKET,
                                           "--dir", str(self.dir / "out"), "--lease-valid-until", window)
                self.assertEqual(out["outcome"], "refused", out)
                self.assertIn("lease window", out["reason"])
                # refused before any work: nothing read, nothing packaged (not only before the uploads)
                self.assertEqual(list(self.dir.rglob("LIMITATIONS.md")), [], "no evidence package was written")

    def test_a77_no_other_holder_while_the_run_jobs_work(self):
        """Mutual exclusion through the handoff: the cleanup and the watchdog cannot take the
        campaign lease, inside the window or after the lease's expiry while the campaign run is
        not proven ended (the residual fencing case of a run job queued past the TTL)."""
        dep, _prefix, _ = self.deployed()
        store = L.S3Store(self.s3, STATE_BUCKET)
        for later, label in ((dt.timedelta(minutes=30), "inside the window"),
                             (dt.timedelta(seconds=K.LEASE_TTL_S + 3600), "lease expired, run still in progress")):
            for kind, max_rt in (("cleanup", 3600), ("watchdog", 120)):
                with self.subTest(label=label, kind=kind):
                    at = dt.datetime.now(dt.UTC) + later
                    other = L.Lease(store, dep, L.Holder(kind, "other-run", max_rt), 600, 60, clock=lambda at=at: at)
                    with self.assertRaises(L.LeaseBusy):
                        other.acquire(holder_inactive=lambda rec: False)  # the campaign run is still running
        self.assertEqual(self.lease(dep)["holder"]["kind"], "campaign")

    def test_a77_destroy_adopts_and_never_acquires(self):
        """The handoff to destroy is an adoption of the same lease (owner ID and generation), not a
        new acquisition that another holder could race."""
        dep, _prefix, _ = self.deployed()
        generation = self.lease(dep)["generation"]
        _code, rec, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "failure")
        self.assertTrue(rec["lease"]["adopted"])
        after = self.lease(dep)
        self.assertEqual(after["generation"], generation)
        self.assertFalse([h["event"] for h in after["history"] if h["event"].startswith(("takeover", "acquired"))
                          and h["kind"] != "campaign"])
        self.assertEqual({h["kind"] for h in after["history"]}, {"campaign"})

    def test_a77_destroy_refuses_a_lease_taken_over(self):
        dep, _prefix, _ = self.deployed()
        key = f"leases/{dep}.json"
        rec = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=key)["Body"].read())
        rec.update(generation=rec["generation"] + 1, holder={**rec["holder"], "kind": "cleanup", "owner_id": "c" * 32})
        self.s3.put_object(Bucket=STATE_BUCKET, Key=key, Body=json.dumps(rec).encode())
        _code, out, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "failure")
        self.assertEqual(out["outcome"], "recovery")
        self.assertIn("not this campaign's any more", out["reason"])

    # A-78: audited-clean only when the independent audit agrees
    def set_status(self, dep, status):
        doc = self.registry()
        next(d for d in doc["deployments"] if d["deployment_id"] == dep)["status"] = status
        self.s3.put_object(Bucket=STATE_BUCKET, Key="registry/deployments.json", Body=json.dumps(doc).encode())

    def test_a78_reconcile_demotes_when_the_audit_did_not_confirm(self):
        dep, _prefix, _ = self.deployed()
        self.set_status(dep, "audited-clean")
        for result in ("failure", "cancelled", ""):
            with self.subTest(audit=result or "none"):
                self.set_status(dep, "audited-clean")
                _code, out, _ = self.stage("reconcile", "--deployment-id", dep, "--audit-result", result)
                self.assertEqual(out["outcome"], "failure")
                entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
                self.assertEqual(entry["status"], "audit-failed")
                self.assertEqual(entry["history"][-1]["from"], "audited-clean")
                self.assertIn("cleanup.yml", out["next"])

    def test_a78_reconcile_leaves_a_confirmed_result_alone(self):
        dep, _prefix, _ = self.deployed()
        self.set_status(dep, "audited-clean")
        _code, out, _ = self.stage("reconcile", "--deployment-id", dep, "--audit-result", "success")
        self.assertEqual(out["outcome"], "success")
        entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
        self.assertEqual((entry["status"], entry.get("history")), ("audited-clean", None))

    def test_a78_report_is_not_clean_after_a_demotion_or_a_disagreement(self):
        d = self.dir / "out"
        for name, rec in (("destroy", {"outcome": "success"}),
                          ("audit", {"outcome": "success", "agreement": "consistent"}),
                          ("reconcile", {"outcome": "failure", "registry": {"status": "audit-failed"}})):
            (d / name).mkdir(parents=True, exist_ok=True)
            (d / name / f"{name}.json").write_text(json.dumps(rec))
        K.main(["report", "--campaign", "C1-smoke", "--dir", str(d)])
        self.assertFalse(json.loads((d / "report" / "report.json").read_text())["clean"])
        (d / "reconcile" / "reconcile.json").unlink()
        (d / "audit" / "audit.json").write_text(json.dumps({"outcome": "success", "agreement": "disagrees"}))
        K.main(["report", "--campaign", "C1-smoke", "--dir", str(d)])
        self.assertFalse(json.loads((d / "report" / "report.json").read_text())["clean"])

    def test_a78_no_new_deployment_while_an_earlier_one_is_not_audited_clean(self):
        dep, _prefix, _ = self.deployed()
        for status, token in (("destroyed", "ef56"), ("audit-failed", "ef57")):
            with self.subTest(status=status):
                self.set_status(dep, status)
                code, rec = self.deploy(token=token)
                self.assertEqual((code, rec["outcome"]), (K.EXIT["refused"], "refused"))
                self.assertIn("not audited clean", rec["reason"])
                self.assertIsNone(self.lease(rec["deployment_id"]), "a refused deploy leaves no lease behind")

    def test_report_is_clean_only_when_destroy_and_audit_agree(self):
        # each condition alone must block a clean report: the audit outcome, the agreement and a
        # demotion by reconcile; the remaining fields stay as in a clean campaign
        good = {"destroy": {"outcome": "success"},
                "audit": {"outcome": "success", "agreement": "consistent"},
                "reconcile": {"outcome": "skipped"}}
        # Evidence Collector: these minimal records are clean but lack the required evidence, so the
        # report never says success for them (clean stays true); the complete case is below
        cases = {"clean": ({}, (1, True)),
                 "destroy failed": ({"destroy": {"outcome": "failure"}}, (1, False)),
                 "audit failed": ({"audit": {"outcome": "failure", "agreement": "consistent"}}, (1, False)),
                 "audit disagrees": ({"audit": {"outcome": "success", "agreement": "disagrees with the destroy job"}},
                                     (1, False)),
                 "demoted": ({"reconcile": {"outcome": "success", "registry": "audit-failed"}}, (1, False))}
        for name, (override, expected) in cases.items():
            with self.subTest(name):
                d = self.dir / "out" / name.replace(" ", "-")
                for stage, record in {"deploy": {"outcome": "success"}, **good, **override}.items():
                    (d / stage).mkdir(parents=True, exist_ok=True)
                    (d / stage / f"{stage}.json").write_text(json.dumps(record))
                code = K.main(["report", "--campaign", "C1-smoke", "--dir", str(d)])
                rep = json.loads((d / "report" / "report.json").read_text())
                self.assertEqual((code, rep["clean"]), expected)
                self.assertFalse(rep["evidence"]["complete"])
                if name == "clean":
                    self.assertIn("evidence is incomplete", rep["reason"])

    def test_report_succeeds_only_with_the_required_evidence(self):
        from tools.evidence import collector
        d = self.dir / "out" / "complete"
        collector.fixture_records(d)
        (d / "report" / "report.json").unlink()
        (d / "reconcile").mkdir()
        (d / "reconcile" / "reconcile.json").write_text(json.dumps({"outcome": "success"}))
        with mock.patch.object(collector, "default_digests", lambda: collector.FIXTURE_DIGESTS), \
                mock.patch.object(collector, "repository_facts", lambda: {
                    "upstream": "v3.9.0 (abcdef0)", "terraform": ">= 1.9", "providers": {"hashicorp/aws": "6.0.0"},
                    "python": "3.12-slim", "dbt": "1.10.0"}):
            code = K.main(["report", "--campaign", "C1-smoke", "--dir", str(d)])
        rep = json.loads((d / "report" / "report.json").read_text())
        self.assertEqual((code, rep["clean"], rep["evidence"]["complete"]), (0, True, True), rep["evidence"])
        pkg = d / "report" / "evidence"
        self.assertEqual(evidence.verify(pkg), [])
        summary = json.loads((pkg / "results" / "summary.json").read_text())
        self.assertNotIn("simulated", {r["classification"] for r in summary["indicators"]})


if __name__ == "__main__":
    unittest.main()


RC5_TODAY = types.MappingProxyType({"cap": 3.48, "alloc": 4.0, "earlier": C1_SO_FAR,
                                     "billed": ((0.41, ("v0.8.0-rc.3", "v0.8.0-rc.4")),)})


class RunBudgetTest(unittest.TestCase):
    """0.8-86: what one execution may spend, from the same basis as the second-execution gate."""

    def budget(self, execution=1, e1=None, billed_usd=None, **kw):
        return K.run_budget(finance_fixture(**{**RC5_TODAY, **kw}), execution, e1=e1, billed_usd=billed_usd)

    def test_today_rc5_first_and_second_execution(self):
        """USD 4.00 less 0.52 booked by rc.1 to rc.4 leaves 3.48; less the 0.30 reserve, 3.18; with E1 = 1.08, 2.10."""
        first = self.budget()
        self.assertEqual((first["run_limit_usd"], first["stop_at_usd"], first["condition"][1]), (3.18, 2.86, True))
        second = self.budget(execution=2, e1=1.08)
        self.assertEqual((second["run_limit_usd"], second["condition"][1]), (2.1, True))

    def test_boundary_one_planned_execution(self):
        """The cap less the reserve: 1.38 leaves exactly 1.08 (admitted), 1.37 leaves 1.07 (refused)."""
        self.assertEqual(self.budget(cap=1.38)["run_limit_usd"], 1.08)
        self.assertTrue(self.budget(cap=1.38)["condition"][1])
        self.assertFalse(self.budget(cap=1.37)["condition"][1])

    def test_the_tightest_limit_wins(self):
        self.assertEqual(self.budget(cap=2.0)["run_limit_usd"], 1.7)  # the candidate's cap
        self.assertEqual(self.budget(cap=9.0)["run_limit_usd"], 3.18)  # the campaign: 4.00 - 0.52 - 0.30
        # the overall budget: USD 50 less the 15 reserve less 33.60 elsewhere and 0.52 here leaves 0.88
        tight = self.budget(cap=9.0, other_campaigns=(33.60,))
        self.assertEqual((tight["run_limit_usd"], tight["condition"][1]), (0.58, False))

    def test_billing_above_lowers_the_budget_billing_below_never_raises_it(self):
        above = self.budget(billed=((0.80, ("v0.8.0-rc.3", "v0.8.0-rc.4")),))  # 0.82 counted
        self.assertEqual(above["run_limit_usd"], 2.88)
        below = self.budget(billed=((0.01, ("v0.8.0-rc.3", "v0.8.0-rc.4")),))  # the booked 0.52 stays
        self.assertEqual(below["run_limit_usd"], 3.18)

    def test_the_first_execution_counts_in_the_second(self):
        self.assertEqual(self.budget(execution=2, e1=2.0)["run_limit_usd"], 1.18)
        self.assertFalse(self.budget(execution=2, e1=2.2)["condition"][1])  # 0.98 left

    def test_insufficient_evidence_refuses(self):
        for name, kw in (("net ledger", {"ledger_basis": "net"}), ("open earlier candidate", {"earlier": (("v0.8.0-rc.4", "authorized", 0.25),)}),
                         ("candidate not authorized", {"status": "retired"}), ("no cap", {"cap": None})):
            with self.subTest(name):
                r = self.budget(**kw)
                self.assertIsNone(r["run_limit_usd"])
                self.assertFalse(r["condition"][1])
        for execution, e1 in ((2, None), (2, float("nan")), (3, 1.0), (0, None)):
            with self.subTest(execution=execution, e1=e1):
                self.assertFalse(self.budget(execution=execution, e1=e1)["condition"][1])
        self.assertFalse(K.run_budget(None, 1)["condition"][1])

    def test_consistent_with_the_second_execution_gate(self):
        """Where the cumulative gate admits a second execution, its run budget covers the next execution."""
        for cap in (1.5, 2.48, 3.0, 3.48):
            for e1 in (0.2, 0.9, 1.08, 1.2, 1.5):
                f = finance_fixture(**{**RC5_TODAY, "cap": cap})
                gate_ok = all(ok for _n, ok, _d in K.cumulative_finance(e1, f)["conditions"])
                b = K.run_budget(f, 2, e1=e1)
                with self.subTest(cap=cap, e1=e1):
                    if gate_ok:
                        self.assertTrue(b["condition"][1])
                        self.assertGreaterEqual(b["run_limit_usd"], max(K.EXECUTION_USD_AT_3H, e1) - 0.005)

    def test_the_guard_uses_the_run_budget(self):
        costs = {"allocation_usd": 4.0, "hourly_usd": 0.36, "window_hours": 6, "estimate_usd": 2.16}
        self.assertEqual(K.cost_guard(costs, AT, AT + dt.timedelta(hours=5), limit_usd=2.1)["state"], "ok")  # 1.80
        self.assertEqual(K.cost_guard(costs, AT, AT + dt.timedelta(hours=5.3), limit_usd=2.1)["state"], "stop")  # 1.91
        self.assertEqual(K.cost_guard(costs, AT, AT + dt.timedelta(hours=5.3))["state"], "ok")  # the allocation alone
        for text, want in (("2.10", 2.1), ("1.08", 1.08), ("1.07", None), ("", None), (None, None), ("nan", None),
                           ("inf", None), ("-1", None), ("abc", None)):
            with self.subTest(text=text):
                self.assertEqual(K.parse_run_limit(text), want)


class CumulativeFinanceTest(unittest.TestCase):
    """0.8-74 (D-102): the second execution counts every earlier attempt against every limit."""

    def run_gate(self, e1=1.08, e1_billed=None, **kw):
        r = K.cumulative_finance(e1, finance_fixture(**kw), e1_billed)
        return r, [name for name, ok, _ in r.pop("conditions") if not ok]

    def test_today_c1_passes_under_both_caps_at_the_planned_hours(self):
        """rc.1 to rc.4 booked USD 0.52; billed 0.41 for rc.3 and rc.4 together (billing 2026-12-21)."""
        for alloc, cap in ((3.0, 2.48), (4.0, 3.48)):
            with self.subTest(alloc=alloc):
                r, bad = self.run_gate(cap=cap, alloc=alloc, earlier=C1_SO_FAR,
                                       billed=((0.41, ("v0.8.0-rc.3", "v0.8.0-rc.4")),))
                self.assertEqual(bad, [])
                self.assertEqual((r["prior_usd"], r["campaign_total_usd"]), (0.52, 2.98))

    def test_a_costlier_first_execution_passes_only_under_the_higher_cap(self):
        """E1 = 1.12 (3.4 h): 0.52 + 1.12 + 1.12 + 0.30 = 3.06."""
        _, bad3 = self.run_gate(e1=1.12, cap=2.48, earlier=C1_SO_FAR)
        self.assertIn("cumulative spend within the campaign allocation", bad3)
        _, bad4 = self.run_gate(e1=1.12, cap=3.48, alloc=4.0, earlier=C1_SO_FAR)
        self.assertEqual(bad4, [])

    def test_boundary_equal_passes_one_cent_over_refuses(self):
        at = (("v0.8.0-rc.1", "retired", 0.54),)  # 0.54 + 1.08 + 1.08 + 0.30 = 3.00
        self.assertEqual(self.run_gate(earlier=at)[1], [])
        over = (("v0.8.0-rc.1", "retired", 0.55),)
        self.assertEqual(self.run_gate(earlier=over)[1], ["cumulative spend within the campaign allocation"])

    def test_billing_above_the_booked_figures_raises_the_count(self):
        r, _ = self.run_gate(cap=3.48, alloc=4.0, earlier=C1_SO_FAR, billed=((0.80, ("v0.8.0-rc.3", "v0.8.0-rc.4")),))
        self.assertEqual(r["prior_usd"], 0.82)

    def test_billing_below_the_booked_figures_never_lowers_the_count(self):
        r, _ = self.run_gate(earlier=C1_SO_FAR, billed=((0.0, ("v0.8.0-rc.3", "v0.8.0-rc.4")),))
        self.assertEqual(r["prior_usd"], 0.52)

    def test_insufficient_evidence_refuses(self):
        cases = {
            "earlier candidate still open": {"earlier": (("v0.8.0-rc.4", "authorized", 0),)},
            "recorded spend missing": {"earlier": (("v0.8.0-rc.4", "retired", None),)},
            "net ledger": {"ledger_basis": "net"},
            "negative billing": {"earlier": C1_SO_FAR, "billed": ((-0.1, ("v0.8.0-rc.4",)),)},
            "billing covers no earlier candidate": {"billed": ((0.1, ("v0.8.0-rc.99",)),)},
            "billing covers a candidate twice": {"earlier": C1_SO_FAR, "billed": ((0.3, ("v0.8.0-rc.3",)), (0.3, ("v0.8.0-rc.3",)))},
            "allocations off the total": {"allocations": {"smoke_test": 3, "contingency": 15, "total": 50}},
            "candidate not authorized": {"status": "retired"},
        }
        for name, kw in cases.items():
            with self.subTest(name):
                r, bad = self.run_gate(**kw)
                self.assertIn("financial evidence complete", bad)
                self.assertIsNone(r["campaign_total_usd"])
                self.assertEqual(len(bad), 4, "every limit refuses when it cannot be computed")
        r, bad = self.run_gate(e1_billed=-0.5)
        self.assertIn("financial evidence complete", bad)

    def test_missing_files_refuse(self):
        f = finance_fixture()
        for key in ("gates", "model", "ledger"):
            with self.subTest(key):
                r = K.cumulative_finance(1.08, {**f, key: None})
                self.assertFalse(r["conditions"][0][1])
        self.assertFalse(K.cumulative_finance(1.08, None)["conditions"][0][1])
        self.assertFalse(K.cumulative_finance(None, f)["conditions"][1][1])  # no E1: nothing computed

    def test_the_candidate_cap_and_the_global_reserve(self):
        _, bad = self.run_gate(cap=2.40)  # 1.08 + 1.08 + 0.30 = 2.46
        self.assertEqual(bad, ["within the candidate's cap"])
        _, bad = self.run_gate(other_campaigns=(32.0,), operations=(0.10,))  # 32.10 + 2.46 = 34.56 <= 35
        self.assertEqual(bad, [])
        _, bad = self.run_gate(other_campaigns=(32.5,), operations=(0.10,))  # 35.06 > 35
        self.assertEqual(bad, ["overall budget outside the reserve"])

    def test_the_preflight_reads_the_repository_evidence(self):
        f = K.load_finance("v0.8.0-rc.4", "C1-smoke")
        self.assertIsInstance(f["gates"], dict)
        self.assertIsInstance(f["model"], dict)

