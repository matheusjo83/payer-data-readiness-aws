"""The legacy database outage adapter (A-48, D-64): its RDS backend against the fake cloud.

moto in process, never AWS: what is validated is the adapter's logic (tag guard, stop and start
waited for, exit codes); whether real RDS stops and starts within upstream's waits is for the
authorized smoke test. Skipped when moto is not installed.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))
sys.path.insert(0, str(ROOT / "lifecycle"))

from pdr_adapters import failures
from pdr_adapters.common import ConfigError

try:
    import boto3
    from moto import mock_aws
except ImportError:  # pragma: no cover
    mock_aws = None

FAKE_ENV = {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing", "AWS_DEFAULT_REGION": "us-east-1",
            "PDR_DEPLOYMENT_ID": "sim-0001", "PDR_RDS_POLL_SECONDS": "0"}


class TagsTest(unittest.TestCase):
    def test_same_tags_as_the_lifecycle(self):
        from pdr_lifecycle import tags
        self.assertEqual((failures.PROJECT_KEY, failures.PROJECT, failures.DEPLOYMENT_KEY),
                         (tags.PROJECT_KEY, tags.PROJECT, tags.DEPLOYMENT_KEY))

    def test_control_required(self):
        for spec in ("", "ecs:x", "rds:"):
            with mock.patch.dict(os.environ, {"PDR_LEGACY_DB_CONTROL": spec}), self.assertRaises(ConfigError):
                failures.legacy_outage("stop", "payer-legacy-db")


@unittest.skipIf(mock_aws is None, "moto not installed")
class RdsOutageTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, FAKE_ENV)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.aws = mock_aws()
        self.aws.start()
        self.addCleanup(self.aws.stop)
        self.rds = boto3.client("rds", region_name="us-east-1")

    def instance(self, name: str, tags: dict) -> None:
        self.rds.create_db_instance(DBInstanceIdentifier=name, DBInstanceClass="db.t4g.micro", Engine="postgres",
                                    MasterUsername="pdr_admin", MasterUserPassword="not-a-secret-1",
                                    AllocatedStorage=20, Tags=[{"Key": k, "Value": v} for k, v in tags.items()])

    def status(self, name: str) -> str:
        return self.rds.describe_db_instances(DBInstanceIdentifier=name)["DBInstances"][0]["DBInstanceStatus"]

    def test_stop_and_start_the_deployments_instance(self):
        self.instance("pdr-sim-legacy", {"pdr:project": "payer-data-readiness", "pdr:deployment-id": "sim-0001"})
        with mock.patch.dict(os.environ, {"PDR_LEGACY_DB_CONTROL": "rds:pdr-sim-legacy"}):
            self.assertEqual(failures.legacy_outage("stop", "payer-legacy-db", rds=self.rds), 0)
            self.assertEqual(self.status("pdr-sim-legacy"), "stopped")
            self.assertEqual(failures.legacy_outage("start", "payer-legacy-db", rds=self.rds), 0)
            self.assertEqual(self.status("pdr-sim-legacy"), "available")

    def test_foreign_instances_refused(self):
        self.instance("someone-elses", {"pdr:project": "other"})
        self.instance("pdr-other-deployment", {"pdr:project": "payer-data-readiness", "pdr:deployment-id": "sim-0002"})
        self.instance("untagged", {})
        for name in ("someone-elses", "pdr-other-deployment", "untagged"):
            with mock.patch.dict(os.environ, {"PDR_LEGACY_DB_CONTROL": f"rds:{name}"}), \
                    self.assertRaises(ConfigError, msg=name):
                failures.legacy_outage("stop", "payer-legacy-db", rds=self.rds)
            self.assertEqual(self.status(name), "available")

    def test_no_deployment_id_refuses(self):
        self.instance("pdr-sim-legacy", {"pdr:project": "payer-data-readiness", "pdr:deployment-id": ""})
        with mock.patch.dict(os.environ, {"PDR_LEGACY_DB_CONTROL": "rds:pdr-sim-legacy", "PDR_DEPLOYMENT_ID": ""}), \
                self.assertRaises(ConfigError):
            failures.legacy_outage("stop", "payer-legacy-db", rds=self.rds)

    def test_a_state_never_reached_is_a_failure(self):
        self.instance("pdr-sim-legacy", {"pdr:project": "payer-data-readiness", "pdr:deployment-id": "sim-0001"})
        with mock.patch.dict(os.environ, {"PDR_LEGACY_DB_CONTROL": "rds:pdr-sim-legacy"}), \
                mock.patch.object(failures, "WAIT_SECONDS", 0), \
                mock.patch.object(failures, "_instance", side_effect=lambda rds, i: {
                    "DBInstanceStatus": "stopping",
                    "DBInstanceArn": self.rds.describe_db_instances(DBInstanceIdentifier=i)["DBInstances"][0]["DBInstanceArn"]}):
            self.assertEqual(failures.legacy_outage("stop", "payer-legacy-db", rds=self.rds), 1)

    def test_only_the_legacy_database(self):
        with mock.patch.dict(os.environ, {"PDR_LEGACY_DB_CONTROL": "rds:pdr-sim-legacy"}):
            for verb, name in (("restart", "payer-legacy-db"), ("stop", "payer-lakehouse-catalog")):
                with self.assertRaises(ConfigError):
                    failures.legacy_outage(verb, name, rds=self.rds)


if __name__ == "__main__":
    unittest.main()
