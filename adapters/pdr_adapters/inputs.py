"""Place staged inputs where upstream expects them (0.3-02).

PDR_INPUTS names the staged input location (tools/inputs/stage.py): a local directory or an s3://
prefix (the input bucket). Before a step, the inputs it needs are copied from there into
upstream's own cache paths, after checking every file's SHA-256 against manifest.json; upstream
then finds them and does not download. Without PDR_INPUTS nothing is done locally (upstream
downloads, as in its own runs); on AWS a step that needs inputs is refused (0.8-24).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import tarfile
from pathlib import Path

from .common import ConfigError

# Inputs each step uses (upstream v3.5.0).
STEP_INPUTS = {
    "synthea": {"synthea"},
    "ingest": {"icd10cm", "ndc"}, "load-terminology": {"icd10cm", "ndc"}, "scale": {"icd10cm", "ndc"},
    "conformance": {"sof-tests"},
    **{s: {"validator", "fhir-packages"} for s in (
        "fhir-validate", "fhir-validate-carin", "fhir-validate-pdex", "fhir-validate-provider",
        "fhir-validate-p2p", "fhir-validate-prior-auth", "fhir-validate-all")},
    "fhir-reference-profiles": {"fhir-packages"},  # v3.10.0 (12.1): reads the packages' snapshots, not the validator
}


class MissingInput(Exception):
    """An input the step needs is not staged (exit code 3)."""


def _read(source: str, key: str) -> bytes:
    if source.startswith("s3://"):
        from botocore.exceptions import ClientError

        from . import storage
        bucket, prefix = storage.s3_location(source)
        try:
            return storage.s3_client().get_object(Bucket=bucket, Key=prefix + key)["Body"].read()
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "NoSuchBucket", "404", "AccessDenied", "403"):
                raise MissingInput(f"{key} not readable in the staged inputs ({code})") from None
            raise
    path = Path(source) / key
    if not path.is_file():
        raise MissingInput(f"{key} not staged in {source}")
    return path.read_bytes()


def manifest(source: str) -> dict:
    try:
        return json.loads(_read(source, "manifest.json"))
    except MissingInput as exc:
        raise MissingInput(f"no manifest.json in {source}") from exc


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def required(step: str, plat: str) -> str | None:
    """Why the step cannot start on this platform, or None: on AWS nothing is downloaded at run
    time, so a step with external inputs needs PDR_INPUTS."""
    if plat == "aws" and step in STEP_INPUTS and not os.environ.get("PDR_INPUTS"):
        return f"{step} needs {sorted(STEP_INPUTS[step])} and PDR_INPUTS is not set (no download on aws)"
    return None


def materialize(step: str, upstream: Path, source: str | None = None, home: Path | None = None) -> list[str]:
    """Copy the step's inputs into place; returns the keys placed. Raises MissingInput or
    ConfigError (a file whose SHA-256 differs from the manifest)."""
    source = source or os.environ.get("PDR_INPUTS")
    kinds = STEP_INPUTS.get(step)
    if not source or not kinds:
        return []
    home = home or Path.home()
    files = manifest(source)["files"]
    wanted = {k: v for k, v in files.items() if v["kind"] in kinds}
    missing = kinds - {v["kind"] for v in wanted.values()}
    if missing:
        raise MissingInput(f"step {step} needs {sorted(missing)}, not staged in {source}")
    placed = []
    for key, entry in sorted(wanted.items()):
        target = entry["target"]
        dest = (home / target[2:]) if target.startswith("~/") else upstream / target
        if not entry.get("extract") and dest.is_file() and sha256(dest.read_bytes()) == entry["sha256"]:
            continue
        data = _read(source, key)
        if sha256(data) != entry["sha256"]:
            raise ConfigError(f"{key}: SHA-256 differs from the manifest")
        if entry.get("extract") == "sof-tests":
            dest.mkdir(parents=True, exist_ok=True)
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:  # as upstream's fhir/conformance.py
                for member in tar.getmembers():
                    parts = Path(member.name).parts
                    if len(parts) == 3 and parts[1] == "tests" and parts[2].endswith(".json"):
                        (dest / parts[2]).write_bytes(tar.extractfile(member).read())
        elif entry.get("extract") == "fhir-package":
            if (dest / "package" / "package.json").is_file():
                continue
            tmp = dest.with_name(dest.name + ".partial")
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                safe = [m for m in tar.getmembers()
                        if not Path(m.name).is_absolute() and ".." not in Path(m.name).parts
                        and (m.isfile() or m.isdir())]
                tar.extractall(tmp, members=safe, filter="data")
            # A-46: drop the package's shipped index in the installed copy only (the tarball, its
            # SHA-256 checked above, is unchanged), so the HL7 validator rebuilds it from the files,
            # as its own installer does. The published hl7.fhir.uv.subscriptions-backport.r4#1.1.0
            # ships an index listing 0 of its 23 resources; kept, the validator loads none of them.
            (tmp / "package" / ".index.json").unlink(missing_ok=True)
            shutil.rmtree(dest, ignore_errors=True)
            tmp.rename(dest)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            if entry.get("last_modified"):  # upstream reads the NDC release date from it
                dest.with_suffix(".modified").write_text(entry["last_modified"])
        placed.append(key)
    return placed


def main(argv: list[str] | None = None) -> int:
    """Place the inputs of the named steps into an upstream copy (the equivalence reference run
    uses this so both runs read the same staged files): python -m pdr_adapters.inputs DIR STEP..."""
    import argparse

    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("upstream", type=Path)
    ap.add_argument("steps", nargs="+")
    args = ap.parse_args(argv)
    if not os.environ.get("PDR_INPUTS"):
        raise SystemExit("PDR_INPUTS is not set")
    for step in args.steps:
        print(step, materialize(step, args.upstream.resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
