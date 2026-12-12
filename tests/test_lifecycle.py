"""Watchdog, residual audit, sweep, destroy wrapper and cost meter (0.4-11 to 0.4-13; D-42, D-43).

Against moto in process (the fake cloud), never AWS. Skipped when moto is not installed
(the `adapters` CI job installs it).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import stat
import sys
import tempfile
import typing
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lifecycle"))

try:
    import boto3
    from moto import mock_aws
except ImportError:  # pragma: no cover
    mock_aws = None

from pdr_lifecycle import costmeter, inventory, tags, teardown, watchdog
from pdr_lifecycle.tags import Registry

REGION = "us-east-1"
NOW = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.UTC)
PAST = NOW - dt.timedelta(hours=1)
FUTURE = NOW + dt.timedelta(hours=10)
PRICES = json.loads((ROOT / "cost/prices.us-east-1.json").read_text())["prices"]
THRESHOLDS = costmeter.thresholds_from(json.loads((ROOT / "cost/cost-model.json").read_text()))


def registry(*entries) -> Registry:
    return Registry.loads(json.dumps({"deployments": [
        {"project": tags.PROJECT, "deployment_id": d, "region": REGION, "name_prefix": p,
         "expires_at": e.isoformat(), "status": "active"} for d, p, e in entries]}))


@unittest.skipIf(mock_aws is None, "moto not installed")
class FakeCloudCase(unittest.TestCase):
    def setUp(self):
        self.env = {k: os.environ.get(k) for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION",
                                                    "PDR_FAKE_CLOUD", "AWS_ENDPOINT_URL")}
        os.environ.update({k: "testing" for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")})
        os.environ.update(AWS_DEFAULT_REGION=REGION,
                          PDR_FAKE_CLOUD="moto-in-process")
        os.environ.pop("AWS_ENDPOINT_URL", None)
        self.mock = mock_aws()
        self.mock.start()
        self.s = boto3.Session(region_name=REGION)
        from pdr_lifecycle import fake
        self.fake = fake

    def tearDown(self):
        self.mock.stop()
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def kinds(self, dep, prefix):
        inv = inventory.collect(self.s, REGION, dep, prefix)
        self.assertEqual(inv.errors, {})
        return sorted(r.kind for r in inv.resources if r.state not in teardown.GONE)


class WatchdogTest(FakeCloudCase):
    """The selection rule against the fake cloud, with the lease (D-79). The fake's tasks start at
    the real time, so the watchdog's clock is set past the ECS activity window."""

    def setUp(self):
        super().setUp()
        from pdr_lifecycle import lease
        self.now = dt.datetime.now(dt.UTC) + dt.timedelta(seconds=watchdog.ECS_WINDOW_S + 60)
        past, self.future = self.now - dt.timedelta(hours=1), self.now + dt.timedelta(hours=10)
        self.fake.deploy(self.s, REGION, "d-expired", "pdr-sim-a", past, tasks=2, with_alb=True)
        self.fake.deploy(self.s, REGION, "d-live", "pdr-sim-b", self.future, tasks=1)
        self.foreign = self.fake.plant_foreign(self.s, REGION, "d-unregistered", past)
        self.reg = registry(("d-expired", "pdr-sim-a", past), ("d-live", "pdr-sim-b", self.future))
        s3 = self.s.client("s3")
        s3.create_bucket(Bucket="pdr-tfstate-sim")
        s3.put_bucket_versioning(Bucket="pdr-tfstate-sim", VersioningConfiguration={"Status": "Enabled"})
        self.store = lease.S3Store(s3, "pdr-tfstate-sim")
        # moto reports no startedAt for ECS tasks (Fargate does); an unknown start time is an
        # activity signal (fail closed), so the fake's tasks are dated before the window here.
        real, started = inventory.collect, self.now - dt.timedelta(seconds=watchdog.ECS_WINDOW_S + 60)

        def dated(*a, **kw):
            inv = real(*a, **kw)
            for r in inv.resources:
                if r.kind == "task" and r.started_at is None:
                    r.started_at = started
            return inv
        patcher = mock.patch.object(inventory, "collect", dated)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_wd(self, mode="dry-run", reg=None, **kw):
        return watchdog.run(self.s, reg or self.reg, self.now, mode, store=self.store, state_bucket="pdr-tfstate-sim",
                            clock=lambda: self.now, **kw)

    def test_dry_run_selects_only_expired_registered_and_changes_nothing(self):
        before = self.kinds("d-expired", "pdr-sim-a")
        plan = self.run_wd()  # default mode
        self.assertEqual(plan.mode, "dry-run")
        self.assertEqual({p["deployment_id"] for p in plan.selected}, {"d-expired"})
        self.assertEqual(sorted(p["kind"] for p in plan.selected),
                         ["db-instance", "load-balancer", "task", "task", "vpc-endpoint", "vpc-endpoint", "vpc-endpoint"])
        self.assertEqual(len(plan.would_act), 7)
        self.assertGreater(plan.not_expired, 0)  # d-live's resources
        self.assertEqual((plan.done, plan.calls), ([], 0))
        self.assertEqual(self.kinds("d-expired", "pdr-sim-a"), before)
        from pdr_lifecycle import lease
        rec = lease.read(self.store, "d-expired")
        self.assertEqual(rec["status"], "released")
        self.assertTrue(all(h["event"] for h in rec["history"]))
        self.assertIsNone(lease.read(self.store, "d-live"))  # nothing expired: the lease is never written

    def test_inventory_limited_to_the_services_of_its_actions(self):
        # D-62: the watchdog role reads only EC2, ELB, RDS and ECS; a wider inventory would only fail
        seen = []
        dated = inventory.collect

        def spy(*a, **kw):
            seen.append(kw.get("services"))
            return dated(*a, **kw)
        with mock.patch.object(inventory, "collect", spy):
            plan = self.run_wd()
        self.assertTrue(seen)
        self.assertTrue(all(sv == ("ec2", "elbv2", "rds", "ecs") for sv in seen))
        self.assertEqual(plan.errors, {})
        self.assertEqual(len(plan.selected), 7)  # the same selection as the full inventory

    def test_unknown_mode_is_a_dry_run(self):
        self.assertEqual(self.run_wd("ACT").mode, "dry-run")

    def test_act_never_touches_foreign_unregistered_or_unexpired(self):
        plan = self.run_wd("act")
        self.assertEqual(plan.errors, {})
        self.assertEqual(len(plan.done), 7)
        left = self.kinds("d-expired", "pdr-sim-a")
        for k in ("db-instance", "load-balancer", "vpc-endpoint"):
            self.assertNotIn(k, left)
        ec2, rds = self.s.client("ec2"), self.s.client("rds")
        nat = ec2.describe_nat_gateways(NatGatewayIds=[self.foreign["nat_gateway"]])["NatGateways"][0]
        self.assertNotEqual(nat["State"], "deleted")  # another project's, expired
        self.assertEqual(len(ec2.describe_addresses()["Addresses"]), 2)  # untagged and foreign EIPs kept
        dbs = {d["DBInstanceIdentifier"] for d in rds.describe_db_instances()["DBInstances"]}
        self.assertEqual(dbs, {"foreign-db", "pdr-sim-other-legacy", "pdr-sim-b-legacy"})
        self.assertIn("db-instance", self.kinds("d-live", "pdr-sim-b"))  # registered but not expired

    def test_missing_or_invalid_expiry_is_never_selected(self):
        ec2 = self.s.client("ec2")
        ep = inventory.collect(self.s, REGION, "d-expired", "pdr-sim-a").of("vpc-endpoint")[0]
        ec2.create_tags(Resources=[ep.id], Tags=[{"Key": tags.EXPIRES_KEY, "Value": "tomorrow"}])
        plan = self.run_wd("act")
        self.assertEqual([x["id"] for x in plan.invalid_expiry], [ep.id])
        self.assertNotIn(ep.id, [x["id"] for x in plan.done])

    def test_permanent_resources_are_never_selected(self):
        ec2 = self.s.client("ec2")
        ep = inventory.collect(self.s, REGION, "d-expired", "pdr-sim-a").of("vpc-endpoint")[0]
        ec2.create_tags(Resources=[ep.id], Tags=[{"Key": "pdr:lifecycle", "Value": "permanent"}])
        plan = self.run_wd("act")
        self.assertIn(ep.id, [x["id"] for x in plan.protected])
        self.assertNotIn(ep.id, [x["id"] for x in plan.done])
        self.assertIn("vpc-endpoint", self.kinds("d-expired", "pdr-sim-a"))

    def test_a_running_execution_blocks_every_action(self):
        sfn = self.s.client("stepfunctions")
        arn = next(m["stateMachineArn"] for m in sfn.list_state_machines()["stateMachines"]
                   if m["name"] == "pdr-sim-a-lakehouse-full-refresh")
        sfn.start_execution(stateMachineArn=arn)
        self.assertEqual(len(watchdog.running_executions(self.s, REGION, "d-expired")), 1)
        self.assertEqual(watchdog.running_executions(self.s, REGION, "d-live"), [])  # tags, not names, decide
        plan = self.run_wd("act")
        self.assertEqual(plan.done, [])
        self.assertIn("expired-but-active", [a["alert"] for a in plan.alerts])
        from pdr_lifecycle import lease
        self.assertIsNone(lease.read(self.store, "d-expired"))  # an active deployment's lease is never written

    def test_the_step_functions_signal_reads_the_deployment_tags(self):
        self.assertEqual(watchdog.running_executions(self.s, REGION, "d-expired"), [])
        self.assertEqual(watchdog.running_executions(self.s, REGION, "d-other"), [])

    def test_registry_entries_without_expiry_or_of_another_project_authorize_nothing(self):
        reg = Registry.loads(json.dumps({"deployments": [
            {"project": tags.PROJECT, "deployment_id": "d-expired", "region": REGION, "name_prefix": "p", "expires_at": ""},
            {"project": "other", "deployment_id": "d-expired", "region": REGION, "name_prefix": "p",
             "expires_at": PAST.isoformat()}]}))
        self.assertEqual(reg.deployments, [])
        self.assertEqual(self.run_wd("act", reg=reg).selected, [])


class TeardownTest(FakeCloudCase):
    def test_audit_finds_planted_leftovers_and_sweep_clears_only_the_deployment(self):
        self.fake.deploy(self.s, REGION, "d-1", "pdr-sim-a", PAST, tasks=1)
        self.fake.plant_foreign(self.s, REGION, "d-2", PAST)
        t = self.fake.campaign_tags("d-1", PAST, "pdr-sim-a")
        # leftovers Terraform would not own: a service-created log group, an ENI, a volume snapshot
        self.s.client("logs").create_log_group(logGroupName="/aws/lambda/pdr-sim-a-leftover", tags=t)
        ec2 = self.s.client("ec2")
        sub = inventory.collect(self.s, REGION, "d-1").of("subnet")[0].id
        ec2.create_network_interface(SubnetId=sub, TagSpecifications=[
            {"ResourceType": "network-interface", "Tags": [{"Key": k, "Value": v} for k, v in t.items()]}])
        vol = ec2.create_volume(Size=8, AvailabilityZone=f"{REGION}a")["VolumeId"]
        ec2.create_snapshot(VolumeId=vol, TagSpecifications=[
            {"ResourceType": "snapshot", "Tags": [{"Key": k, "Value": v} for k, v in t.items()]}])

        before = teardown.audit(self.s, REGION, "d-1", "pdr-sim-a")
        self.assertFalse(before["clean"])
        found = {r["kind"] for r in before["residual"]}
        self.assertTrue({"log-group", "network-interface", "ebs-snapshot", "db-instance", "bucket"} <= found)
        foreign_ids = {"foreign-untagged-bucket", "foreign-project-bucket", "pdr-sim-other-inputs", "foreign-db",
                       "pdr-sim-other-legacy", vol}
        self.assertFalse(foreign_ids & {r["id"] for r in before["residual"]})

        out = teardown.sweep(self.s, REGION, "d-1", "pdr-sim-a")
        self.assertEqual(out["failed"], {})
        after = teardown.audit(self.s, REGION, "d-1", "pdr-sim-a")
        self.assertTrue(after["clean"], after["residual"])
        buckets = {b["Name"] for b in self.s.client("s3").list_buckets()["Buckets"]}
        self.assertEqual(buckets, {"foreign-untagged-bucket", "foreign-project-bucket", "pdr-sim-other-inputs"})
        dbs = {d["DBInstanceIdentifier"] for d in self.s.client("rds").describe_db_instances()["DBInstances"]}
        self.assertEqual(dbs, {"foreign-db", "pdr-sim-other-legacy"})
        self.assertEqual(len(ec2.describe_volumes(VolumeIds=[vol])["Volumes"]), 1)  # untagged volume kept

    def test_listing_error_is_never_clean(self):
        inv = inventory.Inventory(errors={"rds": "AccessDenied"})
        orig = inventory.collect
        inventory.collect = lambda *a, **k: inv
        try:
            self.assertFalse(teardown.audit(self.s, REGION, "d-1")["clean"])
        finally:
            inventory.collect = orig

    def test_fake_cloud_refuses_a_real_endpoint(self):
        os.environ.pop("PDR_FAKE_CLOUD")
        with self.assertRaises(RuntimeError):
            self.fake.deploy(self.s, REGION, "d-x", "pdr-sim-x", FUTURE)


class DestroyWrapperTest(unittest.TestCase):
    def test_refused_while_the_gate_forbids_cloud_deployment(self):
        gates = json.loads((ROOT / "release-gates.json").read_text())
        for v in ("v0.4.0", "v0.8.0"):
            with self.assertRaises(teardown.DestroyRefused):
                teardown.destroy(Path("."), Path("x.tfvars.json"), gates, v, terraform="/nonexistent")

    def test_runs_terraform_destroy_when_permitted(self):
        with tempfile.TemporaryDirectory() as t:
            fake_tf = Path(t) / "terraform"
            log = Path(t) / "args"
            fake_tf.write_text(f"#!/bin/sh\necho \"$@\" > {log}\necho destroyed\n")
            fake_tf.chmod(fake_tf.stat().st_mode | stat.S_IEXEC)
            gates = {"releases": [{"version": "v9.0.0", "cloud_deployment_permitted": True}]}
            out = teardown.destroy(Path("infra/terraform/roots/campaign"), Path("c.tfvars.json"), gates, "v9.0.0",
                                   terraform=str(fake_tf))
            self.assertEqual(out["exit"], 0)
            self.assertEqual(log.read_text().split(),
                             ["-chdir=infra/terraform/roots/campaign", "destroy", "-auto-approve", "-input=false",
                              "-no-color", "-var-file=c.tfvars.json"])


class InventoryPaginationTest(unittest.TestCase):
    """A-78: the audit lists every page. Untaggable RDS automated backups were read from the first
    page only; a residual on a later page would have passed as clean."""

    class Rds:
        PAGES: typing.ClassVar[dict] = {"describe_db_instance_automated_backups": [
            {"DBInstanceAutomatedBackups": [{"DBInstanceIdentifier": "pdr-smoke-x-db", "DbiResourceId": "db-1"}]},
            {"DBInstanceAutomatedBackups": [{"DBInstanceIdentifier": "pdr-smoke-x-db2", "DbiResourceId": "db-2"}]}]}

        def can_paginate(self, op):
            return True

        def get_paginator(self, op):
            pages = self.PAGES.get(op, [{}])
            return mock.Mock(paginate=lambda **kw: iter(pages))

        def describe_db_instance_automated_backups(self, **kw):  # one call returns the first page only
            return self.PAGES["describe_db_instance_automated_backups"][0]

    def test_automated_backups_on_every_page_are_listed(self):
        session = mock.Mock(client=lambda name, region_name=None: self.Rds())
        found = inventory.Lister(session, REGION, "x", "pdr-smoke-x").rds()
        self.assertEqual(sorted(r.id for r in found if r.kind == "db-automated-backup"), ["db-1", "db-2"])


class CostMeterTest(unittest.TestCase):
    def ledger(self):
        return costmeter.Ledger("d-1", (NOW - dt.timedelta(hours=2)).isoformat())

    def task(self, i, start, stop=None, cpu=2048, mem=8192):
        return inventory.Resource("ecs", "task", f"t{i}", {}, "STOPPED" if stop else "RUNNING", start, stop,
                                  {"cpu": cpu, "memory_mb": mem, "arch": "arm"})

    def test_fargate_and_rds_arithmetic(self):
        led = self.ledger()
        t = self.task(1, NOW - dt.timedelta(hours=1))
        db = inventory.Resource("rds", "db-instance", "db", {}, "available", NOW - dt.timedelta(minutes=90), None,
                                {"class": "db.t4g.medium", "multi_az": False, "storage_gb": 20})
        out = costmeter.check(led, [t, db], NOW, PRICES, THRESHOLDS)
        fargate = 2 * PRICES["fargate.arm.vcpu_hour"]["usd"] + 8 * PRICES["fargate.arm.gb_hour"]["usd"]
        rds = 2 * PRICES["rds.pg.db.t4g.medium.single-az.hour"]["usd"]  # 1.5 h billed as 2 started hours
        storage = 1.5 * 20 * PRICES["rds.pg.gp3.single_az.gb_month"]["usd"] / 730
        self.assertAlmostEqual(out["estimated_usd"], round(fargate + rds + storage, 4), places=4)
        self.assertEqual(out["state"], "normal")

    def test_incremental_checks_and_vanished_tasks_still_count(self):
        led = self.ledger()
        start = NOW - dt.timedelta(hours=1)
        a = costmeter.check(led, [self.task(1, start)], NOW, PRICES, THRESHOLDS)["estimated_usd"]
        later = NOW + dt.timedelta(hours=1)
        b = costmeter.check(led, [self.task(1, start, stop=NOW + dt.timedelta(minutes=30))], later, PRICES,
                            THRESHOLDS)["estimated_usd"]
        c = costmeter.check(led, [], later + dt.timedelta(hours=1), PRICES, THRESHOLDS)["estimated_usd"]  # gone
        self.assertAlmostEqual(b, a * 1.5, places=3)  # totals are rounded to 4 places
        self.assertEqual(c, b)

    def test_unknown_start_is_accounted_from_the_deployment_start(self):
        out = costmeter.check(self.ledger(), [self.task(1, None)], NOW, PRICES, THRESHOLDS)
        one_hour = 2 * PRICES["fargate.arm.vcpu_hour"]["usd"] + 8 * PRICES["fargate.arm.gb_hour"]["usd"]
        self.assertAlmostEqual(out["estimated_usd"], round(2 * one_hour, 4), places=4)

    def test_thresholds(self):
        self.assertEqual(THRESHOLDS, {"restricted": 20, "shutdown": 35})
        big = [self.task(i, NOW, cpu=16384, mem=65536) for i in range(3)]  # about USD 2.24 an hour
        states = []
        for hours in (5, 12, 20):
            led = self.ledger()
            states.append(costmeter.check(led, big, NOW + dt.timedelta(hours=hours), PRICES, THRESHOLDS)["state"])
        self.assertEqual(states, ["normal", "restricted", "shutdown"])

    def test_unpriced_instance_class_is_an_error(self):
        db = inventory.Resource("rds", "db-instance", "db", {}, "available", NOW, None,
                                {"class": "db.x2iedn.32xlarge", "multi_az": False, "storage_gb": 20})
        with self.assertRaises(KeyError):
            costmeter.check(self.ledger(), [db], NOW, PRICES, THRESHOLDS)


if __name__ == "__main__":
    unittest.main()
