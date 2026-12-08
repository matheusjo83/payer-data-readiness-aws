"""Watchdog Lambda (ADR 0008), stub for AWS v0.2.0.

The real watchdog (v0.4.0) lists resources tagged pdr:project=payer-data-readiness whose
pdr:expires-at has passed, exports what evidence it can, and destroys them. This stub only logs
and returns an empty action list: it imports no AWS SDK and cannot delete anything. The hourly
schedule that invokes it is disabled until v0.4.0.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event, context):  # noqa: ARG001 - Lambda signature
    result = {"dry_run": True, "actions": [], "note": "stub: watchdog logic arrives in AWS v0.4.0"}
    logger.info(json.dumps(result))
    return result
