"""Who built and published an image: the signed statement, verified, never a word in a record (0.8-110, D-125).

The digest of an image is the SHA-256 of its manifest, so the verifier gets the manifest's bytes: no registry, account
or host is needed, and the check can be repeated by anybody. GitHub's CLI checks the signature, the certificate and the
transparency log; the answer is read from the signed certificate and statement, with the names the original project's
contract uses (issuer, repository, revision, build), and compared here with what this repository requires:

- the issuer is GitHub Actions' OIDC provider, on a runner hosted by GitHub;
- the workflow is publish.yml of this repository, on main;
- the revision is the commit that executed the publication, and the run is the one of the record;
- the subject is the digest itself.

No program to verify with, no attestation, an answer not understood: refused.

    python tools/release/attestation.py --manifest FILE --revision SHA --run-id ID --out FILE

Standard library only; needs the GitHub CLI with `gh attestation`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = "matheusjo83/payer-data-readiness-aws"
URL = f"https://github.com/{REPOSITORY}"
ISSUER = "https://token.actions.githubusercontent.com"
BUILD = f"{URL}/.github/workflows/publish.yml@refs/heads/main"
PREDICATE = "https://slsa.dev/provenance/v1"
FIELDS = ("subject_sha256", "issuer", "repository", "revision", "build", "run", "runner")


def expected(digest: str, revision: str, run_id: str) -> dict:
    return {"subject_sha256": digest.removeprefix("sha256:"), "issuer": ISSUER, "repository": URL, "revision": revision,
            "build": BUILD, "run": f"{URL}/actions/runs/{run_id}", "runner": "github-hosted"}


def read(result: dict, digest: str) -> dict:
    cert, statement = result["signature"]["certificate"], result["statement"]
    if statement["predicateType"] != PREDICATE:
        raise KeyError("predicateType")
    subjects = {s["digest"].get("sha256") for s in statement["subject"]}
    return {"subject_sha256": digest if digest in subjects else None, "issuer": cert["issuer"],
            "repository": cert["sourceRepositoryURI"], "revision": cert["sourceRepositoryDigest"], "build": cert["buildSignerURI"],
            "run": cert["runInvocationURI"].split("/attempts/")[0], "runner": cert["runnerEnvironment"]}


def differences(found: dict, want: dict) -> list[str]:
    return [f"provenance: {k} is {found.get(k)!r}, expected {want[k]!r}" for k in FIELDS if found.get(k) != want[k]]


def verify(manifest: bytes, revision: str, run_id: str, tool: str = "gh") -> tuple[dict | None, list[str]]:
    """(what the certificate says, problems)."""
    digest = hashlib.sha256(manifest).hexdigest()
    want = expected(digest, revision, run_id)
    with tempfile.TemporaryDirectory() as tmp:
        subject = Path(tmp) / "manifest.json"
        subject.write_bytes(manifest)
        try:
            r = subprocess.run([tool, "attestation", "verify", str(subject), "--repo", REPOSITORY, "--cert-oidc-issuer", ISSUER,
                                "--deny-self-hosted-runners", "--format", "json"], capture_output=True, text=True,
                               timeout=120, env=os.environ | {"GH_PROMPT_DISABLED": "1"})
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, [f"provenance: no verifier ({type(exc).__name__})"]
    if r.returncode:
        return None, [f"provenance: the verifier refused it (exit {r.returncode})"]
    try:
        found = [read(entry["verificationResult"], digest) for entry in json.loads(r.stdout)]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return None, [f"provenance: the verifier's answer was not understood ({type(exc).__name__})"]
    if not found:
        return None, ["provenance: no attestation"]
    best = min(found, key=lambda f: len(differences(f, want)))  # a digest may have one attestation per run
    return best, differences(best, want)


def check_record(doc: dict, tool: str = "gh") -> list[str]:
    """Every image of a digest record that passed image_digests.validate(), asked again of the verifier."""
    out = []
    for name, img in sorted(doc["images"].items()):
        _, problems = verify(img["manifest"].encode(), doc["executor"]["commit"], doc["run_id"], tool)
        out += [f"image {name}: {p}" for p in problems]
    return out


def not_validated(root: Path = ROOT) -> str:
    """"" once this verifier has accepted a real publication, on record (D-126). Tests with invented answers are not that."""
    try:
        v = json.loads((root / "tools/security/operational.json").read_text())["provenance_validation"]
        if v["status"] != "done":
            return "the verifier has not yet been run on a real publication: " + v["needed"]
        report = (root / v["evidence"]["file"]).read_bytes()
        said = json.loads(report)
        ok = hashlib.sha256(report).hexdigest() == v["evidence"]["sha256"] and said["verifier"] == "gh attestation verify" \
            and said["accepted"] is True and said["simulated"] is False
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return f"the record of the real validation was not understood ({type(exc).__name__})"
    return "" if ok else "the record of the real validation does not show one"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--revision", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    for wait in (5, 15, 30, 0):  # a new attestation may take a moment to be served
        found, problems = verify(a.manifest.read_bytes(), a.revision, a.run_id)
        if not problems or not wait:
            break
        time.sleep(wait)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    a.out.write_text(json.dumps(found, indent=1) + "\n")
    print(json.dumps(found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
