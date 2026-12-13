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
- a scan with unwaived Critical findings, or a missing SBOM hash or provenance attestation.

Standard library only.
"""

from __future__ import annotations

import re

from tools.release import versions

SCHEMA = "pdr-image-digests/1"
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
        if img.get("provenance") != "attested":
            problems.append(f"image {name}: provenance attestation missing")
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
