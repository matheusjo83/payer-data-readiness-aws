#!/usr/bin/env python3
"""A frozen Synthea dataset, checked before anything uses it (0.8-112, D-125).

    python tools/inputs/frozen_dataset.py --dir DATA --manifest manifest.json --sha256 MANIFEST_SHA256

The next campaign may read FHIR data the original project generated once, instead of generating it on AWS. That is another
mode of the experiment, never the same one: no time or cost of one mode is compared with the other's
(docs/30-object-storage-recovery.md, section 6). NOT ADOPTED: no campaign reads this yet.

The manifest is a provisional form (`pdr-frozen-dataset/1`): the original project defines the final one. It says how the data
was made (Synthea's version and JAR, its dependencies, seed, population, parameters, UTC), by whom (repository, commit,
workflow, run), and what it is (each file's SHA-256, size, resource type and number of resources, and the totals).

Refused: a manifest other than the one reviewed, by its SHA-256; a missing, extra, changed or linked file; a line that is not
a resource of the type its file declares, or a repeated id; and totals that do not add up. The signature of the provenance is not
verified here: `provenance` in the answer says "declared" until the publisher and its attestation exist.

Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath

SCHEMA, MODE = "pdr-frozen-dataset/1", "frozen-dataset"
HEX64, COMMIT = re.compile(r"[0-9a-f]{64}"), re.compile(r"[0-9a-f]{40}")


def _text(doc: object, *path: str) -> str:
    for key in path:
        doc = doc.get(key) if isinstance(doc, dict) else None
    return doc if isinstance(doc, str) else ""


def described(m: dict) -> list[str]:
    """What the manifest does not say, or says in a form that cannot be checked."""
    out = [f"schema must be {SCHEMA}"] if m.get("schema") != SCHEMA else []
    if m.get("mode") != MODE:
        out.append(f"mode must be {MODE}")
    for path in (("dataset", "name"), ("dataset", "version"), ("generator", "version"), ("provenance", "repository"),
                 ("provenance", "workflow"), ("provenance", "run")):
        if not _text(m, *path):
            out.append(f"{'.'.join(path)} is missing")
    for path in (("generator", "jar_sha256"), ("generator", "dependencies_sha256")):
        if not HEX64.fullmatch(_text(m, *path)):
            out.append(f"{'.'.join(path)} is not a SHA-256")
    if not COMMIT.fullmatch(_text(m, "provenance", "commit")):
        out.append("provenance.commit is not a full commit")
    parameters = m.get("parameters") if isinstance(m.get("parameters"), dict) else {}
    for key in ("seed", "clinician_seed", "population"):
        if not isinstance(parameters.get(key), int) or isinstance(parameters.get(key), bool):
            out.append(f"parameters.{key} is not a number")
    for key in ("reference_date", "end_date", "state", "city", "timezone"):
        if not parameters.get(key):
            out.append(f"parameters.{key} is missing")
    if parameters.get("timezone") not in (None, "", "UTC"):
        out.append("parameters.timezone must be UTC")
    try:
        if dt.datetime.fromisoformat(_text(m, "generated_at")).utcoffset() != dt.timedelta(0):
            out.append("generated_at must be in UTC")
    except ValueError:
        out.append("generated_at is not a time")
    return out


def content(path: Path, kind: str) -> tuple[int, list[str]]:
    """(resources, problems) of one NDJSON file."""
    ids: set[str] = set()
    n = 0
    with path.open("rb") as f:
        for n, line in enumerate(f, 1):
            try:
                r = json.loads(line)
                found, rid = r["resourceType"], r["id"]
            except (ValueError, KeyError, TypeError):
                return n, [f"line {n} is not a resource"]
            if found != kind:
                return n, [f"line {n} is a {str(found)[:40]}, not a {kind}"]
            if rid in ids:
                return n, [f"line {n} repeats an id"]
            ids.add(rid)
    return n, []


def check(folder: Path, manifest: bytes, reviewed_sha256: str) -> dict:
    digest = hashlib.sha256(manifest).hexdigest()
    if digest != reviewed_sha256:
        return {"ok": False, "problems": ["the manifest is not the one that was reviewed"]}
    try:
        m = json.loads(manifest)
        files = {f["path"]: f for f in m["files"]}
        if len(files) != len(m["files"]) or not files:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return {"ok": False, "problems": ["the manifest was not understood, lists nothing, or lists a file twice"]}
    problems = described(m)
    present = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_symlink() or not p.is_dir()}
    problems += [f"{p}: not in the manifest" for p in sorted(present - set(files))]
    totals = {"files": len(files), "bytes": 0, "resources": {}}
    for name, f in sorted(files.items()):
        path = folder / name
        if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts or path.is_symlink() or not path.is_file():
            problems.append(f"{name}: missing, a link, or outside the folder")
            continue
        size = path.stat().st_size
        with path.open("rb") as h:
            if size != f.get("bytes") or hashlib.file_digest(h, "sha256").hexdigest() != f.get("sha256"):
                problems.append(f"{name}: not the bytes of the manifest")
                continue
        n, bad = content(path, str(f.get("resource_type")))
        problems += [f"{name}: {b}" for b in bad]
        if not bad and n != f.get("resources"):
            problems.append(f"{name}: {n} resources, {f.get('resources')} in the manifest")
        totals["bytes"] += size
        totals["resources"][f.get("resource_type")] = totals["resources"].get(f.get("resource_type"), 0) + n
    if not problems and totals != m.get("totals"):
        problems.append("the totals are not those of the files")
    return {"ok": not problems, "mode": MODE, "manifest_sha256": digest, "dataset": m.get("dataset"), "totals": totals,
            "provenance": "declared", "problems": problems}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True, help="outside --dir")
    ap.add_argument("--sha256", required=True, help="of the reviewed manifest")
    a = ap.parse_args(argv)
    out = check(a.dir, a.manifest.read_bytes(), a.sha256)
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
