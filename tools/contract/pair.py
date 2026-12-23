#!/usr/bin/env python3
"""The C1 workload twice, in the image that was just built, in two independent environments (D-110).

    images/build.sh && python tools/contract/pair.py --out DIR [--images out/images.json]

- The image is taken by its ID, not its tag; with --images it must be the one the build described.
- Each run is a separate process of tools/contract/run.py with its own network, databases, AWS
  stand-in, credentials and volumes. Nothing of run 1 may be left when run 2 starts, and the
  recorded identifiers must differ (compare_runs.py).
- DIR keeps both runs whole, the comparison, the sanitizer's report and SHA256SUMS, also when something
  fails. The comparison reads the original files; what is kept is sanitized (tools/security/sanitize.py).

Local containers only: a simulation, no AWS call, no registry, no change to the repository. It runs
on request, never on a schedule.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.contract import compare_runs
from tools.contract import run as contract_run

IMAGE = "pdr-pipeline"


def image_id(described: Path | None) -> str:
    built = contract_run.docker("image", "inspect", f"{IMAGE}:local", "--format", "{{.Id}}").stdout.strip()
    if not built.startswith("sha256:"):
        raise SystemExit(f"{IMAGE}:local has no image ID")
    if described is not None:
        said = json.loads(described.read_text())["images"][IMAGE]["image_id"]
        if said != built:
            raise SystemExit(f"{IMAGE}:local is {built}, but the build described {said}")
    return built


def leftovers() -> list[str]:
    f = ("--filter", f"label={contract_run.LABEL}")
    return [*contract_run.docker("ps", "-aq", *f).stdout.split(), *contract_run.docker("network", "ls", "-q", *f).stdout.split()]


def keep(out: Path) -> None:
    """Sanitize, then checksum: what leaves the machine is what the checksums cover."""
    subprocess.run([sys.executable, str(ROOT / "tools/security/sanitize.py"), str(out), "--report", str(out / "sanitize.json")],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
    (out / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n" for p in files))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True, help="a new directory")
    ap.add_argument("--images", type=Path, help="images.json of the build: the image must be the one it describes")
    ap.add_argument("--reference", type=Path, help="facts of an earlier AWS run, listed only")
    args = ap.parse_args(argv)
    out = args.out.resolve()
    out.mkdir(parents=True)
    image = image_id(args.images)
    try:
        for n in (1, 2):
            left = leftovers()
            if left:
                raise SystemExit(f"before run {n}: {len(left)} containers or networks of another run exist")
            code = subprocess.run([sys.executable, str(ROOT / "tools/contract/run.py"), "--out", str(out / f"run-{n}"),
                                   "--image", image], cwd=ROOT).returncode
            if code:
                print(f"run {n} failed (exit {code}): nothing is compared", file=sys.stderr)
                return 1
        return compare_runs.main([str(out / "run-1"), str(out / "run-2"), "--out", str(out / "comparison.json"),
                                  *(["--reference", str(args.reference)] if args.reference else [])])
    finally:
        keep(out)


if __name__ == "__main__":
    sys.exit(main())
