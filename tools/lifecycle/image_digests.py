"""The image digest record (A-81): what publish.yml produced, checked before any deploy.

`images/digests.json` is written from the publish workflow's evidence and enters the repository only
through a reviewed pull request. It names repositories and digests, never the account or the registry
host, so it can be public. The campaign controller resolves it into the task image references of
the account it deploys to, after its own identity check. Deploy refuses:
- a record that is malformed or has the wrong schema;
- an image that is not in the persistent registry (pdr-images/<image>);
- a reference that is not a sha256 digest (a tag such as latest is never an operational reference);
- an image the campaign needs but the record lacks, or one it does not use (C1 and C2 use only
  pipeline);
- k6 (its own security gate, C3 only: D-65);
- a release tag other than a version or an experimental candidate (vX.Y.Z-rc.N, B3);
- a scan with unwaived Critical findings, or a missing SBOM hash;
- an architecture not enabled for operation (tools/security/operational.json, D-125);
- a manifest whose SHA-256 is not the digest, or a provenance that is not what the certificate must say
  (0.8-110). The signature itself is verified by tools/release/attestation.py, before the release tag
  and again by the candidate's check. Records of schema 1 only said "attested": they stay as history,
  and deploy nothing.

Standard library only.
"""

from __future__ import annotations

import hashlib
import re

from tools.release import attestation, versions
from tools.security import exceptions

SCHEMA = "pdr-image-digests/2"
REGION = "us-east-1"
KNOWN = ("pipeline", "api")  # images the persistent registry may hold (modules/image-registry)
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
TAG = versions.RELEASE_OR_CANDIDATE  # a release or an experimental candidate (B3; ADR 0014 D1)
HEX64 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
ACCOUNT = re.compile(r"^[0-9]{12}$")


def validate(doc: object, needed: tuple[str, ...] = ("pipeline",)) -> list[str]:
    """Problems with a digest record for a campaign that needs exactly `needed` (empty: acceptable)."""
    if not isinstance(doc, dict):
        return ["digest record: not an object"]
    problems = []
    if doc.get("schema") != SCHEMA:
        problems.append(f"digest record: schema must be {SCHEMA}")
    if not versions.is_release_or_candidate(doc.get("release")):
        problems.append("digest record: release must be a version tag (vX.Y.Z or a candidate vX.Y.Z-rc.N)")
    if not COMMIT.match(str(doc.get("commit", ""))):
        problems.append("digest record: commit must be a full commit hash")
    executor = doc.get("executor") if isinstance(doc.get("executor"), dict) else {}
    if not COMMIT.match(str(executor.get("commit", ""))) or not re.fullmatch(r"[0-9]+", str(doc.get("run_id", ""))):
        problems.append("digest record: the executing commit and run are missing")
    architectures = exceptions.operational()["architectures"]
    images = doc.get("images")
    if not isinstance(images, dict) or not images:
        return problems + ["digest record: no images"]
    for name in sorted(set(needed) - set(images)):
        problems.append(f"image {name}: needed by the campaign but not in the record")
    for name in sorted(set(images) - set(needed)):
        problems.append(f"image {name}: not used by this campaign (only {', '.join(needed)})")
    for name, img in sorted(images.items()):
        if name not in KNOWN:
            problems.append(f"image {name}: not an image of the persistent registry ({', '.join(KNOWN)})")
            continue
        if not isinstance(img, dict):
            problems.append(f"image {name}: not an object")
            continue
        if img.get("repository") != f"pdr-images/{name}":
            problems.append(f"image {name}: repository must be pdr-images/{name}")
        if not DIGEST.match(str(img.get("digest", ""))):
            problems.append(f"image {name}: not a sha256 digest")
        if img.get("tag") != doc.get("release"):
            problems.append(f"image {name}: tag must be the release tag")
        scan = img.get("scan")
        if not isinstance(scan, dict) or scan.get("status") != "COMPLETE" or scan.get("critical") != 0:
            problems.append(f"image {name}: the registry scan must be complete with no Critical finding")
        if not HEX64.match(str(img.get("sbom_sha256", ""))):
            problems.append(f"image {name}: SBOM hash missing")
        if img.get("architecture") not in architectures:
            problems.append(f"image {name}: architecture {img.get('architecture')!r} is not enabled for operation")
        manifest = img.get("manifest")
        if not isinstance(manifest, str) or f"sha256:{hashlib.sha256(manifest.encode()).hexdigest()}" != img.get("digest"):
            problems.append(f"image {name}: the manifest is not the one of the digest")
        said = img.get("provenance")
        want = attestation.expected(str(img.get("digest", "")), str(executor.get("commit")), str(doc.get("run_id")))
        problems += [f"image {name}: {p}" for p in attestation.differences(said if isinstance(said, dict) else {}, want)]
    return problems


def resolve(doc: dict, account: str, region: str = REGION) -> tuple[dict, dict]:
    """(task_images, image_repository_arns) for the campaign root, from a record that passed validate().
    Called after the identity check: the account is the caller's, never from the record."""
    if not ACCOUNT.match(account) or region != REGION:
        raise ValueError("account must be 12 digits and the region us-east-1")
    host = f"{account}.dkr.ecr.{region}.amazonaws.com"
    images = {n: f"{host}/{i['repository']}@{i['digest']}" for n, i in sorted(doc["images"].items())}
    arns = {n: f"arn:aws:ecr:{region}:{account}:repository/{i['repository']}" for n, i in sorted(doc["images"].items())}
    return images, arns
