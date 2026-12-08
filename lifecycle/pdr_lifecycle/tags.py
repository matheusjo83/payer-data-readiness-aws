"""Tags and the deployment registry (ADR 0007, ADR 0008).

A resource belongs to a deployment only if BOTH tags match: pdr:project = payer-data-readiness
and pdr:deployment-id = the deployment. Untagged or differently tagged resources are foreign:
nothing here selects, lists or deletes them.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field

PROJECT_KEY = "pdr:project"
PROJECT = "payer-data-readiness"
DEPLOYMENT_KEY = "pdr:deployment-id"
EXPIRES_KEY = "pdr:expires-at"


def parse_time(value) -> dt.datetime | None:
    """ISO 8601 (Z or offset) to an aware datetime; None if absent or invalid."""
    if isinstance(value, dt.datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt.UTC)
    if not isinstance(value, str) or not value:
        return None
    try:
        t = dt.datetime.fromisoformat(value)  # Python 3.11+ accepts the Z suffix
    except ValueError:
        return None
    return t if t.tzinfo else None  # a naive expiry is ambiguous: treated as invalid


def belongs(tags: dict, deployment_id: str) -> bool:
    return tags.get(PROJECT_KEY) == PROJECT and tags.get(DEPLOYMENT_KEY) == deployment_id


@dataclass(frozen=True)
class Deployment:
    deployment_id: str
    region: str
    name_prefix: str  # pdr-<env>-<experiment>: only for kinds AWS cannot tag (RDS automated backups)
    expires_at: dt.datetime
    status: str = "active"  # active | destroyed | audited-clean


@dataclass
class Registry:
    """Written at deploy, read by the watchdog (ADR 0008); a JSON document."""
    deployments: list[Deployment] = field(default_factory=list)

    @classmethod
    def loads(cls, text: str) -> Registry:
        doc = json.loads(text)
        out = []
        for d in doc.get("deployments", []):
            exp = parse_time(d.get("expires_at"))
            if exp is None or d.get("project") != PROJECT:
                continue  # an entry without a valid expiry or for another project authorizes nothing
            out.append(Deployment(d["deployment_id"], d["region"], d["name_prefix"], exp, d.get("status", "active")))
        return cls(out)

    def dumps(self) -> str:
        return json.dumps({"deployments": [
            {"project": PROJECT, "deployment_id": d.deployment_id, "region": d.region, "name_prefix": d.name_prefix,
             "expires_at": d.expires_at.isoformat().replace("+00:00", "Z"), "status": d.status}
            for d in self.deployments]}, indent=2) + "\n"

    def get(self, deployment_id: str) -> Deployment | None:
        return next((d for d in self.deployments if d.deployment_id == deployment_id), None)

    def active(self) -> list[Deployment]:
        return [d for d in self.deployments if d.status == "active"]
