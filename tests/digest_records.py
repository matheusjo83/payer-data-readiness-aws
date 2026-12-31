"""A digest record as publish.yml writes it, for the tests: synthetic manifest, commit and run."""

from __future__ import annotations

import hashlib

from tools.lifecycle import image_digests as D
from tools.release import attestation

MANIFEST = '{"schemaVersion": 2, "config": {"digest": "sha256:synthetic"}}'
RUN = "123"


def image(release: str, name: str = "pipeline", executor: str = "e" * 40, **change) -> dict:
    digest = "sha256:" + hashlib.sha256(MANIFEST.encode()).hexdigest()
    return {"repository": f"pdr-images/{name}", "digest": digest, "tag": release, "architecture": "amd64", "manifest": MANIFEST,
            "scan": {"status": "COMPLETE", "critical": 0, "high": 3}, "sbom_sha256": "b" * 64,
            "provenance": attestation.expected(digest, executor, RUN)} | change


def record(release: str = "v0.8.0", commit: str = "c" * 40, executor: str = "e" * 40, **images) -> dict:
    return {"schema": D.SCHEMA, "release": release, "commit": commit, "run_id": RUN, "executor": {"commit": executor},
            "images": images or {"pipeline": image(release, executor=executor)}}
