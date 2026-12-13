"""Preflight (0.4-06, ADR 0008, D-38): every condition is checked and reported, each with its
own message; any failure blocks Deploy.

  1. release gate: the `aws` backend needs a release that is not blocked and permits cloud
     deployment (none before v0.8.0); the `fake` backend never deploys to a cloud;
  2. account and region: `aws` needs a real 12-digit account (not a documented placeholder);
     `fake` accepts only the placeholder, so it cannot be aimed at an account; the region must be
     the price snapshot's;
  3. estimate within authorization: the campaign's estimate (with contingency) within its
     allocation, and for `aws` within the release's authorized spend (USD 0 before v0.8.0);
  4. inputs verified: every file of the lock present with its SHA-256;
  5. no active campaign: the registry has no active deployment.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER_ACCOUNTS = {"1" * 12, "2" * 12}


if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.release import versions

CANDIDATE = versions.CANDIDATE
is_candidate = versions.is_candidate


def _candidate():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tools.release import candidate
    return candidate


def gate_condition(gates: dict, version: str, backend: str, campaign: str | None = None) -> tuple[bool, str]:
    if is_candidate(version):
        # B3 (D-89): an experimental candidate, admitted only for its listed campaigns
        if backend == "fake":
            return True, f"fake backend: nothing is deployed to a cloud (candidate {version})"
        if campaign is None:
            return False, f"candidate {version}: the campaign is needed to admit it"
        return _candidate().admission(gates, version, campaign)
    rel = next((r for r in gates["releases"] if r["version"] == version), None)
    if rel is None:
        return False, f"{version} is not in release-gates.json"
    if backend == "fake":
        return True, f"fake backend: nothing is deployed to a cloud ({version} status {rel['status']})"
    if rel["status"] == "blocked":
        return False, f"{version} is blocked in release-gates.json: deployment refused"
    if not rel.get("cloud_deployment_permitted"):
        return False, f"{version} does not permit cloud deployment (cloud_deployment_permitted: false)"
    return True, f"{version} permits cloud deployment"


def account_condition(account: str, region: str, backend: str, price_region: str) -> tuple[bool, str]:
    if region != price_region:
        return False, f"region {region} is not the price snapshot's region {price_region}"
    if not re.fullmatch(r"[0-9]{12}", account or ""):
        return False, "account must be 12 digits"
    if backend == "fake" and account not in PLACEHOLDER_ACCOUNTS:
        return False, "the fake backend accepts only a placeholder account, never a real one"
    if backend == "aws" and account in PLACEHOLDER_ACCOUNTS:
        return False, "a placeholder account cannot be deployed to"
    return True, f"{backend} backend, region {region}"


def estimate_condition(estimate: dict, campaign: str, gates: dict, version: str, backend: str) -> tuple[bool, str]:
    c = next((x for x in estimate["campaigns"] if x["id"] == campaign), None)
    if c is None:
        return False, f"campaign {campaign} is not in the cost model"
    total, alloc = c["total_with_contingency_usd"], c.get("allocation_usd")
    if alloc is None or total > alloc:
        return False, f"{campaign} estimate USD {total:.2f} exceeds its allocation USD {alloc}"
    if backend == "aws":
        rel = next((r for r in gates["releases"] + gates.get("candidates", []) if r["version"] == version), {})
        authorized = rel.get("max_authorized_aws_spend_usd")
        if authorized is None:
            return False, f"{version} has no recorded AWS spend authorization"
        if total > authorized:
            return False, f"{campaign} estimate USD {total:.2f} exceeds the USD {authorized:.2f} authorized for {version}"
    return True, f"{campaign} estimate USD {total:.2f} within allocation USD {alloc}"


def inputs_condition(directory: Path, lock: dict) -> tuple[bool, str]:
    missing, bad = [], []
    for name, sha in lock.items():
        p = directory / name
        if not p.is_file():
            missing.append(name)
        elif hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            bad.append(name)
    if missing or bad:
        return False, (f"{len(missing)} missing, {len(bad)} with a wrong SHA-256: "
                       + ", ".join((missing + bad)[:5]))
    return True, f"{len(lock)} input file(s) verified"


def registry_condition(registry) -> tuple[bool, str]:
    active = [d.deployment_id for d in registry.active()]
    if active:
        return False, f"another campaign is active: {', '.join(active)}"
    return True, "no active campaign"


def estimate_now() -> dict:
    """The estimate from the committed model and snapshot (cost/estimate.py)."""
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "estimate.json"
        subprocess.run([sys.executable, str(ROOT / "cost/estimate.py"), "--json", str(out)],
                       capture_output=True, text=True, check=False)
        return json.loads(out.read_text())


def run(version: str, backend: str, account: str, region: str, campaign: str, inputs_dir: Path, lock: dict,
        registry, gates: dict | None = None, estimate: dict | None = None) -> dict:
    gates = gates or json.loads((ROOT / "release-gates.json").read_text())
    price_region = json.loads((ROOT / "cost/prices.us-east-1.json").read_text())["region"]
    checks = {
        "release gate": gate_condition(gates, version, backend, campaign),
        "account and region": account_condition(account, region, backend, price_region),
        "estimate within authorization": estimate_condition(estimate or estimate_now(), campaign, gates, version, backend),
        "inputs verified": inputs_condition(inputs_dir, lock),
        "no active campaign": registry_condition(registry),
    }
    return {"ok": all(ok for ok, _ in checks.values()), "backend": backend, "version": version, "campaign": campaign,
            "conditions": [{"condition": k, "ok": ok, "message": m} for k, (ok, m) in checks.items()]}
