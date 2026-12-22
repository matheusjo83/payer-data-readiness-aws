#!/usr/bin/env python3
"""The C1 workload's external inputs, from their fixed sources to the deployment's input bucket (0.8-24).

  fetch    every file of campaign-inputs.lock.json, checked by size and SHA-256 (deploy, before any
           resource exists: a missing or changed file costs nothing)
  upload   the files, then their manifest, under staged/<deployment id>/ (deploy, after the apply);
           S3 computes each SHA-256 itself and refuses a body that differs
  verify   the manifest and every object's S3 checksum against the lock (smoke, before the first
           state machine starts: without its inputs the workload is never started)

`pdr-step` checks each file once more before a step uses it (adapters/pdr_adapters/inputs.py).
The objects are removed with the bucket (force_destroy).

    python tools/inputs/campaign.py --dir DIR      # fetch and check only; no AWS call
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.inputs import stage

LOCK = ROOT / "tools" / "inputs" / "campaign-inputs.lock.json"
SCHEMA = "pdr-campaign-inputs/1"


class InputError(RuntimeError):
    """An input is missing or is not the locked one; the message names it."""


def lock(path: Path = LOCK) -> dict:
    doc = json.loads(path.read_text())
    if doc.get("schema") != SCHEMA or not doc.get("files"):
        raise InputError(f"{path.name}: not a {SCHEMA} lock with files")
    return doc["files"]


def prefix(deployment_id: str) -> str:
    """The key prefix PDR_INPUTS names (infra/terraform/roots/campaign/main.tf)."""
    return f"staged/{deployment_id}/"


def manifest(files: dict) -> bytes:
    """manifest.json as pdr-step reads it: the lock's entries, so provenance travels with the files."""
    return (json.dumps({"schema_version": 1, "files": files}, indent=1, sort_keys=True) + "\n").encode()


def check(key: str, entry: dict, data: bytes) -> None:
    digest = hashlib.sha256(data).hexdigest()
    if len(data) != entry["bytes"] or digest != entry["sha256"]:
        raise InputError(f"{key}: {len(data)} bytes, SHA-256 {digest}; the lock has {entry['bytes']}, {entry['sha256']}")


def fetch(dest: Path, files: dict, get=stage.fetch) -> dict:
    """Every locked file in dest, downloaded (four at a time) unless a correct copy is there."""
    def one(key: str) -> None:
        entry = files[key]
        path = dest / key
        if path.is_file():
            data = path.read_bytes()
        else:
            try:
                data = get(entry["url"])[0]
            except OSError as exc:  # urllib's errors are OSErrors
                raise InputError(f"{key}: not downloaded ({type(exc).__name__})") from exc
        check(key, entry, data)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, sorted(files)))
    return {"files": len(files), "bytes": sum(e["bytes"] for e in files.values())}


def _b64(hex_digest: str) -> str:
    return base64.b64encode(bytes.fromhex(hex_digest)).decode()


def upload(s3, bucket: str, deployment_id: str, src: Path, files: dict, before_each=lambda what: None) -> dict:
    for key, entry in sorted(files.items()):
        before_each(f"uploading {key}")
        data = (src / key).read_bytes()
        check(key, entry, data)
        s3.put_object(Bucket=bucket, Key=prefix(deployment_id) + key, Body=data, ChecksumAlgorithm="SHA256",
                      ChecksumSHA256=_b64(entry["sha256"]))
    body = manifest(files)  # last: a manifest never names a file that is not there
    before_each("uploading manifest.json")
    s3.put_object(Bucket=bucket, Key=prefix(deployment_id) + "manifest.json", Body=body,
                  ChecksumAlgorithm="SHA256", ChecksumSHA256=_b64(hashlib.sha256(body).hexdigest()))
    return {"files": len(files), "bytes": sum(e["bytes"] for e in files.values()),
            "manifest_sha256": hashlib.sha256(body).hexdigest()}


def verify(s3, bucket: str, deployment_id: str, files: dict) -> dict:
    """Raises InputError unless S3 holds exactly the locked files; nothing is downloaded but the manifest."""
    want = {**{k: e["sha256"] for k, e in files.items()}, "manifest.json": hashlib.sha256(manifest(files)).hexdigest()}
    problems = []
    for key, digest in sorted(want.items()):
        try:
            head = s3.head_object(Bucket=bucket, Key=prefix(deployment_id) + key, ChecksumMode="ENABLED")
        except Exception as exc:  # noqa: BLE001 - the service's message may name resources
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
            problems.append(f"{key}: not readable ({code})")
            continue
        if head.get("ChecksumSHA256") != _b64(digest):
            problems.append(f"{key}: the SHA-256 on S3 differs from the lock")
    if problems:
        raise InputError("; ".join(problems))
    return {"files": len(files), "manifest_sha256": want["manifest.json"], "verified": "SHA-256 computed by S3"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dir", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        print(json.dumps(fetch(args.dir, lock())))
    except InputError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
