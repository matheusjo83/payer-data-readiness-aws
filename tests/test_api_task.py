"""The ECS form of upstream's API container calls (A-57, D-68), against the fake cloud (moto).

What moto validates: the ECS and CloudWatch Logs calls and their parameters. What it does not do:
a service's scheduler replacing a stopped task (simulated here by a wrapper that starts the
replacement, as the service would) or the delivery delay of awslogs; both need the smoke test.
Skipped without moto and boto3 (tools/requirements-dev.txt; the CI job with moto runs it).
"""

from __future__ import annotations

import io
import os
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))

try:
    import boto3
    from moto import mock_aws
except ImportError:  # pragma: no cover - the unit job without development dependencies
    mock_aws = None

from pdr_adapters import api_task
from pdr_adapters.common import ConfigError

REGION = "us-east-1"
CONTAINERS = ["fhir-server", "fhir-server-provider", "fhir-auth", "fhir-gateway-patient", "fhir-gateway",
              "fhir-gateway-expiry"]


class Scheduler:
    """The ECS client, plus what the service's scheduler does after StopTask: start a replacement."""

    def __init__(self, ecs, start):
        self._ecs, self._start = ecs, start
        self.stopped = []

    def __getattr__(self, name):
        return getattr(self._ecs, name)

    def stop_task(self, **kw):
        out = self._ecs.stop_task(**kw)
        self.stopped.append(kw["task"])
        self._start()
        return out


@unittest.skipIf(mock_aws is None, "needs moto and boto3")
class ApiTaskTest(unittest.TestCase):
    def setUp(self):
        self.aws = mock_aws()
        self.aws.start()
        # moto advances a task's status on every DescribeTasks (RUNNING, DEACTIVATING, ...); here a
        # task stays RUNNING until it is stopped, as a service's task does.
        from moto.moto_api import state_manager
        state_manager.set_transition(model_name="ecs::task", transition={"progression": "manual", "times": 10**9})
        self.env = mock.patch.dict(os.environ, {
            "AWS_DEFAULT_REGION": REGION, "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
            "PDR_API_LOG_GROUP": "pdr-api", "PDR_API_LOG_PREFIX": "api"})
        self.env.start()
        self.ecs = boto3.client("ecs", region_name=REGION)
        self.logs = boto3.client("logs", region_name=REGION)
        ec2 = boto3.client("ec2", region_name=REGION)
        vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
        self.subnet = ec2.create_subnet(VpcId=vpc, CidrBlock="10.0.1.0/24")["Subnet"]["SubnetId"]
        self.ecs.create_cluster(clusterName="pdr")
        self.api_def = self.ecs.register_task_definition(
            family="pdr-api", networkMode="awsvpc", requiresCompatibilities=["FARGATE"], cpu="4096", memory="8192",
            containerDefinitions=[{"name": n, "image": "img", "essential": True, "memory": 512}
                                  for n in [*CONTAINERS, "fhir-outage-proxy"]])["taskDefinition"]["taskDefinitionArn"]
        self.rotate_def = self.ecs.register_task_definition(
            family="pdr-auth-rotate", networkMode="awsvpc", requiresCompatibilities=["FARGATE"], cpu="256",
            memory="512", containerDefinitions=[{"name": "fhir-auth", "image": "img", "essential": True, "memory": 512,
                                                 "command": api_task.ROTATE_ARGV}])["taskDefinition"]["taskDefinitionArn"]
        self.ecs.create_service(cluster="pdr", serviceName="api", taskDefinition=self.api_def, desiredCount=1,
                                launchType="FARGATE",
                                networkConfiguration={"awsvpcConfiguration": {"subnets": [self.subnet]}})
        self.first = self.start_service_task()

    def tearDown(self):
        from moto.moto_api import state_manager
        state_manager.unset_transition(model_name="ecs::task")
        self.env.stop()
        self.aws.stop()

    def start_service_task(self) -> str:
        return self.ecs.run_task(cluster="pdr", taskDefinition=self.api_def, launchType="FARGATE", group="service:api",
                                 startedBy="ecs-svc/1",
                                 networkConfiguration={"awsvpcConfiguration": {"subnets": [self.subnet]}}
                                 )["tasks"][0]["taskArn"]

    def test_ps_lists_upstream_names_of_the_api_containers(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(api_task.handle("ps", api_task.PS_ARGS, "pdr", "api", ecs=self.ecs), 0)
        self.assertEqual(out.getvalue().split(), sorted(api_task.CONTAINERS))  # the proxy is not upstream's

    def test_logs_read_every_stream_of_the_container_in_time_order(self):
        self.logs.create_log_group(logGroupName="pdr-api")
        now = int(time.time() * 1000)
        for stream, events in (("api/fhir-auth/old", [(now - 2000, "first"), (now - 1000, "second")]),
                               ("api/fhir-auth/new", [(now, "after the restart")]),
                               ("api/fhir-gateway/x", [(now, "not this container")])):
            self.logs.create_log_stream(logGroupName="pdr-api", logStreamName=stream)
            self.logs.put_log_events(logGroupName="pdr-api", logStreamName=stream,
                                     logEvents=[{"timestamp": t, "message": m} for t, m in events])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(api_task.handle("logs", ["payer-fhir-auth"], "pdr", "api", logs_client=self.logs), 0)
        self.assertEqual(out.getvalue(), "first\nsecond\nafter the restart\n")

    def test_logs_without_a_stream_fail(self):
        self.logs.create_log_group(logGroupName="pdr-api")
        with self.assertRaises(ConfigError):
            api_task.logs("payer-fhir-auth", self.logs)

    def test_restart_replaces_the_task(self):
        ecs = Scheduler(self.ecs, self.start_service_task)
        code = api_task.restart(["payer-fhir-server", "payer-fhir-server-provider"], ecs, "pdr", "api",
                                sleep=lambda _s: None)
        self.assertEqual(code, 0)
        self.assertEqual(ecs.stopped, [self.first])
        self.assertNotEqual(api_task.running_task(self.ecs, "pdr", "api")["taskArn"], self.first)

    def test_restart_times_out_without_a_replacement(self):
        with mock.patch.object(api_task, "WAIT_SECONDS", 0):
            self.assertEqual(api_task.restart(["payer-fhir-auth"], self.ecs, "pdr", "api", sleep=lambda _s: None), 1)

    def test_restart_of_other_containers_refused(self):
        with self.assertRaises(ConfigError):
            api_task.restart(["payer-legacy-db"], self.ecs, "pdr", "api")
        self.assertIsNone(api_task.handle("restart", ["payer-legacy-db"], "pdr", "api", ecs=self.ecs))

    def test_rotation_runs_the_fixed_task_definition_without_overrides(self):
        calls = []
        real = self.ecs.run_task

        def run_task(**kw):
            calls.append(kw)
            return real(**kw)

        with mock.patch.dict(os.environ, {"PDR_AUTH_ROTATE_TASK_DEFINITION": self.rotate_def,
                                          "PDR_API_SUBNETS": self.subnet}), \
                mock.patch.object(self.ecs, "run_task", side_effect=run_task):
            def sleep(_s):  # the task finishes: moto leaves it RUNNING until stopped
                for t in self.ecs.list_tasks(cluster="pdr", startedBy="pdr-auth-rotate")["taskArns"]:
                    self.ecs.stop_task(cluster="pdr", task=t, reason="finished")

            self.assertEqual(api_task.rotate(api_task.ROTATE_ARGV, self.ecs, "pdr", sleep=sleep), 0)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("overrides", calls[0])
        self.assertEqual(calls[0]["taskDefinition"], self.rotate_def)

    def test_rotation_only(self):
        with self.assertRaises(ConfigError):
            api_task.rotate(["python", "-c", "print(1)"], self.ecs, "pdr")

    def test_control_parsing(self):
        with mock.patch.dict(os.environ, {"PDR_API_CONTROL": "ecs:pdr/api"}):
            self.assertEqual(api_task.control(), ("pdr", "api"))
        with mock.patch.dict(os.environ, {"PDR_API_CONTROL": "docker:x"}), self.assertRaises(ConfigError):
            api_task.control()


if __name__ == "__main__":
    unittest.main()
