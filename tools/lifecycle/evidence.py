"""Evidence export (ADR 0008, D-41, D-44, D-50): one package in upstream's format.

Upstream v3.6.0 defines the evidence package (scripts/evidence.py, "payer-data-readiness evidence
package 1"): manifest.json with every fact's provenance, results/, logs/, REPRODUCE.md,
LIMITATIONS.md and SHA256SUMS over every other file, nested packages included and verified in
turn. The AWS run's package is an outer package of that format (D-50):

    manifest.json     kind "aws-campaign": the AWS facts (where the run happened; task and instance
                      ARNs as digests, never as values), the memory facts the pipeline task recorded
                      (D-49), and for each nested package the SHA-256 of its manifest and its sums
    results/, logs/   this repository's files, sanitized (tools/security/sanitize.py) in place
    upstream-<name>/  upstream's packages, copied unchanged: verified first (their own sums and
                      manifest), and refused, not rewritten, if the sanitizer would change them
    SHA256SUMS        every file, the nested packages' included

The format is implemented here, not imported: the export runs without upstream's tree. CI runs
upstream's own `scripts/evidence.py verify` on the exported package (workflow lifecycle).
`verify` checks a copy downloaded outside the cloud; it must pass before Destroy may start.
The v0.4.0 sidecar, aws-facts.json, is retired: its facts are in the manifest (nothing read it
but the sums check).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

from tools.security.sanitize import Sanitizer

FORMAT = "payer-data-readiness evidence package 1"
MANIFEST = "manifest.json"
SUMS = "SHA256SUMS"
PROVENANCE = ("recorded", "from_logs", "derived_from_commit", "not_recorded")
KIND = "aws-campaign"


def digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fact(value, provenance: str, source: str | None = None) -> dict:
    """One fact, as upstream writes it: an unknown one is null and not_recorded."""
    if provenance not in PROVENANCE:
        raise ValueError(f"unknown provenance {provenance!r}")
    out = {"value": None if provenance == "not_recorded" else value, "provenance": provenance}
    if source:
        out["source"] = source
    return out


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


def write_sums(pkg: Path) -> None:
    """Every file but SHA256SUMS itself, a nested package's included (upstream's rule)."""
    files = sorted(n for n in (p.relative_to(pkg).as_posix() for p in pkg.rglob("*") if p.is_file()) if n != SUMS)
    (pkg / SUMS).write_text("".join(f"{sha256_file(pkg / f)}  {f}\n" for f in files))


def would_sanitize(pkg: Path) -> list[str]:
    """Files of a package the sanitizer would change (it is not allowed to: nested packages stay
    unchanged), with the kinds found; nothing is written."""
    found = []
    for p in sorted(x for x in pkg.rglob("*") if x.is_file()):
        try:
            text = p.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        s = Sanitizer()
        if s.text(text) != text:
            found.append(f"{p.relative_to(pkg).as_posix()} ({', '.join(sorted(s.report()['replacements']))})")
    return found


def child_record(pkg: Path) -> dict:
    manifest = json.loads((pkg / MANIFEST).read_text())
    return {"kind": manifest.get("kind"), "scenario": manifest.get("scenario"),
            "manifest_sha256": sha256_file(pkg / MANIFEST), "sums_sha256": sha256_file(pkg / SUMS)}


def package(out: Path, facts: dict, results: dict[str, Path | str | bytes], logs: dict[str, Path | str],
            nested: dict[str, Path], reproduce: str, limitations: list[str]) -> tuple[dict, list[str]]:
    """Writes the outer package; returns its manifest and the problems found (a nested package
    that fails verification or holds what the sanitizer would remove is left out and listed)."""
    shutil.rmtree(out, ignore_errors=True)
    (out / "results").mkdir(parents=True)
    (out / "logs").mkdir()
    for kind, files in (("results", results), ("logs", logs)):
        for name, src in sorted(files.items()):
            dest = out / kind / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(src, Path):
                shutil.copyfile(src, dest)
            else:
                dest.write_bytes(src if isinstance(src, bytes) else src.encode())
    (out / "REPRODUCE.md").write_text(reproduce.rstrip() + "\n")
    (out / "LIMITATIONS.md").write_text("# Limitations\n\n" + "".join(f"- {x}\n" for x in limitations))
    s, binary = Sanitizer(), []
    for p in sorted(x for x in out.rglob("*") if x.is_file()):
        if not s.file(p):
            binary.append(p.relative_to(out).as_posix())
    sanitized = {**s.report(), "binary_files_not_sanitized": binary}

    problems, children = [], {}
    for name, src in sorted(nested.items()):
        if not re.fullmatch(r"upstream-[\w.-]+", name):
            raise ValueError(f"nested package name {name!r}: expected upstream-<name>")
        found = verify(src)
        leaks = would_sanitize(src)
        if found or leaks:
            problems += [f"{name}: {p}" for p in found] + [f"{name}: would be sanitized: {x}" for x in leaks]
            continue
        shutil.copytree(src, out / name)
        children[name] = child_record(out / name)

    manifest = {"format": FORMAT, "kind": KIND, "facts": facts, "nested": children,
                "sanitized": sanitized, "problems_found": problems,
                "files": {"results": sorted(results), "logs": sorted(logs)}}
    (out / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    write_sums(out)
    return manifest, problems


def verify(pkg: Path, prefix: str = "") -> list[str]:
    """Upstream's checks (the files against SHA256SUMS, the manifest's format and each fact's
    provenance, each nested package in turn), and for an outer package the recorded hashes of
    its nested packages."""
    sums = pkg / SUMS
    if not sums.exists():
        return [f"{prefix}{SUMS} missing"]
    errors, listed = [], {}
    for line in sums.read_text().splitlines():
        m = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not m:
            return errors + [f"{prefix}{SUMS}: malformed line {line!r}"]
        listed[m.group(2)] = m.group(1)
    present = {p.relative_to(pkg).as_posix() for p in pkg.rglob("*") if p.is_file()} - {SUMS}
    errors += [f"{prefix}missing: {n}" for n in sorted(set(listed) - present)]
    errors += [f"{prefix}not in {SUMS}: {n}" for n in sorted(present - set(listed))]
    errors += [f"{prefix}checksum mismatch: {n}" for n in sorted(set(listed) & present)
               if sha256_file(pkg / n) != listed[n]]
    try:
        manifest = json.loads((pkg / MANIFEST).read_text())
    except (OSError, ValueError):
        return errors + [f"{prefix}no readable {MANIFEST}"]
    if manifest.get("format") != FORMAT:
        errors.append(f"{prefix}format {manifest.get('format')!r}, expected {FORMAT!r}")
    for name, f in (manifest.get("facts") or {}).items():
        if not isinstance(f, dict) or f.get("provenance") not in PROVENANCE:
            errors.append(f"{prefix}fact {name} has no known provenance")
        elif f["provenance"] == "not_recorded" and f.get("value") is not None:
            errors.append(f"{prefix}fact {name} is not recorded but has a value")
    subs = sorted(p.parent for p in pkg.glob(f"*/{MANIFEST}"))
    for sub in subs:
        errors += verify(sub, f"{prefix}{sub.name}/")
    if manifest.get("kind") == KIND:
        recorded = manifest.get("nested") or {}
        for sub in subs:
            if sub.name not in recorded:
                errors.append(f"{prefix}nested package {sub.name} not recorded in the manifest")
            elif (sub / SUMS).is_file() and child_record(sub) != recorded[sub.name]:
                errors.append(f"{prefix}nested package {sub.name} differs from its recorded hashes")
        errors += [f"{prefix}nested package {n} recorded but missing" for n in sorted(set(recorded) - {s.name for s in subs})]
    return errors
