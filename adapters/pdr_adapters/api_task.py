"""The API task's containers on ECS, for the docker calls of upstream's API checks (A-57, D-68).

Upstream v3.8.0 and v3.9.0 reach the API containers through `docker` in two steps of their CI:

  fhir/security_check.py  docker restart payer-fhir-auth                  (keys kept across a restart)
                          docker exec payer-fhir-auth python -I /opt/auth/server.py --rotate-key
                          docker ps --format {{.Names}} --filter name=payer-
                          docker logs <each name listed>                  (no token in any log)
  fhir/publish_check.py   docker restart payer-fhir-server payer-fhir-server-provider

Locally (PDR_SERVICES_BACKEND=docker) the shim passes these exact calls to the local engine. On ECS
(PDR_API_CONTROL=ecs:<cluster>/<service>, the API family's service) they become:

  ps        the upstream names of the containers of the service's running task (its task
            definition's containers, mapped back through CONTAINERS), one per line
  logs      every event of that container's CloudWatch log streams (awslogs: <prefix>/<container>/
            <task id>), oldest first, all tasks of the service, as `docker logs` keeps a restarted
            container's earlier output. PDR_API_LOG_GROUP, PDR_API_LOG_PREFIX (default api)
  restart   the running task stopped and the service's replacement waited for (RUNNING): ECS
            cannot restart one container of a task, so every container of the API family
            restarts, more than upstream's restart of one or two containers (recorded per call)
  exec      only the key rotation, as a one-off task of a task definition whose command is fixed
            (PDR_AUTH_ROTATE_TASK_DEFINITION; no overrides), waited for and judged by its exit code;
            network from PDR_API_SUBNETS and PDR_API_SECURITY_GROUPS (comma-separated)

Validated against the fake cloud (moto) only: the calls and their parameters. Not verifiable
without AWS (to record in the smoke test): how long the service takes to replace a stopped task
and whether its health checks pass in upstream's waits; how soon a container's output reaches
CloudWatch Logs (delivery is asynchronous: the log check could read before the last lines
arrive); the IAM permissions (ecs:ListTasks, DescribeTasks, DescribeTaskDefinition, StopTask,
RunTask and iam:PassRole for the rotation task, logs:DescribeLogStreams, GetLogEvents), a
protected scope.
"""

from __future__ import annotations

import os
import sys
import time

from .common import ConfigError, log_call

# Upstream docker-compose.yml container_name -> service name (the API task's container name).
CONTAINERS = {
    "payer-fhir-server": "fhir-server",
    "payer-fhir-server-provider": "fhir-server-provider",
    "payer-fhir-auth": "fhir-auth",
    "payer-fhir-gateway-patient": "fhir-gateway-patient",
    "payer-fhir-gateway": "fhir-gateway",
    "payer-fhir-gateway-expiry": "fhir-gateway-expiry",
}
AUTH_CONTAINER = "payer-fhir-auth"
ROTATE_ARGV = ["python", "-I", "/opt/auth/server.py", "--rotate-key"]
PS_ARGS = ["--format", "{{.Names}}", "--filter", "name=payer-"]
WAIT_SECONDS = int(os.environ.get("PDR_API_WAIT_SECONDS", "900"))
POLL_SECONDS = float(os.environ.get("PDR_API_POLL_SECONDS", "10"))


def control() -> tuple[str, str] | None:
    """(cluster, service) when PDR_API_CONTROL=ecs:<cluster>/<service>; None when unset."""
    spec = os.environ.get("PDR_API_CONTROL", "")
    if not spec:
        return None
    kind, _, rest = spec.partition(":")
    cluster, _, service = rest.partition("/")
    if kind != "ecs" or not cluster or not service:
        raise ConfigError("PDR_API_CONTROL: expected ecs:<cluster>/<service>")
    return cluster, service


def clients():
    import boto3
    return boto3.client("ecs"), boto3.client("logs")


def running_task(ecs, cluster: str, service: str) -> dict:
    arns = ecs.list_tasks(cluster=cluster, serviceName=service, desiredStatus="RUNNING")["taskArns"]
    tasks = [t for t in (ecs.describe_tasks(cluster=cluster, tasks=arns)["tasks"] if arns else [])
             if t.get("lastStatus") == "RUNNING"]
    if len(tasks) != 1:
        raise ConfigError(f"service {service}: expected one running task, found {len(tasks)}")
    return tasks[0]


def ps(ecs, cluster: str, service: str) -> list[str]:
    task = running_task(ecs, cluster, service)
    names = {c["name"] for c in ecs.describe_task_definition(
        taskDefinition=task["taskDefinitionArn"])["taskDefinition"]["containerDefinitions"]}
    upstream = sorted(n for n, c in CONTAINERS.items() if c in names)
    log_call({"backend": "ecs", "op": "ps", "containers": len(upstream)})
    return upstream


def logs(name: str, logs_client) -> list[str]:
    if name not in CONTAINERS:
        raise ConfigError(f"docker logs {name}: not a container of the API task")
    group = os.environ.get("PDR_API_LOG_GROUP", "")
    if not group:
        raise ConfigError("docker logs on ECS: set PDR_API_LOG_GROUP")
    prefix = f"{os.environ.get('PDR_API_LOG_PREFIX', 'api')}/{CONTAINERS[name]}/"
    streams, token = [], None
    while True:
        page = logs_client.describe_log_streams(logGroupName=group, logStreamNamePrefix=prefix,
                                                **({"nextToken": token} if token else {}))
        streams += page["logStreams"]
        token = page.get("nextToken")
        if not token:
            break
    events = []
    for stream in streams:
        forward = None
        while True:
            page = logs_client.get_log_events(logGroupName=group, logStreamName=stream["logStreamName"],
                                              startFromHead=True, **({"nextToken": forward} if forward else {}))
            events += [(e["timestamp"], e["message"]) for e in page["events"]]
            if page.get("nextForwardToken") in (None, forward):
                break
            forward = page["nextForwardToken"]
    log_call({"backend": "ecs-logs", "op": "logs", "container": CONTAINERS[name], "streams": len(streams),
              "events": len(events)})
    if not streams:
        raise ConfigError(f"docker logs {name}: no log stream under {prefix}")
    return [m for _, m in sorted(events, key=lambda e: e[0])]


def restart(names: list[str], ecs, cluster: str, service: str, sleep=time.sleep) -> int:
    unknown = [n for n in names if n not in CONTAINERS]
    if not names or unknown:
        raise ConfigError(f"docker restart {' '.join(unknown or names)}: not a container of the API task")
    old = running_task(ecs, cluster, service)["taskArn"]
    ecs.stop_task(cluster=cluster, task=old, reason="pdr: docker restart " + " ".join(names))
    log_call({"backend": "ecs", "op": "restart", "containers": names,
              "scope": "task replacement: every container of the API family restarts"})
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            if running_task(ecs, cluster, service)["taskArn"] != old:
                return 0
        except ConfigError:
            pass  # none or two running while the service replaces the task
        sleep(POLL_SECONDS)
    log_call({"backend": "ecs", "op": "restart-timeout", "seconds": WAIT_SECONDS})
    return 1


def rotate(argv: list[str], ecs, cluster: str, sleep=time.sleep) -> int:
    if argv != ROTATE_ARGV:
        raise ConfigError(f"docker exec {AUTH_CONTAINER}: only the key rotation is mapped")
    definition = os.environ.get("PDR_AUTH_ROTATE_TASK_DEFINITION", "")
    subnets = [s for s in os.environ.get("PDR_API_SUBNETS", "").split(",") if s]
    groups = [s for s in os.environ.get("PDR_API_SECURITY_GROUPS", "").split(",") if s]
    if not definition or not subnets:
        raise ConfigError("key rotation on ECS: set PDR_AUTH_ROTATE_TASK_DEFINITION and PDR_API_SUBNETS")
    task = ecs.run_task(cluster=cluster, taskDefinition=definition, launchType="FARGATE", count=1,
                        startedBy="pdr-auth-rotate",
                        networkConfiguration={"awsvpcConfiguration": {
                            "subnets": subnets, "securityGroups": groups, "assignPublicIp": "DISABLED"}})["tasks"][0]
    log_call({"backend": "ecs", "op": "rotate-key", "task_definition": definition.rsplit("/", 1)[-1]})
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        done = ecs.describe_tasks(cluster=cluster, tasks=[task["taskArn"]])["tasks"][0]
        if done.get("lastStatus") == "STOPPED":
            codes = [c.get("exitCode") for c in done.get("containers", [])]
            log_call({"backend": "ecs", "op": "rotate-key-done", "exit_codes": codes})
            return 0 if codes and all(c == 0 for c in codes) else 1
        sleep(POLL_SECONDS)
    return 1


def handle(cmd: str, rest: list[str], cluster: str, service: str, ecs=None, logs_client=None) -> int | None:
    """The ECS form of an API container call; None when the call is not one of upstream's."""
    if cmd == "ps" and rest == PS_ARGS:
        ecs = ecs or clients()[0]
        print("\n".join(ps(ecs, cluster, service)))
        return 0
    if cmd == "logs" and len(rest) == 1 and not rest[0].startswith("-"):
        logs_client = logs_client or clients()[1]
        out = logs(rest[0], logs_client)
        sys.stdout.write("".join(m if m.endswith("\n") else m + "\n" for m in out))
        return 0
    if cmd == "restart" and rest and all(n in CONTAINERS for n in rest):
        return restart(rest, ecs or clients()[0], cluster, service)
    if cmd == "exec" and rest[:1] == [AUTH_CONTAINER]:
        if rest[1:] != ROTATE_ARGV:
            raise ConfigError(f"docker exec {AUTH_CONTAINER}: only the key rotation is mapped")
        return rotate(rest[1:], ecs or clients()[0], cluster)
    return None
