"""The campaign controller (tools/lifecycle/campaign.py, D-80, document 22) offline.

Pure functions and the Terraform supervisor run with the standard library. The stages run
against moto in process, with a fake `terraform` program, never against AWS: no test provisions
an AWS resource. Skipped without moto (the `adapters` CI job installs it).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import lease as L

from tools.lifecycle import campaign as K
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

# A fake terraform: init and show succeed; plan writes the plan given in FAKE_PLAN; apply and
# destroy follow FAKE_APPLY / FAKE_DESTROY (ok, fail, hang, hang-ignore-int). Every call is logged.
FAKE_TF = r'''#!/usr/bin/env python3
import json, os, signal, sys, time
args = [a for a in sys.argv[1:] if not a.startswith("-chdir=")]
with open(os.environ["FAKE_TF_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")
cmd = args[0]
if cmd == "plan":
    out = next(a.split("=", 1)[1] for a in args if a.startswith("-out="))
    open(out, "w").write(open(os.environ["FAKE_PLAN"]).read())
elif cmd == "show":
    print(open(args[-1]).read())
elif cmd in ("apply", "destroy"):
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

class PureTest(unittest.TestCase):
    def test_deployment_id_fits_every_constraint(self):
        dep, exp = K.new_deployment_id("smoke", AT, "ab12")
        self.assertEqual((dep, exp), ("smoke-12111540-ab12", "12111540-ab12"))
        self.assertTrue(K.EXPERIMENT_ID.match(exp) and K.CONTEXT_DEPLOYMENT_ID.match(dep))
        self.assertLessEqual(len(K.name_prefix("smoke", exp) + "-ev-"), 37)  # bucket_prefix limit
        ids = {K.new_deployment_id("smoke", AT)[0] for _ in range(50)}
        self.assertGreater(len(ids), 40)  # random suffix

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
        self.assertEqual(costs["allocation_usd"], 3.0)
        self.assertEqual(costs["window_hours"], 6.0)
        self.assertLessEqual(costs["estimate_usd"], 3.0)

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

    def tearDown(self):
        self.costs.stop()
        self.m.stop()
        self.tmp.cleanup()
        for k in ("FAKE_TF_LOG", "FAKE_APPLY", "FAKE_DESTROY", "FAKE_PLAN", "PDR_ROLE_ARN", "GITHUB_RUN_ID"):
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

    def deploy(self, plan=None, token="ab12"):
        dep = self.dep(token)
        prefix = f"pdr-{dep}"
        p = self.dir / "plan.json"
        p.write_text(json.dumps(plan or plan_doc(dep, prefix)))
        os.environ["FAKE_PLAN"] = str(p)
        code, rec, _ = self.stage("deploy", "--release", "v0.8.0", "--images", str(self.images), "--token", token,
                                  clock=self.clock)
        return code, rec

    # deploy
    def test_deploy_registers_leases_and_applies_the_checked_plan(self):
        code, rec = self.deploy()
        dep = rec["deployment_id"]
        self.assertEqual((code, rec["outcome"]), (0, "success"), rec.get("reason"))
        self.assertEqual(self.tf_calls(), ["init", "plan", "show", "apply"])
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

    def test_deploy_refuses_while_another_deployment_is_active(self):
        self.s3.put_object(Bucket=STATE_BUCKET, Key="registry/deployments.json", Body=json.dumps({"deployments": [
            {"project": "payer-data-readiness", "deployment_id": "other-01", "region": REGION,
             "name_prefix": "pdr-smoke-other", "expires_at": "2099-01-01T00:00:00Z", "status": "active"}]}).encode())
        _code, rec = self.deploy()
        self.assertEqual(rec["outcome"], "refused")
        self.assertEqual(self.tf_calls(), [])
        self.assertEqual(len(self.registry()["deployments"]), 1)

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

    # destroy and audit
    def deployed(self, token="cd34"):
        from pdr_lifecycle import fake
        _code, rec = self.deploy(token=token)
        dep, prefix = rec["deployment_id"], rec["name_prefix"]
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

    def test_failed_export_keeps_the_evidence_bucket_and_the_deployment_unclean(self):
        dep, prefix, _ids = self.deployed()
        _code, rec, _ = self.stage("destroy", "--deployment-id", dep, "--export-result", "failure")
        self.assertEqual(rec["outcome"], "failure")
        buckets = {b["Name"] for b in self.s3.list_buckets()["Buckets"]}
        self.assertIn(f"{prefix}-evidence", buckets)
        entry = next(d for d in self.registry()["deployments"] if d["deployment_id"] == dep)
        self.assertEqual(entry["status"], "destroyed")
        _code, audit, _ = self.stage("audit", "--deployment-id", dep)
        self.assertEqual(audit["outcome"], "failure")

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
                                 .list_state_machines()["stateMachines"] if m["name"].endswith("lakehouse-full-refresh")))
        _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET)
        self.assertEqual(out["outcome"], "refused")
        self.assertIn("lakehouse-full-refresh", out["reason"])

    def test_smoke_cancelled_stops_its_execution(self):
        dep, _prefix, _ = self.deployed()
        with mock.patch.object(K, "wait_execution", side_effect=K.Recovery("cancelled before the execution finished")):
            _code, out, _ = self.stage("smoke", "--deployment-id", dep, "--state-bucket", STATE_BUCKET)
        self.assertEqual(out["outcome"], "recovery")
        self.assertEqual([a["action"] for a in out["actions"]], ["StopExecution"])

    def test_report_is_clean_only_when_destroy_and_audit_agree(self):
        d = self.dir / "out"
        for stage, outcome in (("deploy", "success"), ("destroy", "success"), ("audit", "failure")):
            (d / stage).mkdir(parents=True, exist_ok=True)
            (d / stage / f"{stage}.json").write_text(json.dumps({"outcome": outcome}))
        code = K.main(["report", "--campaign", "C1-smoke", "--dir", str(d)])
        rep = json.loads((d / "report" / "report.json").read_text())
        self.assertEqual((code, rep["clean"]), (1, False))


if __name__ == "__main__":
    unittest.main()
