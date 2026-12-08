"""The legacy database outage of upstream's failure check (v3.7.0 item 9.4; A-48, D-64).

Upstream's fhir/failure_check.py stops and starts the legacy database container
(`docker stop|start payer-legacy-db`) while an export runs, and expects 503 with Retry-After
during the outage and the export completed after it. On the aws platform the docker shim hands
those two calls here; PDR_LEGACY_DB_CONTROL says what stands for the container:

  docker:<container>   the local adapted environment (tools/equivalence/bootstrap.sh): the
                       PostgreSQL container that plays RDS, stopped and started with Docker
  rds:<instance id>    an RDS instance: StopDBInstance / StartDBInstance, each waited for
                       (stopped, available), so the call returns as `docker stop|start` does,
                       once the database is down or accepting connections again. Only an
                       instance tagged pdr:project = payer-data-readiness and pdr:deployment-id =
                       PDR_DEPLOYMENT_ID is touched.

The rds backend is validated against the fake cloud only (moto); whether real RDS stops and
starts within the check's own waits (upstream waits 120 s for the database to answer, and up to
180 s for the export) is for the authorized smoke test: an RDS stop or start usually takes
minutes (hypothesis, not measured here). Unset: refused, as every unmapped docker call is.
"""

from __future__ import annotations

import os
import subprocess
import time

from .common import ConfigError, log_call

# The same tags as lifecycle/pdr_lifecycle/tags.py (ADR 0007), checked equal by the tests.
PROJECT_KEY, PROJECT, DEPLOYMENT_KEY = "pdr:project", "payer-data-readiness", "pdr:deployment-id"
LEGACY_CONTAINER = "payer-legacy-db"  # upstream fhir/failure_check.py LEGACY_DB
WAIT_SECONDS = int(os.environ.get("PDR_RDS_WAIT_SECONDS", "1800"))
POLL_SECONDS = float(os.environ.get("PDR_RDS_POLL_SECONDS", "15"))


def control() -> tuple[str, str]:
    spec = os.environ.get("PDR_LEGACY_DB_CONTROL", "")
    kind, _, target = spec.partition(":")
    if kind not in ("docker", "rds") or not target:
        raise ConfigError("legacy database outage: set PDR_LEGACY_DB_CONTROL to docker:<container> or "
                          "rds:<instance id> (upstream's failure check, item 9.4)")
    return kind, target


def legacy_outage(verb: str, container: str, real_docker=None, rds=None) -> int:
    """`docker stop|start payer-legacy-db` on the aws platform. Returns the exit code."""
    if verb not in ("stop", "start") or container != LEGACY_CONTAINER:
        raise ConfigError(f"docker {verb} {container}: only stop and start of {LEGACY_CONTAINER} are mapped")
    kind, target = control()
    log_call({"backend": kind, "op": f"legacy-{verb}", "target": target if kind == "docker" else "rds-instance"})
    if kind == "docker":
        return subprocess.run([real_docker or "docker", verb, target], capture_output=True, text=True).returncode
    return rds_outage(verb, target, rds)


def rds_client():
    import boto3
    return boto3.client("rds")


def _instance(rds, instance_id: str) -> dict:
    return rds.describe_db_instances(DBInstanceIdentifier=instance_id)["DBInstances"][0]


def _owned(rds, db: dict) -> bool:
    deployment = os.environ.get("PDR_DEPLOYMENT_ID", "")
    tags = {t["Key"]: t["Value"] for t in rds.list_tags_for_resource(ResourceName=db["DBInstanceArn"])["TagList"]}
    return bool(deployment) and tags.get(PROJECT_KEY) == PROJECT and tags.get(DEPLOYMENT_KEY) == deployment


def _wait(rds, instance_id: str, status: str) -> bool:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        if _instance(rds, instance_id)["DBInstanceStatus"] == status:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_SECONDS)


def rds_outage(verb: str, instance_id: str, rds=None) -> int:
    rds = rds or rds_client()
    db = _instance(rds, instance_id)
    if not _owned(rds, db):
        raise ConfigError(f"rds instance {instance_id}: not tagged for this project and deployment "
                          "(PDR_DEPLOYMENT_ID): refused")
    if verb == "stop":
        rds.stop_db_instance(DBInstanceIdentifier=instance_id)
        done = _wait(rds, instance_id, "stopped")
    else:
        rds.start_db_instance(DBInstanceIdentifier=instance_id)
        done = _wait(rds, instance_id, "available")
    log_call({"backend": "rds", "op": f"legacy-{verb}-done", "reached": done})
    return 0 if done else 1
