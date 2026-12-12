"""Data one task generates for another (B2, D-89). On AWS each step is a fresh Fargate task with
its own disk, so what `pbm` and `synthea` write (data/pbm, data/synthea) would be lost before
`load-pbm` and `load-fhir` run in other tasks. PDR_ARTIFACTS names a location per deployment
(s3://<lakehouse bucket>/prepared/<deployment id>/, or a local directory for tests):

  publish   after the producing step succeeds: every file of its directories under
            <location>/<step>/files/<path>, then <location>/<step>/manifest.json (written last: a
            manifest means a complete set) holding each file's SHA-256 and size. No credential,
            DSN or account appears in a manifest: paths, digests, sizes, the step and the upstream
            commit only.
  restore   before a consuming step: each producer's manifest (missing: precondition failure, the
            step does not run), every file downloaded and checked against its SHA-256 (a
            difference: configuration error), into a directory emptied first.

Idempotent: a retried producer publishes the same keys again and replaces the manifest last; a
retried consumer restores again. Without PDR_ARTIFACTS nothing is done (a local run shares one
disk). Only synthetic data (upstream's generators) is ever published. With PDR_DEPLOYMENT_ID set,
the location must end with /<deployment id>/, so one deployment never reads another's data.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path, PurePosixPath

from .common import ConfigError

PRODUCES = {"pbm": ("data/pbm",), "synthea": ("data/synthea",)}
CONSUMES = {"load-pbm": ("pbm",), "load-fhir": ("synthea",), "ingest": ("pbm", "synthea"), "scale": ("synthea",)}
CHUNK = 1 << 20


class MissingArtifact(Exception):
    """A producer's manifest is not there: the producing step has not completed (exit code 3)."""


def location(env=None) -> str:
    """The configured location, checked for deployment isolation; "" when unset."""
    env = os.environ if env is None else env
    loc = env.get("PDR_ARTIFACTS", "")
    if not loc:
        return ""
    if not loc.endswith("/"):
        raise ConfigError("PDR_ARTIFACTS must end with '/'")
    dep = env.get("PDR_DEPLOYMENT_ID", "")
    if dep and not loc.endswith(f"/{dep}/"):
        raise ConfigError("PDR_ARTIFACTS must end with /<PDR_DEPLOYMENT_ID>/ (one deployment, one prefix)")
    if not loc.startswith("s3://") and "://" in loc:
        raise ConfigError("PDR_ARTIFACTS: an s3:// prefix or a local directory")
    return loc


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _safe(rel: str, roots: tuple) -> PurePosixPath:
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not any(rel == r or rel.startswith(r + "/") for r in roots):
        raise ConfigError(f"artifact path {rel!r} is outside {roots}")
    return p


class _Store:
    def __init__(self, loc: str):
        self.loc = loc
        if loc.startswith("s3://"):
            from . import storage
            self.bucket, self.prefix = storage.s3_location(loc)
            self.s3 = storage.s3_client()
        else:
            self.base = Path(loc)

    def put_file(self, key: str, path: Path):
        if self.loc.startswith("s3://"):
            self.s3.upload_file(str(path), self.bucket, self.prefix + key)
        else:
            dest = self.base / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)

    def put_bytes(self, key: str, data: bytes):
        if self.loc.startswith("s3://"):
            self.s3.put_object(Bucket=self.bucket, Key=self.prefix + key, Body=data, ContentType="application/json")
        else:
            dest = self.base / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

    def get_bytes(self, key: str) -> bytes:
        if self.loc.startswith("s3://"):
            try:
                return self.s3.get_object(Bucket=self.bucket, Key=self.prefix + key)["Body"].read()
            except self.s3.exceptions.NoSuchKey as exc:
                raise MissingArtifact(key) from exc
        path = self.base / key
        if not path.is_file():
            raise MissingArtifact(key)
        return path.read_bytes()

    def get_file(self, key: str, dest: Path):
        dest.parent.mkdir(parents=True, exist_ok=True)
        if self.loc.startswith("s3://"):
            self.s3.download_file(self.bucket, self.prefix + key, str(dest))
        else:
            src = self.base / key
            if not src.is_file():
                raise MissingArtifact(key)
            shutil.copyfile(src, dest)


def publish(step: str, upstream: Path, loc: str, commit: str = "") -> dict:
    """Upload the step's directories and its manifest; returns a summary (files, bytes)."""
    if step not in PRODUCES or not loc:
        return {}
    store = _Store(loc)
    files = {}
    for root in PRODUCES[step]:
        base = upstream / root
        if not base.is_dir():
            raise ConfigError(f"{step} produced no {root}")
        for path in sorted(base.rglob("*")):
            if path.is_symlink():
                raise ConfigError(f"{path.relative_to(upstream)}: a link is never published")
            if not path.is_file():
                continue
            rel = path.relative_to(upstream).as_posix()
            files[rel] = {"sha256": _digest(path), "bytes": path.stat().st_size}
            store.put_file(f"{step}/files/{rel}", path)
    if not files:
        raise ConfigError(f"{step} produced no file in {PRODUCES[step]}")
    manifest = {"schema": 1, "step": step, "upstream_commit": commit, "files": files}
    store.put_bytes(f"{step}/manifest.json", (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode())
    return {"files": len(files), "bytes": sum(f["bytes"] for f in files.values())}


def restore(step: str, upstream: Path, loc: str) -> dict:
    """Place every producer's files for `step`, each checked; returns {producer: files}."""
    if step not in CONSUMES or not loc:
        return {}
    store = _Store(loc)
    placed = {}
    for producer in CONSUMES[step]:
        try:
            manifest = json.loads(store.get_bytes(f"{producer}/manifest.json"))
        except MissingArtifact as exc:
            raise MissingArtifact(f"no manifest for {producer} in the deployment's artifacts: run {producer} first") from exc
        if manifest.get("schema") != 1 or manifest.get("step") != producer or not manifest.get("files"):
            raise ConfigError(f"{producer}: the manifest is not a schema-1 manifest of that step")
        roots = PRODUCES[producer]
        for root in roots:
            shutil.rmtree(upstream / root, ignore_errors=True)
        for rel, entry in sorted(manifest["files"].items()):
            dest = upstream / _safe(rel, roots)
            store.get_file(f"{producer}/files/{rel}", dest)
            if _digest(dest) != entry["sha256"] or dest.stat().st_size != entry["bytes"]:
                dest.unlink(missing_ok=True)
                raise ConfigError(f"{rel}: SHA-256 or size differs from {producer}'s manifest")
        placed[producer] = len(manifest["files"])
    return placed
