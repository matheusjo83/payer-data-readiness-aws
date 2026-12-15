"""Emergency cleanup (0.8-04, document 19 section 6, D-76 to D-78) against moto in process, never AWS.

Every negative test also asserts that foreign and protected resources were not written to.
Skipped without moto (the `adapters` CI job installs it). Pure functions (inputs, identity, lock
rule, verdicts) are tested without moto.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_lifecycle import cleanup as C
from pdr_lifecycle import lease as L

try:
    import boto3
    from moto import mock_aws
except ImportError:  # pragma: no cover
    mock_aws = None
try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

ACCOUNT = "1" * 12  # moto account set by MOTO_ACCOUNT_ID: the documented placeholder
REGION = "us-east-1"
DEP = "c1smoke01"
PREFIX = f"pdr-sim-{DEP}"
STATE_BUCKET = "pdr-tfstate-sim"
NOW = dt.datetime.now(dt.UTC).replace(microsecond=0)
EXPIRES = NOW + dt.timedelta(hours=6)
ROLE_ARN = "arn:aws:iam::111111111111:role/pdr/pdr-github-cleanup"
WRITE = re.compile(r"^(create|delete|put|stop|terminate|deregister|release|revoke|detach|disassociate|modify|update|"
                   r"tag|untag|run|start|register|batch_delete|schedule|allocate|associate|attach|authorize)")


# --- pure functions ---------------------------------------------------------------------------------

class GuardTest(unittest.TestCase):
    def test_inputs(self):
        self.assertEqual(C.check_inputs(DEP, "plan", "", "keep", ""), [])
        self.assertEqual(C.check_inputs(DEP, "execute", DEP, "keep", ""), [])
        for bad in (("Bad_ID", "plan", "", "keep", ""), ("ab", "plan", "", "keep", ""),
                    (DEP, "execute", "other", "keep", ""), (DEP, "destroy", "", "keep", ""),
                    (DEP, "plan", "", "delete-all", ""), (DEP, "execute", DEP, "delete-verified", "")):
            self.assertTrue(C.check_inputs(*bad), bad)

    def test_identity(self):
        ok = {"Account": ACCOUNT, "Arn": "arn:aws:sts::111111111111:assumed-role/pdr-github-cleanup/pdr-1"}
        self.assertEqual(C.check_identity(ok, ACCOUNT), [])
        self.assertTrue(C.check_identity({**ok, "Arn": ok["Arn"].replace("cleanup", "deploy")}, ACCOUNT))
        self.assertTrue(C.check_identity(ok, "2" * 12))
        self.assertTrue(C.check_identity({**ok, "Arn": "arn:aws:iam::111111111111:user/someone"}, ACCOUNT))
        msgs = " ".join(C.check_identity(ok, "2" * 12))
        self.assertNotIn(ACCOUNT, msgs)

    def test_registry_entry(self):
        good = {"project": "payer-data-readiness", "deployment_id": DEP, "region": REGION, "name_prefix": PREFIX,
                "expires_at": EXPIRES.isoformat()}
        self.assertEqual(C.registry_entry({"deployments": [good]}, DEP).name_prefix, PREFIX)
        for bad in ({**good, "region": "us-west-2"}, {**good, "project": "x"}, {**good, "name_prefix": "pdr-github-x"},
                    {**good, "name_prefix": "other"}, {**good, "expires_at": "soon"}):
            with self.assertRaises(C.Refused):
                C.registry_entry({"deployments": [bad]}, DEP)
        with self.assertRaises(C.Refused):
            C.registry_entry({"deployments": [good, good]}, DEP)
        with self.assertRaises(C.Refused):
            C.registry_entry({"deployments": []}, DEP)

    def test_force_unlock_needs_every_condition(self):
        old = {"ID": "abc", "Created": (NOW - dt.timedelta(hours=2)).isoformat(), "ETag": '"1"'}
        self.assertTrue(C.may_force_unlock(True, [], old, dict(old), NOW)[0])
        young = {**old, "Created": (NOW - dt.timedelta(minutes=59)).isoformat()}
        for args in ((False, [], old, dict(old)), (True, [{"run_id": 1}], old, dict(old)),
                     (True, [], old, {**old, "ETag": '"2"'}), (True, [], young, dict(young)),
                     (True, [], None, None), (True, [None], old, dict(old))):
            ok, why = C.may_force_unlock(*args, NOW)
            self.assertFalse(ok, args)
            self.assertTrue(why)

    def test_registry_status_never_moves_backwards(self):
        """Found by the mutation run (registry-status-moves-backwards): a late verify of an older
        run never turns audited-clean back into destroyed."""
        class S3:
            def __init__(self, status):
                self.doc = {"deployments": [{"deployment_id": DEP, "status": status, "other": "kept"},
                                            {"deployment_id": "x", "status": "active"}]}
                self.etag, self.puts = '"1"', 0

            def get_object(self, Bucket, Key):
                return {"ETag": self.etag, "Body": io.BytesIO(json.dumps(self.doc).encode())}

            def put_object(self, Bucket, Key, Body, IfMatch, ContentType):
                assert IfMatch == self.etag
                self.doc, self.etag, self.puts = json.loads(Body), f'"{int(self.etag[1:-1]) + 1}"', self.puts + 1

        s3 = S3("audited-clean")
        self.assertEqual(C.update_registry(s3, "b", DEP, "destroyed"), "unchanged")
        self.assertEqual((s3.doc["deployments"][0]["status"], s3.puts), ("audited-clean", 0))
        s3 = S3("active")
        self.assertEqual(C.update_registry(s3, "b", DEP, "destroyed"), "updated")
        history = s3.doc["deployments"][0].pop("history")
        self.assertEqual(s3.doc["deployments"], [{"deployment_id": DEP, "status": "destroyed", "other": "kept"},
                                                 {"deployment_id": "x", "status": "active"}])
        self.assertEqual([(h["from"], h["to"]) for h in history], [("active", "destroyed")])

    def registry_s3(self, status):
        test = self

        class S3:
            def __init__(self):
                self.doc = {"deployments": [{"deployment_id": DEP, "status": status, "other": "kept"}]}
                self.etag, self.puts = '"1"', 0

            def get_object(self, Bucket, Key):
                return {"ETag": self.etag, "Body": io.BytesIO(json.dumps(self.doc).encode())}

            def put_object(self, Bucket, Key, Body, IfMatch, ContentType):
                test.assertEqual(IfMatch, self.etag)
                self.doc, self.etag, self.puts = json.loads(Body), f'"{int(self.etag[1:-1]) + 1}"', self.puts + 1
        return S3()

    def test_a78_audit_failure_demotes_audited_clean_and_keeps_the_history(self):
        """A-78: the independent audit found a residual or could not conclude. The entry stops
        being audited-clean; the earlier states stay in its history; the cleanup can take it on."""
        s3 = self.registry_s3("destroyed")
        C.update_registry(s3, "b", DEP, "audited-clean", by="destroy")
        self.assertEqual(C.update_registry(s3, "b", DEP, C.AUDIT_FAILED, by="reconcile", reason="audit: failure"),
                         "updated")
        e = s3.doc["deployments"][0]
        self.assertEqual(e["status"], "audit-failed")
        self.assertEqual([(h["from"], h["to"], h["by"]) for h in e["history"]],
                         [("destroyed", "audited-clean", "destroy"), ("audited-clean", "audit-failed", "reconcile")])
        self.assertEqual(e["history"][1]["reason"], "audit: failure")
        self.assertEqual(e["other"], "kept")
        # the emergency cleanup's verify may move it on again, never the other way round
        self.assertEqual(C.update_registry(s3, "b", DEP, "audited-clean", by="cleanup verify"), "updated")
        self.assertEqual(len(s3.doc["deployments"][0]["history"]), 3)

    def test_a78_only_audited_clean_is_demoted(self):
        for status in ("active", "destroyed", "audit-failed"):
            with self.subTest(status=status):
                s3 = self.registry_s3(status)
                self.assertEqual(C.update_registry(s3, "b", DEP, C.AUDIT_FAILED), "unchanged")
                self.assertEqual(s3.puts, 0)

    def test_unknown_status_is_refused(self):
        with self.assertRaises(C.Refused):
            C.update_registry(self.registry_s3("active"), "b", DEP, "clean")

    def test_verdicts(self):
        clean = {"residual": [], "listing_errors": {}}
        self.assertEqual(C.verdict(False, False, False, clean, {}), "clean")
        self.assertEqual(C.verdict(False, False, False, {**clean, "listing_errors": {"ec2": "x"}}, {}), "incomplete")
        self.assertEqual(C.verdict(False, False, False, None, {}), "incomplete")
        self.assertEqual(C.verdict(False, False, False, {**clean, "residual": [1]}, {}), "residual")
        self.assertEqual(C.verdict(False, False, False, clean, {"k": "e"}), "residual")
        self.assertEqual(C.verdict(True, True, True, clean, {}), "refused")
        self.assertEqual(C.verdict(False, True, True, clean, {}), "inconsistent")
        self.assertEqual(C.verdict(False, False, True, clean, {}), "locked")
        self.assertEqual({C.EXIT[v] for v in ("clean", "residual", "incomplete", "refused", "inconsistent", "locked")},
                         {0, 1, 2, 3, 4})

    def test_task_definition_rules_f1(self):
        entry = C.Entry(DEP, REGION, PREFIX, EXPIRES, "active")
        arn = f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/{PREFIX}-pipeline:3"
        tags = [{"key": "pdr:project", "value": "payer-data-readiness"}, {"key": "pdr:deployment-id", "value": DEP}]
        td = {"taskDefinition": {"taskDefinitionArn": arn, "family": f"{PREFIX}-pipeline", "revision": 3}, "tags": tags}
        item = C.StateItem("task-definition", arn, "module.ecs.aws_ecs_task_definition.pipeline")
        self.assertIsNone(C._task_definition_problem(item, entry, ACCOUNT, lambda a: td))
        cases = {
            "family without revision": C.StateItem("task-definition", arn.rsplit(":", 1)[0], "x"),
            "other account": C.StateItem("task-definition", arn.replace(ACCOUNT, "2" * 12), "x"),
            "other region": C.StateItem("task-definition", arn.replace(REGION, "us-west-2"), "x"),
            "other family": C.StateItem("task-definition", arn.replace(PREFIX, "pdr-sim-other"), "x"),
            "wildcard": C.StateItem("task-definition", arn.replace(":3", ":*"), "x"),
        }
        for name, bad in cases.items():
            self.assertIsNotNone(C._task_definition_problem(bad, entry, ACCOUNT, lambda a: td), name)
        other_dep = {**td, "tags": [tags[0], {"key": "pdr:deployment-id", "value": "someone"}]}
        self.assertIn("not tagged", C._task_definition_problem(item, entry, ACCOUNT, lambda a: other_dep))
        # Found by tools/checks/lease_mutations.py: each ARN check must hold even when ECS returns a
        # task definition that matches the ARN and carries this deployment's tags.
        for name, bad_arn in (("other account", arn.replace(ACCOUNT, "2" * 12)),
                              ("foreign family", arn.replace(f"{PREFIX}-pipeline", "pdr-sim-other-pipeline"))):
            m = C.TD_ARN.match(bad_arn)
            mirror = {"taskDefinition": {"taskDefinitionArn": bad_arn, "family": m["family"],
                                         "revision": int(m["revision"])}, "tags": tags}
            self.assertIsNotNone(C._task_definition_problem(C.StateItem("task-definition", bad_arn, "x"), entry,
                                                            ACCOUNT, lambda a, d=mirror: d), name)
        other_rev = {**td, "taskDefinition": {**td["taskDefinition"], "revision": 4}}
        self.assertIn("does not match", C._task_definition_problem(item, entry, ACCOUNT, lambda a: other_rev))
        self.assertEqual(C._task_definition_problem(item, entry, ACCOUNT, lambda a: None), "gone")


# --- the fake cloud -----------------------------------------------------------------------------------

    def test_persistent_image_registry_is_protected(self):
        """A-81: pdr-images is protected by name even if its permanent tag were lost, and by the tag."""
        from pdr_lifecycle import inventory as I
        campaign = {"pdr:project": "payer-data-readiness", "pdr:deployment-id": DEP}
        untagged = I.Resource("ecr", "repository", "pdr-images/pipeline", dict(campaign))
        self.assertIsNotNone(C.protected_reason(untagged, STATE_BUCKET, set()))
        tagged = I.Resource("ecr", "repository", "other/pipeline", {**campaign, "pdr:lifecycle": "permanent"})
        self.assertIsNotNone(C.protected_reason(tagged, STATE_BUCKET, set()))
        own = I.Resource("ecr", "repository", f"{PREFIX}/pipeline", dict(campaign))
        self.assertIsNone(C.protected_reason(own, STATE_BUCKET, set()))


class RecordingSession:
    """boto3 session whose clients record every call; `identity` replaces STS; `hooks` run before a
    named call (fault injection)."""

    def __init__(self, identity=None, hooks=None):
        self.base = boto3.Session(region_name=REGION)
        self.calls: list[tuple[str, str, dict]] = []
        self.identity = identity or {"Account": ACCOUNT, "UserId": "AROAEXAMPLE:pdr-1",
                                     "Arn": "arn:aws:sts::111111111111:assumed-role/pdr-github-cleanup/pdr-1"}
        self.hooks = hooks or {}

    def client(self, name, **kw):
        if name == "sts":
            ident = self.identity

            class STS:
                def get_caller_identity(self_inner):
                    return dict(ident)
            return STS()
        real = self.base.client(name, **{"region_name": REGION, **kw})
        session = self

        class Proxy:
            def __getattr__(self_inner, op):
                attr = getattr(real, op)
                if not callable(attr) or op in ("get_paginator", "can_paginate", "exceptions", "meta"):
                    if op == "get_paginator":
                        def pag(name_):
                            session.calls.append((name, name_, {}))
                            hook = session.hooks.get((name, f"paginate:{name_}"))
                            if hook:
                                hook(real, {})
                            return real.get_paginator(name_)
                        return pag
                    return attr

                def call(*a, **k):
                    session.calls.append((name, op, k))
                    hook = session.hooks.get((name, op))
                    if hook:
                        hook(real, k)
                    return attr(*a, **k)
                return call
        return Proxy()

    def writes(self, exclude_keys=("leases/",)):
        out = []
        for svc, op, k in self.calls:
            if WRITE.match(op):
                if svc == "s3" and op == "put_object" and str(k.get("Key", "")).startswith(exclude_keys):
                    continue
                out.append((svc, op, k))
        return out


class FakeGitHub:
    def __init__(self, in_progress=None, terminal=True):
        self.in_progress, self.terminal = in_progress if in_progress is not None else [], terminal

    def runs_in_progress(self, exclude_run):
        return self.in_progress

    def run_terminal(self, run_id):
        return self.terminal


def state_doc(ids: dict, extra: list | None = None) -> str:
    tags = {"pdr:project": "payer-data-readiness", "pdr:deployment-id": DEP}

    def res(t, name, attrs_list):
        return {"mode": "managed", "type": t, "name": name, "instances": [{"attributes": {**a, "tags_all": tags}}
                                                                          for a in attrs_list]}
    td = f"arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/{PREFIX}-pipeline:1"
    resources = [
        res("aws_vpc", "this", [{"id": ids["vpc"]}]),
        res("aws_subnet", "private", [{"id": s} for s in ids["subnets"]]),
        res("aws_security_group", "tasks", [{"id": ids["security_group"]}]),
        res("aws_vpc_endpoint", "interface", [{"id": e} for e in ids["endpoints"]]),
        res("aws_db_subnet_group", "this", [{"id": f"{PREFIX}-db", "name": f"{PREFIX}-db"}]),
        res("aws_db_instance", "legacy", [{"id": "db-x", "identifier": ids["db"]}]),
        res("aws_s3_bucket", "this", [{"id": b, "bucket": b} for b in ids["buckets"]]),
        res("aws_cloudwatch_log_group", "this", [{"id": g, "name": g} for g in ids["log_groups"]]),
        res("aws_secretsmanager_secret", "dsn", [{"id": "x", "name": f"{PREFIX}/legacy-dsn"}]),
        res("aws_ecs_cluster", "this", [{"id": ids["cluster"], "arn": ids["cluster"]}]),
        res("aws_ecs_task_definition", "pipeline", [{"id": f"{PREFIX}-pipeline", "arn": td}]),
        res("aws_sfn_state_machine", "m", [{"id": a, "arn": a, "name": a.rsplit(":", 1)[-1]} for a in ids["state_machines"]]),
        res("aws_default_security_group", "locked", [{"id": "sg-default"}]),  # never a cleanup target
    ] + (extra or [])
    return json.dumps({"version": 4, "terraform_version": "1.17.3", "resources": resources})


@unittest.skipIf(mock_aws is None, "moto not installed (adapters job)")
class CleanupTest(unittest.TestCase):
    def setUp(self):
        os.environ.update({k: "testing" for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")})
        os.environ.update(AWS_DEFAULT_REGION=REGION,
                          MOTO_ACCOUNT_ID=ACCOUNT, PDR_FAKE_CLOUD="moto-in-process", PDR_ROLE_ARN=ROLE_ARN)
        for v in ("AWS_PROFILE", "GITHUB_RUN_ID", "PDR_EVIDENCE_SUMS_FILE"):
            os.environ.pop(v, None)
        self.m = mock_aws()
        self.m.start()
        from pdr_lifecycle import fake
        self.fake = fake
        s = boto3.Session(region_name=REGION)
        self.s3 = s.client("s3")
        self.s3.create_bucket(Bucket=STATE_BUCKET)
        self.s3.put_bucket_versioning(Bucket=STATE_BUCKET, VersioningConfiguration={"Status": "Enabled"})
        self.registry([{"project": "payer-data-readiness", "deployment_id": DEP, "region": REGION,
                        "name_prefix": PREFIX, "expires_at": EXPIRES.isoformat().replace("+00:00", "Z"),
                        "status": "active"},
                       {"project": "payer-data-readiness", "deployment_id": "other01", "region": REGION,
                        "name_prefix": "pdr-sim-other", "expires_at": EXPIRES.isoformat(), "status": "active",
                        "note": "an entry this code does not interpret"}])
        self.foreign = fake.plant_foreign(s, REGION, "other01", NOW - dt.timedelta(hours=1))
        self.ids = fake.deploy(s, REGION, DEP, PREFIX, EXPIRES, tasks=1)
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.m.stop()
        self.tmp.cleanup()

    # helpers
    def registry(self, entries):
        self.s3.put_object(Bucket=STATE_BUCKET, Key=C.REGISTRY_KEY, Body=json.dumps({"deployments": entries}).encode())

    def reg_entry(self, dep=DEP):
        doc = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=C.REGISTRY_KEY)["Body"].read())
        return next(d for d in doc["deployments"] if d["deployment_id"] == dep), doc

    def put_state(self, text=None):
        self.s3.put_object(Bucket=STATE_BUCKET, Key=f"campaigns/{DEP}.tfstate", Body=(text or state_doc(self.ids)).encode())

    def cli(self, stage, *extra, session=None, github=None, **kw):
        from tools.lifecycle import cleanup as cli
        session = session or RecordingSession()
        argv = [stage, "--deployment-id", DEP, "--out", str(self.out / stage), *extra]
        code = cli.main(argv, session=session, github=github or FakeGitHub(), sleep=lambda s: None, **kw)
        return code, session

    def report(self, stage, name=None):
        return json.loads((self.out / stage / (name or f"{stage}.json")).read_text())

    def plan(self, **kw):
        code, sess = self.cli("plan", **kw)
        return code, sess

    def execute(self, *extra, **kw):
        return self.cli("execute", "--confirm", DEP, "--plan", str(self.out / "plan" / "plan.json"), *extra, **kw)

    def verify(self, **kw):
        return self.cli("verify", "--execute", str(self.out / "execute" / "execute.json"),
                        "--ownership", str(self.out / "execute" / "ownership.json"), **kw)

    def foreign_intact(self):
        s = boto3.Session(region_name=REGION)
        dbs = {d["DBInstanceIdentifier"] for d in s.client("rds").describe_db_instances()["DBInstances"]}
        buckets = {b["Name"] for b in s.client("s3").list_buckets()["Buckets"]}
        nat = s.client("ec2").describe_nat_gateways(NatGatewayIds=[self.foreign["nat_gateway"]])["NatGateways"][0]
        return ({"foreign-db", "pdr-sim-other-legacy"} <= dbs and STATE_BUCKET in buckets and
                {"foreign-untagged-bucket", "foreign-project-bucket", "pdr-sim-other-inputs"} <= buckets and
                nat["State"] != "deleted")

    def lease(self):
        return L.read(L.S3Store(self.s3, STATE_BUCKET), DEP)

    # --- positive ---------------------------------------------------------------------------------
    def test_01_plan_makes_no_write(self):
        self.put_state()
        code, sess = self.plan()
        self.assertEqual(code, 0, self.report("plan", "plan-report.json"))
        self.assertEqual(sess.writes(exclude_keys=()), [])
        plan = json.loads((self.out / "plan/plan.json").read_text())
        self.assertIn(f"rds:db-instance:{PREFIX}-legacy", plan["eligible"])
        self.assertIn(f"ecs:task-definition:arn:aws:ecs:{REGION}:{ACCOUNT}:task-definition/{PREFIX}-pipeline:1",
                      plan["eligible"])
        self.assertIsNone(self.lease())

    def test_02_execute_then_verify_is_clean_and_releases_the_lease(self):
        self.put_state()
        self.plan()
        code, _ = self.execute()
        self.assertEqual(code, 0, self.report("execute"))
        self.assertEqual(self.lease()["status"], "held")
        code, _ = self.verify()
        rep = self.report("verify")
        self.assertEqual(code, 0, rep)
        self.assertEqual(rep["verdict"], "clean")
        self.assertEqual(self.reg_entry()[0]["status"], "audited-clean")
        self.assertEqual(self.reg_entry("other01")[0]["note"], "an entry this code does not interpret")
        self.assertEqual(self.lease()["status"], "released")
        self.assertTrue(self.foreign_intact())
        ecs = boto3.client("ecs", region_name=REGION)
        try:  # AWS keeps it as DELETE_IN_PROGRESS for a while; moto removes it at once
            status = ecs.describe_task_definition(taskDefinition=f"{PREFIX}-pipeline:1")["taskDefinition"]["status"]
        except ecs.exceptions.ClientException:
            status = "gone"
        self.assertIn(status, ("INACTIVE", "DELETE_IN_PROGRESS", "gone"))
        # the evidence bucket is kept by default (A-67), but an empty one holds nothing to keep (ADR 0015 S-1)
        buckets = {b["Name"] for b in boto3.client("s3").list_buckets()["Buckets"]}
        self.assertNotIn(f"{PREFIX}-evidence", buckets)
        self.assertEqual(self.report("execute")["evidence_retention"]["decision"], "not retained")
        self.assertNotIn(f"{PREFIX}-inputs", buckets)

    def test_03_second_execute_deletes_nothing(self):
        self.put_state()
        self.plan()
        self.execute()
        self.verify()
        self.plan()
        code, sess = self.execute()
        self.assertEqual(code, 0, self.report("execute"))
        deletes = [w for w in sess.writes() if not (w[0] == "s3" and w[1] == "put_object")]
        self.assertEqual(deletes, [])

    def keyed(self):
        from unittest import mock
        return mock.patch.dict(os.environ, {"PDR_PLAN_SALT": "ab" * 32})

    def execute_keyed(self, **kw):
        return self.cli("execute", "--confirm", DEP, "--plan", str(self.out / "plan" / "handoff.json"), **kw)

    def test_03a_keyed_handoff_as_in_cleanup_yml(self):
        """The path `cleanup.yml` takes (salt as a job output, only the keyed handoff passed on).
        `allowed_keys` iterated the Assessment itself and raised TypeError on any non-empty plan."""
        self.put_state()
        with self.keyed():
            self.plan()
            code, _ = self.execute_keyed()
        self.assertEqual(code, 0, self.report("execute"))
        code, _ = self.verify()
        self.assertEqual((code, self.report("verify")["verdict"]), (0, "clean"), self.report("verify"))
        self.assertEqual(self.reg_entry()[0]["status"], "audited-clean")
        self.assertTrue(self.foreign_intact())

    def test_03b_keyed_empty_plan_is_executed_not_refused(self):
        """Run 49171278579: an empty plan (a deployment that created nothing) was refused as
        "cannot be checked without its salt"."""
        self.put_state()
        with self.keyed():
            self.plan()
            self.execute_keyed()
        self.verify()
        # The empty evidence bucket was not kept (ADR 0015 S-1), so nothing of the deployment is left.
        self.assertNotIn(f"{PREFIX}-evidence", {b["Name"] for b in boto3.client("s3", region_name=REGION).list_buckets()["Buckets"]})
        with self.keyed():
            code, _ = self.plan()
            self.assertEqual(json.loads((self.out / "plan/handoff.json").read_text())["hashes"], [])
            code, sess = self.execute_keyed()
        self.assertEqual(code, 0, self.report("execute"))
        self.assertEqual(self.report("execute")["inconsistencies"], [])
        deletes = [w for w in sess.writes() if not (w[0] == "s3" and w[1] == "put_object")]
        self.assertEqual(deletes, [])

    def test_04_without_state_registry_tags_and_names_together(self):
        code, _ = self.plan()
        self.assertEqual(code, 0, self.report("plan", "plan-report.json"))
        plan = json.loads((self.out / "plan/plan.json").read_text())
        self.assertFalse(plan["state_present"])
        self.assertFalse([k for k in plan["eligible"] if "task-definition" in k], "F1: never without state")
        self.execute()
        self.assertTrue(self.foreign_intact())
        ecs = boto3.client("ecs", region_name=REGION)
        self.assertEqual(ecs.describe_task_definition(taskDefinition=f"{PREFIX}-pipeline:1")["taskDefinition"]["status"],
                         "ACTIVE")

    def test_06_evidence_bucket_deleted_only_when_checksums_match(self):
        self.put_state()
        bucket = f"{PREFIX}-evidence"
        body = b"evidence file\n"
        self.s3.put_object(Bucket=bucket, Key="evidence/report.md", Body=body)
        import hashlib
        sums = Path(self.tmp.name) / "SHA256SUMS"
        self.s3.put_object(Bucket=bucket, Key="stray.txt", Body=b"outside evidence/")
        sums.write_text(f"{hashlib.sha256(body).hexdigest()}  report.md\n")
        os.environ["PDR_EVIDENCE_SUMS_FILE"] = str(sums)
        self.plan()
        self.execute("--evidence", "delete-verified", "--evidence-run-id", "42")
        self.assertIn(bucket, {b["Name"] for b in self.s3.list_buckets()["Buckets"]}, "unverified objects: kept")
        self.assertIn("outside evidence/", json.dumps(self.report("execute")["evidence_verification"]))
        self.s3.delete_object(Bucket=bucket, Key="stray.txt")
        self.verify()
        # only evidence/ objects, every one listed with its digest: verified, deleted
        sums.write_text(f"{hashlib.sha256(body).hexdigest()}  report.md\n")
        self.plan()
        self.execute("--evidence", "delete-verified", "--evidence-run-id", "42")
        self.assertNotIn(bucket, {b["Name"] for b in self.s3.list_buckets()["Buckets"]})

    def test_06b_retained_evidence_outside_the_state_is_closed_by_cleanup(self):
        # ADR 0015 S-1: the campaign destroy took the kept evidence bucket out of the state; the
        # cleanup must still own it (no inconsistency), verify it and close the deployment.
        bucket = f"{PREFIX}-evidence"
        self.put_state(state_doc({**self.ids, "buckets": [b for b in self.ids["buckets"] if b != bucket]}))
        body = b"evidence file\n"
        self.s3.put_object(Bucket=bucket, Key="evidence/report.md", Body=body)
        import hashlib
        sums = Path(self.tmp.name) / "SHA256SUMS"
        sums.write_text(f"{hashlib.sha256(body).hexdigest()}  report.md\n")
        os.environ["PDR_EVIDENCE_SUMS_FILE"] = str(sums)
        code, _ = self.plan()
        self.assertEqual(code, 0, self.report("plan", "plan-report.json"))
        self.assertFalse(self.report("plan", "plan-report.json")["inconsistencies"])
        self.execute()  # evidence "keep" (the default): the bucket stays
        self.assertIn(bucket, {b["Name"] for b in self.s3.list_buckets()["Buckets"]})
        self.verify()
        self.assertEqual(self.reg_entry()[0]["status"], "destroyed", "never audited-clean while it is retained")
        self.plan()
        self.execute("--evidence", "delete-verified", "--evidence-run-id", "42")
        self.verify()
        self.assertNotIn(bucket, {b["Name"] for b in self.s3.list_buckets()["Buckets"]})
        self.assertEqual(self.reg_entry()[0]["status"], "audited-clean")

    def test_07_partial_failure_then_rerun_converges(self):
        self.put_state()
        self.plan()
        calls = {"n": 0}

        def flaky(real, k):
            calls["n"] += 1
            if calls["n"] <= 3:
                raise RuntimeError("simulated API failure")
        sess = RecordingSession(hooks={("rds", "delete_db_subnet_group"): flaky})
        self.execute(session=sess)
        self.assertEqual(self.report("execute")["verdict"], "residual")
        self.verify()  # if: always(): releases the lease, records destroyed
        self.assertEqual(self.reg_entry()[0]["status"], "destroyed")
        self.plan()
        _code, _ = self.execute()
        self.verify()
        self.assertEqual(self.report("verify")["verdict"], "clean")
        self.assertTrue(self.foreign_intact())

    def test_07a_roles_left_in_the_state_are_never_audited_clean(self):
        """0.8-70 (cleanup execute 49459007598): terraform destroy did not run to the end, the sweep
        removed everything the inventory lists, and the campaign roles (not listed) stayed. A role
        still in the state is residual; the registry is not audited-clean until a destroy removes it."""
        role = {"mode": "managed", "type": "aws_iam_role", "name": "this", "module": "module.iam",
                "instances": [{"attributes": {"id": f"{PREFIX}-states", "name": f"{PREFIX}-states"}}]}
        doc = json.loads(state_doc(self.ids))
        self.put_state(json.dumps({**doc, "resources": doc["resources"] + [role]}))
        self.plan()
        self.assertEqual(self.report("plan")["inconsistencies"], [], "the plan leaves roles to terraform destroy")
        self.execute()
        self.verify()
        rep = self.report("verify")
        self.assertEqual(rep["verdict"], "residual", rep)
        self.assertEqual([r["id"] for r in rep["audit"]["roles_left"]], [f"{PREFIX}-states"])
        self.assertEqual(self.reg_entry()[0]["status"], "destroyed")
        self.assertEqual(self.lease()["status"], "released")
        # a later destroy that succeeds leaves no role in the state: then, and only then, clean
        self.put_state(json.dumps({**doc, "resources": []}))
        self.plan()
        self.execute()
        self.verify()
        self.assertEqual(self.report("verify")["verdict"], "clean")
        self.assertEqual(self.reg_entry()[0]["status"], "audited-clean")

    def test_08_registry_conflict_is_reread_without_losing_entries(self):
        self.put_state()
        self.plan()
        self.execute()
        state = {"n": 0}

        def concurrent(real, k):
            if k.get("Key") == C.REGISTRY_KEY and state["n"] == 0:
                state["n"] += 1
                entry, doc = self.reg_entry("other01")
                entry["status"] = "destroyed"
                real.put_object(Bucket=STATE_BUCKET, Key=C.REGISTRY_KEY, Body=json.dumps(doc).encode())
        code, _ = self.verify(session=RecordingSession(hooks={("s3", "put_object"): concurrent}))
        self.assertEqual(code, 0, self.report("verify"))
        self.assertEqual(self.reg_entry()[0]["status"], "audited-clean")
        self.assertEqual(self.reg_entry("other01")[0]["status"], "destroyed")

    def test_09_takeover_from_a_terminated_holder(self):
        self.put_state()
        held = L.Lease(L.S3Store(self.s3, STATE_BUCKET), DEP, L.Holder("campaign", "777", 3600), 60, 30)
        held.acquire()
        later = lambda: L.utcnow() + dt.timedelta(minutes=10)
        self.plan()
        code, _ = self.execute(github=FakeGitHub(terminal=False), clock=later)
        self.assertEqual(code, 2, "an expired lease of a running campaign is never taken")
        code, _ = self.execute(github=FakeGitHub(terminal=True), clock=later)
        self.assertEqual(code, 0, self.report("execute"))
        self.assertEqual(self.lease()["generation"], 2)

    # --- negative ---------------------------------------------------------------------------------
    def test_10_foreign_permanent_and_default_vpc_resources_are_never_touched(self):
        ec2 = boto3.client("ec2", region_name=REGION)
        default_vpc = ec2.describe_vpcs(Filters=[{"Name": "is-default", "Values": ["true"]}])["Vpcs"][0]["VpcId"]
        tags = [{"Key": "pdr:project", "Value": "payer-data-readiness"}, {"Key": "pdr:deployment-id", "Value": DEP},
                {"Key": "Name", "Value": f"{PREFIX}-planted"}]
        planted = ec2.create_security_group(GroupName="planted", Description="x", VpcId=default_vpc,
                                            TagSpecifications=[{"ResourceType": "security-group", "Tags": tags}])["GroupId"]
        logs = boto3.client("logs", region_name=REGION)
        logs.create_log_group(logGroupName=f"/pdr/{PREFIX}/keep", tags={"pdr:project": "payer-data-readiness",
                                                                         "pdr:deployment-id": DEP,
                                                                         "pdr:lifecycle": "permanent"})
        self.put_state()
        self.plan()
        plan = json.loads((self.out / "plan/plan.json").read_text())
        reasons = {x["resource"]["id"]: x["reason"] for x in plan["retained"]}
        self.assertIn("default VPC", reasons[planted])
        self.assertIn("permanent", reasons[f"/pdr/{PREFIX}/keep"])
        self.execute()
        self.assertTrue(ec2.describe_security_groups(GroupIds=[planted])["SecurityGroups"])
        self.assertTrue(logs.describe_log_groups(logGroupNamePrefix=f"/pdr/{PREFIX}/keep")["logGroups"])
        self.assertTrue(self.foreign_intact())

    def test_11_protected_set_even_with_campaign_tags(self):
        tags = {"pdr:project": "payer-data-readiness", "pdr:deployment-id": DEP}
        self.s3.put_bucket_tagging(Bucket=STATE_BUCKET, Tagging={"TagSet": [{"Key": k, "Value": v} for k, v in tags.items()]})
        logs = boto3.client("logs", region_name=REGION)
        logs.create_log_group(logGroupName="/aws/lambda/pdr-watchdog", tags=tags)
        self.put_state()
        self.plan()
        plan = json.loads((self.out / "plan/plan.json").read_text())
        retained = {x["resource"]["id"] for x in plan["retained"]}
        # ADR 0014 D2: the state bucket (pdr-tfstate-) is a guardrails bucket the inventory does not
        # read at all (no GitHub role may create, tag or delete one); it is never eligible either way.
        self.assertNotIn(STATE_BUCKET, {a["resource"]["id"] for a in plan.get("actions", [])})
        self.assertIn("/aws/lambda/pdr-watchdog", retained)
        # defence in depth: had the inventory returned it, with campaign tags, the cleanup keeps it
        from pdr_lifecycle import cleanup as core
        from pdr_lifecycle import inventory as inv
        for name in (STATE_BUCKET, "pdr-tfstate-other"):
            r = inv.Resource("s3", "bucket", name, dict(tags))
            self.assertIsNotNone(core.protected_reason(r, STATE_BUCKET, set()), name)
        self.execute()
        self.assertIn(STATE_BUCKET, {b["Name"] for b in self.s3.list_buckets()["Buckets"]})
        self.assertTrue(logs.describe_log_groups(logGroupNamePrefix="/aws/lambda/pdr-watchdog")["logGroups"])

    def test_12_refused_inputs_and_registry(self):
        from tools.lifecycle import cleanup as cli
        for argv in (["execute", "--deployment-id", DEP, "--out", str(self.out / "r1"), "--confirm", "x", "--plan", "p"],
                     ["plan", "--deployment-id", "Bad_ID", "--out", str(self.out / "r2")],
                     ["plan", "--deployment-id", "unregistered1", "--out", str(self.out / "r3")]):
            sess = RecordingSession()
            self.assertEqual(cli.main(argv, session=sess, github=FakeGitHub()), 2, argv)
            self.assertEqual(sess.writes(exclude_keys=()), [])
        self.registry([{"project": "payer-data-readiness", "deployment_id": DEP, "region": "us-west-2",
                        "name_prefix": PREFIX, "expires_at": EXPIRES.isoformat()}])
        code, sess = self.plan()
        self.assertEqual(code, 2)
        self.assertEqual(sess.writes(exclude_keys=()), [])

    def test_13_wrong_role_or_account_is_refused_before_any_write(self):
        self.put_state()
        self.plan()
        for ident in ({"Account": ACCOUNT, "Arn": "arn:aws:sts::111111111111:assumed-role/pdr-github-deploy/s"},
                      {"Account": "2" * 12, "Arn": f"arn:aws:sts::{'2' * 12}:assumed-role/pdr-github-cleanup/s"}):
            code, sess = self.execute(session=RecordingSession(identity=ident))
            self.assertEqual(code, 2)
            self.assertEqual(sess.writes(exclude_keys=()), [])
            self.assertNotIn("2" * 12, json.dumps(self.report("execute", "execute-refused.json")))

    def test_14_run_in_progress_or_valid_foreign_lease_refuses(self):
        self.put_state()
        self.plan()
        code, sess = self.execute(github=FakeGitHub(in_progress=[{"workflow": "campaign.yml", "run_id": 1}]))
        self.assertEqual(code, 2)
        self.assertEqual(sess.writes(exclude_keys=()), [])
        from tools.lifecycle import cleanup as cli
        code, sess = self.execute(github=cli.NoGitHub())
        self.assertEqual(code, 2, "GitHub unreadable is never 'nothing in progress'")
        L.Lease(L.S3Store(self.s3, STATE_BUCKET), DEP, L.Holder("watchdog", "req-1", 120), 600, 60).acquire()
        code, sess = self.execute()
        self.assertEqual(code, 2)
        self.assertEqual(sess.writes(), [])

    def test_15_terraform_lock_is_never_released_young(self):
        """Fake terraform: init succeeds, destroy records its call; the lock is 5 minutes old."""
        self.put_state()
        self.s3.put_object(Bucket=STATE_BUCKET, Key=f"campaigns/{DEP}.tfvars.json", Body=b"{}")
        self.s3.put_object(Bucket=STATE_BUCKET, Key=f"campaigns/{DEP}.tfstate.tflock", Body=json.dumps(
            {"ID": "lock-1", "Created": (L.utcnow() - dt.timedelta(minutes=5)).isoformat()}).encode())
        tf = self.fake_terraform()
        self.plan()
        code, sess = self.execute(terraform=str(tf))
        self.assertEqual(code, 4, self.report("execute"))
        self.assertFalse((Path(self.tmp.name) / "tf-calls").read_text().count("force-unlock"))
        self.assertEqual([w for w in sess.writes() if w[0] != "s3"], [], "nothing deleted while locked")

    def test_17_hidden_resources_are_inconsistencies(self):
        # a state resource whose deployment tag was removed
        ec2 = boto3.client("ec2", region_name=REGION)
        ec2.delete_tags(Resources=[self.ids["security_group"]], Tags=[{"Key": "pdr:deployment-id"}])
        # a resource with a forged project tag, absent from the state and the closed list
        forged = ec2.create_subnet(VpcId=self.ids["vpc"], CidrBlock="10.40.9.0/24", TagSpecifications=[{
            "ResourceType": "subnet", "Tags": [{"Key": "pdr:project", "Value": "payer-data-readiness"},
                                               {"Key": "pdr:deployment-id", "Value": DEP},
                                               {"Key": "Name", "Value": PREFIX}]}])["Subnet"]["SubnetId"]
        self.put_state()
        code, _ = self.plan()
        self.assertEqual(code, 3)
        inc = " ".join(self.report("plan", "plan-report.json")["inconsistencies"])
        self.assertIn("not tagged for this deployment", inc)
        self.assertIn(forged, inc)
        code, sess = self.execute()
        self.assertEqual(code, 3)
        self.assertEqual(sess.writes(), [], "inconsistency stops before the first destructive write")

    def test_18_eligible_set_larger_than_plan(self):
        self.put_state()
        self.plan()
        logs = boto3.client("logs", region_name=REGION)
        logs.create_log_group(logGroupName=f"/pdr/{PREFIX}/late", tags={"pdr:project": "payer-data-readiness",
                                                                         "pdr:deployment-id": DEP})
        code, sess = self.execute()
        self.assertEqual(code, 3)
        self.assertIn("not in the plan", " ".join(self.report("execute")["inconsistencies"]))
        self.assertEqual(sess.writes(), [])

    def test_19_listing_error_in_verify_is_incomplete(self):
        self.put_state()
        self.plan()
        self.execute()

        def broken(real, k):
            raise RuntimeError("simulated listing failure")
        code, _ = self.verify(session=RecordingSession(hooks={("rds", "paginate:describe_db_instances"): broken}))
        self.assertEqual(code, 1)
        self.assertEqual(self.report("verify")["verdict"], "incomplete")
        self.assertEqual(self.reg_entry()[0]["status"], "destroyed")

    # --- F1, S3 -----------------------------------------------------------------------------------
    def test_f1_external_task_definitions_are_never_deregistered(self):
        ecs = boto3.client("ecs", region_name=REGION)
        same_prefix = ecs.register_task_definition(
            family=f"{PREFIX}-external", containerDefinitions=[{"name": "x", "image": "x", "memory": 128}],
            tags=[{"key": "pdr:project", "value": "payer-data-readiness"}, {"key": "pdr:deployment-id", "value": DEP}]
        )["taskDefinition"]["taskDefinitionArn"]
        other = ecs.register_task_definition(family="pdr-sim-other-pipeline",
                                             containerDefinitions=[{"name": "x", "image": "x", "memory": 128}]
                                             )["taskDefinition"]["taskDefinitionArn"]
        self.put_state()
        self.plan()
        self.execute()
        for arn in (same_prefix, other):
            self.assertEqual(ecs.describe_task_definition(taskDefinition=arn)["taskDefinition"]["status"], "ACTIVE")

    def test_f1_state_task_definition_of_another_deployment_is_inconsistent(self):
        ecs = boto3.client("ecs", region_name=REGION)
        alien = ecs.register_task_definition(
            family=f"{PREFIX}-alien", containerDefinitions=[{"name": "x", "image": "x", "memory": 128}],
            tags=[{"key": "pdr:project", "value": "payer-data-readiness"}, {"key": "pdr:deployment-id", "value": "other01"}]
        )["taskDefinition"]["taskDefinitionArn"]
        extra = [{"mode": "managed", "type": "aws_ecs_task_definition", "name": "alien",
                  "instances": [{"attributes": {"id": "x", "arn": alien}}]}]
        self.put_state(state_doc(self.ids, extra))
        code, _ = self.plan()
        self.assertEqual(code, 3)
        self.assertIn("not tagged for this deployment", " ".join(self.report("plan", "plan-report.json")["inconsistencies"]))

    def test_s3_tags_alone_never_authorize_a_delete(self):
        name = f"{PREFIX}-stray"
        self.s3.create_bucket(Bucket=name)
        self.s3.put_bucket_tagging(Bucket=name, Tagging={"TagSet": [
            {"Key": "pdr:project", "Value": "payer-data-readiness"}, {"Key": "pdr:deployment-id", "Value": DEP}]})
        self.put_state()
        code, _ = self.plan()
        self.assertEqual(code, 3, "a tagged bucket absent from the state is an inconsistency")
        code, _sess = self.execute()
        self.assertIn(name, {b["Name"] for b in self.s3.list_buckets()["Buckets"]})

    def test_s3_tags_alone_never_authorize_a_delete_without_state(self):
        """Without a Terraform state only registry, tags and names together decide: a bucket with
        this deployment's tags but a foreign name is never eligible (found by the mutation run,
        tags-alone-authorize-a-bucket). ADR 0014 D2: a bucket outside the project name space is not
        read at all (no campaign principal may create one: tests/test_iam_matrix.py); a foreign name
        inside it (pdr-, another prefix) is still read and still never eligible."""
        for name in ("foreign-name-campaign-tags", "pdr-sim-foreign-name"):
            self.s3.create_bucket(Bucket=name)
            self.s3.put_bucket_tagging(Bucket=name, Tagging={"TagSet": [
                {"Key": "pdr:project", "Value": "payer-data-readiness"}, {"Key": "pdr:deployment-id", "Value": DEP},
                {"Key": "pdr:expires-at", "Value": EXPIRES.strftime("%Y-%m-%dT%H:%M:%SZ")}]})
        code, _ = self.plan()
        self.assertEqual(code, 3, self.report("plan", "plan-report.json"))
        self.execute()
        names = {b["Name"] for b in self.s3.list_buckets()["Buckets"]}
        self.assertIn("foreign-name-campaign-tags", names)
        self.assertIn("pdr-sim-foreign-name", names)

    # --- lease during execute ---------------------------------------------------------------------
    def test_lease_lost_mid_sweep_stops_every_later_delete(self):
        self.put_state()
        self.plan()
        n = {"deletes": 0}

        def steal(real, k):
            n["deletes"] += 1
            if n["deletes"] == 1:  # another holder takes the lease while this delete is issued
                body = json.loads(self.s3.get_object(Bucket=STATE_BUCKET, Key=L.key_for(DEP))["Body"].read())
                body["holder"] = {"kind": "watchdog", "owner_id": "intruder", "run_id": "r", "max_runtime_s": 120}
                body["generation"] += 1
                self.s3.put_object(Bucket=STATE_BUCKET, Key=L.key_for(DEP), Body=json.dumps(body).encode())
        sess = RecordingSession(hooks={("ec2", "delete_vpc_endpoints"): steal})
        _code, _ = self.execute(session=sess)
        rep = self.report("execute")
        self.assertEqual(rep["verdict"], "residual")
        self.assertIn("lease", rep["stopped"])
        # the loss stops the run where it happens; it is never recorded as one resource's failure
        # and retried on the next (found by the mutation run, lease-loss-swallowed-in-sweep)
        self.assertNotIn("Lease", json.dumps(rep["failures"]))
        deletes = [c for c in sess.calls if c[1].startswith("delete")]
        first = next(i for i, c in enumerate(deletes) if c[1] == "delete_vpc_endpoints")
        self.assertEqual(deletes[first + 1:], [], "no destructive call after the lease was lost")
        self.assertEqual(self.lease()["holder"]["owner_id"], "intruder")

    def test_s3_outage_stops_new_deletes(self):
        self.put_state()
        self.plan()
        n = {"puts": 0}

        def outage(real, k):
            if str(k.get("Key", "")).startswith("leases/"):
                n["puts"] += 1
                if n["puts"] > 3:
                    raise ConnectionError("S3 unreachable")
        _code, _sess = self.execute(session=RecordingSession(hooks={("s3", "put_object"): outage}))
        rep = self.report("execute")
        self.assertEqual(rep["verdict"], "residual")
        self.assertIn("lease", rep["stopped"])

    def test_internal_deadline_stops_new_deletes_and_leaves_time_for_verify(self):
        self.put_state()
        self.plan()
        clock = {"t": 0.0}

        def mono():
            clock["t"] += 200  # each check advances the clock: the 30-minute deadline passes mid-sweep
            return clock["t"]
        self.execute(monotonic=mono)
        rep = self.report("execute")
        self.assertEqual(rep["verdict"], "residual")
        self.assertIn("deadline", rep["stopped"])
        _code, _ = self.verify()
        self.assertNotEqual(self.report("verify")["verdict"], "clean")

    # helpers
    def fake_terraform(self) -> Path:
        p = Path(self.tmp.name) / "terraform"
        calls = Path(self.tmp.name) / "tf-calls"
        calls.write_text("")
        p.write_text(f"#!/bin/sh\necho \"$@\" >> {calls}\nexit 0\n")
        p.chmod(0o755)
        return p


if __name__ == "__main__":
    unittest.main()

    def policy(self, job):
        wf = yaml.safe_load((ROOT / "infra/github/templates/cleanup.yml").read_text())
        step = next(s for s in wf["jobs"][job]["steps"] if "configure-aws-credentials" in s.get("uses", ""))
        return json.loads(step["with"]["inline-session-policy"])

    @unittest.skipIf(yaml is None, "PyYAML not installed")
    def test_plan_and_verify_calls_fit_their_session_policies(self):
        """Level S of document 20: every call of the plan and verify stages is allowed by their job's
        session policy in cleanup.yml (plan: reads; verify: reads plus the registry and lease
        writes). The policy text against the code, not IAM's decision."""
        self.put_state()
        _, sess = self.plan()
        plan_calls = {iam_action(s, op) for s, op, _ in sess.calls}
        self.execute()
        _, sess = self.verify()
        verify_calls = {iam_action(s, op) for s, op, _ in sess.calls}
        for job, calls in (("plan", plan_calls), ("verify", verify_calls)):
            with self.subTest(job=job):
                pol = self.policy(job)
                self.assertEqual(sorted(a for a in calls if not allowed_by(pol, a)), [])
        self.assertIn("s3:PutObject", verify_calls, "verify writes the registry and the lease")


SERVICE_PREFIX = {"stepfunctions": "states", "elbv2": "elasticloadbalancing", "resourcegroupstaggingapi": "tag"}
S3_ACTION = {"list_buckets": "ListAllMyBuckets", "list_objects_v2": "ListBucket", "list_objects": "ListBucket",
             "list_object_versions": "ListBucketVersions", "head_object": "GetObject", "head_bucket": "ListBucket",
             "get_bucket_tagging": "GetBucketTagging", "get_bucket_location": "GetBucketLocation",
             "get_object": "GetObject", "put_object": "PutObject"}


def iam_action(service: str, op: str) -> str:
    if service == "s3":
        return f"s3:{S3_ACTION[op]}"
    return f"{SERVICE_PREFIX.get(service, service)}:{''.join(w.title() for w in op.split('_'))}"


def allowed_by(policy: dict, action: str) -> bool:
    import fnmatch
    return any(fnmatch.fnmatchcase(action, pattern) for st in policy["Statement"] if st["Effect"] == "Allow"
               for pattern in st["Action"])

