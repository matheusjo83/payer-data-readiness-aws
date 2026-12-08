"""Slot check Lambda (ADR 0003): upstream's `cdc_legacy.py slot-status`, every 5 minutes, in the VPC.

The function runs upstream v3.5.0's own check (ingestion/cdc_legacy.check_slot with its default
threshold, 512 MB of retained WAL), unchanged: it reads only Postgres, so a stuck lakehouse cannot
delay the alert. A problem raises SlotAlert, so the Step Functions execution fails: the failed
execution is the alert, as a failed Airflow run is upstream.

The package (tools/lambda/build_slot_check.sh) holds upstream's ingestion/ modules, psycopg and
duckdb (imported by those modules, not used by the check) and pdr_adapters/environment.py.

Connection: LEGACY_PG_DSN. How the function obtains it on AWS is open decision A-27 (the Lambda
is in private subnets with no route to the Secrets Manager API; recommended: RDS IAM database
authentication, a token signed locally). Until then a missing DSN is a configuration error, not
a guess.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


class SlotAlert(Exception):
    """The replication slot needs attention (upstream's slot-status exit code 1)."""


def handler(event, context):
    if not os.environ.get("LEGACY_PG_DSN"):
        raise RuntimeError("LEGACY_PG_DSN is not set (the AWS connection method is decision A-27)")
    upstream = os.environ.get("PDR_UPSTREAM_INGESTION", os.path.join(HERE, "upstream", "ingestion"))
    for path in (upstream, HERE):
        if path not in sys.path:
            sys.path.insert(0, path)
    import cdc_legacy  # upstream's module; reads LEGACY_PG_DSN at import

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cdc_legacy.check_slot(cdc_legacy.DEFAULT_MAX_RETAINED_MB)
    result = {"exit_code": code, "threshold_mb": cdc_legacy.DEFAULT_MAX_RETAINED_MB,
              "output": out.getvalue().splitlines()}
    print(json.dumps(result))
    if code != 0:
        raise SlotAlert(json.dumps(result))
    return result
