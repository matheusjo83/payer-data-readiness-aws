"""Evidence export (ADR 0008, D-41, D-44): AWS facts, sanitized files, SHA-256 sums.

Upstream v3.5.0 has no evidence package format (compatibility matrix: it arrives with v3.6.0
and is adopted in v0.5.0), so the AWS facts are a sidecar, `aws-facts.json`, never a re-made
upstream format. Every exported file is sanitized (tools/security/sanitize.py) before its
SHA-256 sum is taken; `verify` checks a copy downloaded outside the cloud against the sums,
which must pass before Destroy may start.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tools.security.sanitize import Sanitizer

SUMS = "SHA256SUMS"


def digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def aws_facts(resources, release: str, upstream: dict, region: str, deployment_id: str, images: dict) -> dict:
    """Facts about where the run happened; identifiers that would reveal an account (task and
    instance ARNs) are recorded as digests, never as values."""
    tasks = [r for r in resources if r.kind == "task"]
    dbs = [r for r in resources if r.kind == "db-instance"]
    return {"release": release, "upstream": upstream, "region": region, "deployment_id": deployment_id,
            "images": images,
            "tasks": [{"task_digest": digest(t.id), "cpu_units": t.attrs.get("cpu"), "memory_mb": t.attrs.get("memory_mb"),
                       "architecture": t.attrs.get("arch"), "platform_version": t.attrs.get("platform_version")}
                      for t in tasks],
            "databases": [{"instance_digest": digest(d.id), "class": d.attrs.get("class"),
                           "multi_az": d.attrs.get("multi_az"), "storage_gb": d.attrs.get("storage_gb"),
                           "engine_version": d.attrs.get("engine_version")} for d in dbs]}


def seal(directory: Path) -> dict:
    """Sanitize every file in place, then write SHA256SUMS; returns the sanitizer's counts."""
    s, binary = Sanitizer(), []
    files = sorted(p for p in directory.rglob("*") if p.is_file() and p.name != SUMS)
    for p in files:
        if not s.file(p):
            binary.append(str(p.relative_to(directory)))
    report = {**s.report(), "binary_files_not_sanitized": binary}
    (directory / "sanitize-report.json").write_text(json.dumps(report, indent=2) + "\n")
    files = sorted(p for p in directory.rglob("*") if p.is_file() and p.name != SUMS)
    (directory / SUMS).write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(directory)}\n"
                                          for p in files))
    return report


def verify(directory: Path) -> list[str]:
    sums = directory / SUMS
    if not sums.exists():
        return [f"{SUMS} missing"]
    errors, listed = [], set()
    for line in sums.read_text().splitlines():
        h, name = line.split("  ", 1)
        listed.add(name)
        p = directory / name
        if not p.exists():
            errors.append(f"missing: {name}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != h:
            errors.append(f"checksum mismatch: {name}")
    extra = {str(p.relative_to(directory)) for p in directory.rglob("*") if p.is_file()} - listed - {SUMS}
    errors += [f"not in {SUMS}: {n}" for n in sorted(extra)]
    return errors
