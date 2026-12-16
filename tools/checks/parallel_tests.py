#!/usr/bin/env python3
"""Run groups of unittest targets at the same time, each group in its own copy of the repository
and its own process (backlog 0.8-75 phase 2, item 2).

Isolation: a group never shares a working tree, a temporary directory or an output file with
another; each copy holds the tracked files only; AWS_* variables are removed, as in the mutation
runners. The run fails if any group fails, and every group's output is printed in the declared
order, whole. Nothing is retried.

    python tools/checks/parallel_tests.py --group "tests.a tests.b" --group "tests.c" [--jobs N]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode()
    return [p for p in out.split("\0") if p and (ROOT / p).is_file()]


def copy_tree(dest: Path, files: list[str]) -> None:
    for rel in files:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest / rel)


def run_group(targets: list[str], work: Path) -> tuple[int, str, float]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    env["TMPDIR"] = str(work / ".tmp")
    (work / ".tmp").mkdir()
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, "-m", "unittest", "-v", *targets], cwd=work, env=env,
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, time.monotonic() - t0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--group", action="append", required=True, help="space-separated unittest targets")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    a = ap.parse_args(argv)
    groups = [g.split() for g in a.group]
    if any(not g for g in groups):
        ap.error("empty group")
    flat = [t for g in groups for t in g]
    if len(flat) != len(set(flat)):
        ap.error("a target is in two groups")
    files = tracked()
    with tempfile.TemporaryDirectory(prefix="pdr-groups-") as tmp:
        works = []
        for i in range(len(groups)):
            w = Path(tmp) / f"g{i}"
            copy_tree(w, files)
            works.append(w)
        with ThreadPoolExecutor(max_workers=max(1, min(a.jobs, len(groups)))) as pool:
            futures = [pool.submit(run_group, g, w) for g, w in zip(groups, works)]
            failed = []
            for i, (g, f) in enumerate(zip(groups, futures), 1):
                code, out, secs = f.result()
                print(f"::group::group {i}: {' '.join(g)} ({secs:.1f} s, exit {code})")
                print(out)
                print("::endgroup::")
                if code != 0:
                    failed.append(i)
    print(f"{len(groups) - len(failed)} of {len(groups)} groups passed" + (f"; failed: {failed}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
