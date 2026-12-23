#!/usr/bin/env python3
"""The C1 workload twice, in the image that was just built, in two independent environments (D-110).

    images/build.sh && python tools/contract/pair.py --out DIR [--images out/images.json]

- The image is taken by its ID, not its tag; with --images it must be the one the build described.
- Each run is a separate process of tools/contract/run.py with its own network, databases, AWS
  stand-in, credentials and volumes. Nothing of run 1 may be left when run 2 starts, and the
  recorded identifiers must differ (compare_runs.py).
- DIR is published after each run, so a failure or a cancelled job keeps what was done: pair.json (commit,
  image, inputs, tool versions, each run's outcome), the runs, the comparison, SHA256SUMS. The originals
  stay in DIR.work; only sanitized copies reach DIR (tools/security/sanitize.py), or nothing does.

Local containers only: a simulation, no AWS call, no registry, no change to the repository. It runs
on request, never on a schedule.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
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


def publish(work: Path, out: Path) -> None:
    """Copy, sanitize, checksum, then replace DIR at once: DIR never holds an unsanitized file."""
    stage = out.with_name(out.name + ".stage")
    shutil.rmtree(stage, ignore_errors=True)
    shutil.copytree(work, stage)
    subprocess.run([sys.executable, str(ROOT / "tools/security/sanitize.py"), str(stage), "--report", str(stage / "sanitize.json")],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    files = sorted(p for p in stage.rglob("*") if p.is_file())
    (stage / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(stage).as_posix()}\n" for p in files))
    shutil.rmtree(out, ignore_errors=True)
    stage.rename(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True, help="a new directory; DIR.work beside it keeps the originals")
    ap.add_argument("--images", type=Path, help="images.json of the build: the image must be the one it describes")
    ap.add_argument("--reference", type=Path, help="facts of an earlier AWS run, listed only")
    args = ap.parse_args(argv)
    out = args.out.resolve()
    work = out.with_name(out.name + ".work")
    if out.exists():
        raise SystemExit(f"{out} exists")
    work.mkdir(parents=True)
    now = lambda: dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    record = {"schema": "pdr-c1-pair/1", "class": "simulated", "commit": contract_run.commit(), "started_at": now(),
              "outcome": "not finished", "runs": []}

    def save() -> None:
        (work / "pair.json").write_text(json.dumps(record, indent=1) + "\n")
        publish(work, out)

    try:
        record["image_id"] = image = image_id(args.images)
        record["provenance"] = contract_run.provenance()
        for n in (1, 2):
            left = leftovers()
            if left:
                raise SystemExit(f"before run {n}: {len(left)} containers or networks of another run exist")
            run = {"run": n, "started_at": now(), "exit_code": None}
            record["runs"].append(run)
            save()
            run["exit_code"] = subprocess.run([sys.executable, str(ROOT / "tools/contract/run.py"), "--out", str(work / f"run-{n}"),
                                               "--image", image], cwd=ROOT).returncode
            run["finished_at"] = now()
            save()
            if run["exit_code"]:
                record["outcome"] = f"run {n} failed: nothing is compared"
                return 1
        code = compare_runs.main([str(work / "run-1"), str(work / "run-2"), "--out", str(work / "comparison.json"),
                                  *(["--reference", str(args.reference)] if args.reference else [])])
        record["outcome"] = "equal" if code == 0 else "not equal, or not comparable: see comparison.json"
        return code
    except BaseException as exc:
        record["outcome"] = f"stopped: {type(exc).__name__}: {exc}"[:2000]
        raise
    finally:
        record["finished_at"] = now()
        save()


if __name__ == "__main__":
    sys.exit(main())
