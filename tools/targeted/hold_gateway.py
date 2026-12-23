"""Run upstream's FHIR gateway unchanged and stop it at one chosen point of an export (D-111).

Runs inside the gateway's container in place of `gateway.py`. Upstream's file is loaded as it is; two of its calls
are wrapped so that, when the driver has armed a point, the gateway announces it and waits there to be killed:

  before    the export request is ready and has not been sent to the FHIR server
  between   the FHIR server has accepted the export; the gateway has not recorded its address
  after     the address is recorded in the job store

A point is taken once: the restarted gateway finds nothing armed and behaves as upstream's. No network element is
added, so the path to the FHIR server is the one under test. Standard library only.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import sys
import threading
from pathlib import Path

HOLD = Path(os.environ.get("PDR_HOLD_DIR", "/run/pdr-hold"))
GATEWAY = Path(os.environ.get("PDR_HOLD_GATEWAY", "/opt/gateway/gateway.py"))
POINTS = ("before", "between", "after")


def event(**fields) -> None:
    line = json.dumps({"at": dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds"), **fields})
    print(f"pdr-hold {line}", flush=True)
    with (HOLD / "events.jsonl").open("a") as f:
        f.write(line + "\n")


def hold(point: str, **fields) -> None:
    """Announce the point and never return, if it is the one armed. Only the first caller takes it."""
    arm = HOLD / "arm"
    try:
        if arm.read_text().strip() != point:
            return
        arm.rename(HOLD / "taken")
    except FileNotFoundError:
        return
    event(event="reached", point=point, **fields)
    threading.Event().wait()


def wrap(gateway) -> None:
    request, record = gateway.Upstream.request, gateway.export_jobs.JobStore.set

    def held_request(self, method, path_or_url, *args, **kwargs):
        starts = method == "GET" and "/$export?" in path_or_url
        if starts:
            hold("before")
        answer = request(self, method, path_or_url, *args, **kwargs)
        if starts:
            hold("between", status=answer[0], accepted=bool(answer[1].get("Content-Location")))
        return answer

    def held_record(self, job_id, **values):
        record(self, job_id, **values)
        if "upstream_poll" in values:
            hold("after", job=job_id)

    gateway.Upstream.request, gateway.export_jobs.JobStore.set = held_request, held_record


def main() -> None:
    sys.path.insert(0, str(GATEWAY.parent))
    spec = importlib.util.spec_from_file_location("gateway", GATEWAY)
    gateway = importlib.util.module_from_spec(spec)
    sys.modules["gateway"] = gateway
    spec.loader.exec_module(gateway)
    wrap(gateway)
    event(event="started")
    gateway.main()


if __name__ == "__main__":
    main()
