#!/usr/bin/env python3
"""The previous upstream pipeline on the pinned upstream's harness (0.5-05, D-48).

Upstream's own method for running an earlier pipeline on the same data (v3.6.0
.github/workflows/scale.yml, "Pipeline of another ref", input pipeline_ref): the pinned release's
tree, with the earlier release's pipeline directories as they are (not laid over: files only the
newer release has would run against the older models), and the newer, repeatable change
simulator kept, so every pipeline gets the same change batch.

    python tools/regression/overlay.py --base DIR --harness DIR --out DIR [--patches]

--base is a clean checkout of the previous pin (upstream.lock previous_pins[0]; its commit is
verified), --harness the pinned release (a checkout or an export). --patches applies this
repository's build-time patches (patches/upstream/, as tools/upstream/prepare.sh) for the
adapted side. Writes UPSTREAM ("<previous tag> <previous commit>"), PIPELINE.json and, with
--patches, PATCHES, like the build copy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# upstream v3.6.0 scale.yml: what comes from the ref, and what stays the harness's
FROM_BASE_DIRS = ["dbt", "ingestion", "legacy_db", "fhir"]
FROM_BASE_FILES = ["docker-compose.yml", "requirements.txt", "scripts/generate_pbm_feed.py", "scripts/cdc_reconcile.py"]
KEEP_FROM_HARNESS = ["legacy_db/seed/simulate_changes.py", "legacy_db/seed/name_scenarios.py"]


def git_commit(path: Path) -> str | None:
    r = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def overlay(base: Path, harness: Path, out: Path, lock: dict | None = None) -> dict:
    lock = lock or json.loads((ROOT / "upstream.lock").read_text())
    prev, pinned = lock["previous_pins"][0], lock["pinned"]
    if git_commit(base) != prev["commit"]:
        raise SystemExit(f"{base} is not {prev['tag']} at {prev['commit']} (upstream.lock previous_pins)")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(harness, out, ignore=shutil.ignore_patterns(".git"))
    kept = {p: (harness / p).read_bytes() for p in KEEP_FROM_HARNESS}
    for d in FROM_BASE_DIRS:
        shutil.rmtree(out / d, ignore_errors=True)
        shutil.copytree(base / d, out / d, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    for f in FROM_BASE_FILES:
        shutil.copyfile(base / f, out / f)
    for p, data in kept.items():
        (out / p).parent.mkdir(parents=True, exist_ok=True)
        (out / p).write_bytes(data)
    (out / "UPSTREAM").write_text(f"{prev['tag']} {prev['commit']}\n")
    record = {"pipeline": {"tag": prev["tag"], "commit": prev["commit"]},
              "harness": {"tag": pinned["tag"], "commit": pinned["commit"]},
              "from_pipeline": FROM_BASE_DIRS + FROM_BASE_FILES, "kept_from_harness": KEEP_FROM_HARNESS,
              "method": "upstream v3.6.0 .github/workflows/scale.yml, step 'Pipeline of another ref'",
              # what upstream's evidence packages record for such a run (its workflow's variables)
              "env": {"DQ_COMMIT": pinned["commit"], "EVIDENCE_PIPELINE_COMMIT": prev["commit"],
                      "DQ_RELEASE": prev["tag"]}}
    (out / "PIPELINE.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def patches_for(tag: str, root: Path = ROOT / "patches" / "upstream") -> list[Path]:
    """The build-time patches for the pipeline of `tag`: the pinned release's, each replaced by the one kept
    under previous/<tag>/ when that release needed another form of it (0001: v3.10.0 changed its context)."""
    return [old if (old := root / "previous" / tag / p.name).is_file() else p for p in sorted(root.glob("*.patch"))]


def apply_patches(out: Path, tag: str) -> list[str]:
    """The build-time patches, checked then applied in order (tools/upstream/prepare.sh)."""
    lines = []
    for patch in patches_for(tag):
        named = [ln[6:].strip() for ln in patch.read_text().splitlines() if ln.startswith("+++ b/")]
        before = {f: (out / f).read_bytes() for f in named}
        for extra in (["--dry-run"], []):
            with patch.open("rb") as fh:
                subprocess.run(["patch", "-p1", "--forward", "--batch", "--silent", *extra, "-d", str(out)],
                               stdin=fh, check=True)
        unchanged = [f for f in named if (out / f).read_bytes() == before[f]]
        if unchanged:
            raise SystemExit(f"patch {patch.name} left {', '.join(unchanged)} unchanged")
        lines.append(f"{hashlib.sha256(patch.read_bytes()).hexdigest()}  {patch.name}")
    (out / "PATCHES").write_text("".join(f"{x}\n" for x in lines))
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", type=Path, required=True, help="clean checkout of the previous pin")
    ap.add_argument("--harness", type=Path, required=True, help="the pinned release's tree")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--patches", action="store_true", help="apply patches/upstream (adapted side)")
    ap.add_argument("--env", action="store_true", help="print the evidence variables as KEY=VALUE lines")
    args = ap.parse_args(argv)
    record = overlay(args.base.resolve(), args.harness.resolve(), args.out.resolve())
    if args.patches:
        apply_patches(args.out.resolve(), record["pipeline"]["tag"])
    if args.env:
        print("\n".join(f"{k}={v}" for k, v in record["env"].items()))
    else:
        print(f"{record['pipeline']['tag']} pipeline on the {record['harness']['tag']} harness: {args.out}",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
