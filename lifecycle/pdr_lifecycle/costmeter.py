"""Cost meter (02-cost-estimate.md §3, D-43): estimated campaign spend while it runs.

Every check adds, for each resource of the deployment, its cost from where it was last accounted
for (or its start) to now (or its stop), at gross list prices from the committed price snapshot;
the ledger keeps the running total, so tasks that ECS no longer lists still count. A resource
whose start time is unknown is accounted from the deployment's start (an overestimate, never an
underestimate). Fargate per second (one-minute minimum); hourly-priced resources by started hour.

State: normal below USD 20, `restricted` from USD 20 (optional steps skipped), `shutdown` from
USD 35 (evidence export, then destroy), thresholds from cost/cost-model.json. An estimate: the
billing alerts confirm it; reconciliation compares it with the bill.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

from .inventory import Resource

FARGATE_MIN_SECONDS = 60
GB_MONTH_HOURS = 730


@dataclass
class Ledger:
    deployment_id: str
    started_at: str
    accounted_until: dict = field(default_factory=dict)  # resource key -> ISO time
    total_usd: float = 0.0
    lines: dict = field(default_factory=dict)  # price key -> USD
    checks: int = 0


def _hours(a: dt.datetime, b: dt.datetime) -> float:
    return max((b - a).total_seconds(), 0) / 3600


def resource_cost(r: Resource, start: dt.datetime, end: dt.datetime, first: bool, prices: dict) -> dict[str, float]:
    """USD per price key for r between start and end."""
    p = lambda k: prices[k]["usd"]
    h = _hours(start, end)
    if r.kind == "task":
        secs = max(h * 3600, FARGATE_MIN_SECONDS if first else 0)
        arch = "arm" if r.attrs.get("arch") == "arm" else "x86"
        return {f"fargate.{arch}.vcpu_hour": secs / 3600 * r.attrs.get("cpu", 0) / 1024 * p(f"fargate.{arch}.vcpu_hour"),
                f"fargate.{arch}.gb_hour": secs / 3600 * r.attrs.get("memory_mb", 0) / 1024 * p(f"fargate.{arch}.gb_hour")}
    hourly = math.ceil(h) if first else h  # partial first hour billed whole
    if r.kind == "db-instance":
        az = "multi-az" if r.attrs.get("multi_az") else "single-az"
        key = f"rds.pg.{r.attrs.get('class')}.{az}.hour"
        storage = f"rds.pg.gp3.{'multi_az' if r.attrs.get('multi_az') else 'single_az'}.gb_month"
        if key not in prices:
            raise KeyError(f"no price for {key}: instance class outside the allowlist")
        return {key: hourly * p(key), storage: h * (r.attrs.get("storage_gb") or 0) * p(storage) / GB_MONTH_HOURS}
    if r.kind == "nat-gateway":
        return {"vpc.nat_gateway.hour": hourly * p("vpc.nat_gateway.hour")}
    if r.kind == "vpc-endpoint" and (r.attrs.get("type") or "").lower() == "interface":
        n = max(r.attrs.get("subnets") or 1, 1)  # one endpoint ENI per AZ
        return {"vpc.interface_endpoint.hour": hourly * n * p("vpc.interface_endpoint.hour")}
    if r.kind == "load-balancer":
        return {"elb.alb.hour": hourly * p("elb.alb.hour")}
    if r.kind == "elastic-ip":
        return {"vpc.public_ipv4.in_use.hour": hourly * p("vpc.public_ipv4.in_use.hour")}
    if r.kind == "bucket":
        return {"s3.standard.gb_month_first_50tb": h * r.attrs.get("bytes", 0) / 2**30 * p("s3.standard.gb_month_first_50tb")
                / GB_MONTH_HOURS}
    if r.kind == "secret":
        return {"secretsmanager.secret.month": h * p("secretsmanager.secret.month") / GB_MONTH_HOURS}
    if r.kind == "ebs-volume":
        return {"ebs.gp3.gb_month": h * (r.attrs.get("size_gb") or 0) * p("ebs.gp3.gb_month") / GB_MONTH_HOURS}
    return {}  # no running charge modelled (VPC, subnets, groups, log groups: usage-priced, small)


def check(ledger: Ledger, resources: list[Resource], now: dt.datetime, prices: dict, thresholds: dict) -> dict:
    deployment_start = dt.datetime.fromisoformat(ledger.started_at)
    for r in resources:
        k = r.key()
        last = ledger.accounted_until.get(k)
        start = dt.datetime.fromisoformat(last) if last else (r.started_at or deployment_start)
        end = min(now, r.stopped_at) if r.stopped_at else now
        if r.state in ("STOPPED", "deleted") and not r.stopped_at and last:
            continue  # already accounted up to when it was last seen running
        if end <= start and last:
            continue
        for line, usd in resource_cost(r, start, max(end, start), last is None, prices).items():
            ledger.lines[line] = ledger.lines.get(line, 0.0) + usd
            ledger.total_usd += usd
        ledger.accounted_until[k] = max(end, start).isoformat()
    ledger.checks += 1
    total = round(ledger.total_usd, 4)
    state = ("shutdown" if total >= thresholds["shutdown"] else
             "restricted" if total >= thresholds["restricted"] else "normal")
    return {"deployment_id": ledger.deployment_id, "at": now.isoformat(), "estimated_usd": total, "state": state,
            "thresholds_usd": thresholds, "lines_usd": {k: round(v, 4) for k, v in sorted(ledger.lines.items())},
            "basis": "gross list prices, committed price snapshot; estimate"}


def thresholds_from(model: dict) -> dict:
    b = model["budget"]
    return {"restricted": b["suspend_optional_at_usd"], "shutdown": b["preventive_shutdown_at_estimated_usd"]}
