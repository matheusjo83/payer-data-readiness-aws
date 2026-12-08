#!/usr/bin/env python3
"""The identity lineage of the pinned upstream release, from dbt itself (0.5-05, D-48 as refined).

`changed` in lineage.json names the identity models the pinned release changed or added against
the previous pin (none for v3.7.0 against v3.6.0: its dbt changes are the consent revocation,
the new CDC table and cdc_latency, D-64); the descendants are dbt's answer.

    python tools/regression/lineage.py [--upstream .upstream] [--check | --write]

Runs `dbt ls` on a copy of the pinned release's dbt project (the read-only clone is never
written to): every model downstream of the identity models the release changed. The committed
result, tools/regression/lineage.json, is the class E list of classify.py; --check (CI job
`lineage`) fails when dbt's answer and the committed file disagree, so a hand-kept list cannot
drift from the code again (the assessment's list missed five relations, docs/13 §11).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LINEAGE = HERE / "lineage.json"
NO_CHANGE = "none: the pinned release changed no identity model (dbt ls not run)"


def dbt_bin() -> str:
    return shutil.which("dbt") or str(Path(sys.executable).with_name("dbt"))


def dbt_version() -> str:
    out = subprocess.run([dbt_bin(), "--version"], capture_output=True, text=True).stdout
    return next((ln.split(":", 1)[1].strip() for ln in out.splitlines() if "installed" in ln), "unknown")


def command(changed: list[str]) -> list[str]:
    return ["dbt", "ls", "--profiles-dir", ".", "--resource-type", "model", "--output", "name", "--quiet",
            "--select", *[f"{m}+" for m in changed]]


def generate(upstream: Path, changed: list[str]) -> list[str]:
    if not changed:
        return []  # a release that changed no identity model: `dbt ls --select` with nothing selects all
    with tempfile.TemporaryDirectory() as t:
        project = Path(t) / "dbt"
        shutil.copytree(upstream / "dbt", project, ignore=shutil.ignore_patterns("target", "logs", "dbt_packages"))
        cmd = [dbt_bin(), *command(changed)[1:]]
        p = subprocess.run(cmd, cwd=project, capture_output=True, text=True)
        if p.returncode:
            raise SystemExit(f"dbt ls failed:\n{p.stdout}{p.stderr}")
        return sorted({ln.strip() for ln in p.stdout.splitlines() if ln.strip()})


def upstream_ref(upstream: Path) -> dict:
    git = lambda *a: subprocess.run(["git", "-C", str(upstream), *a], capture_output=True, text=True).stdout.strip()
    return {"tag": git("describe", "--tags", "--exact-match"), "commit": git("rev-parse", "HEAD")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--upstream", type=Path, default=ROOT / ".upstream")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="fail if dbt disagrees with lineage.json")
    mode.add_argument("--write", action="store_true", help="rewrite lineage.json from dbt")
    args = ap.parse_args(argv)
    doc = json.loads(LINEAGE.read_text())
    pinned = json.loads((ROOT / "upstream.lock").read_text())["pinned"]
    ref = upstream_ref(args.upstream)
    if ref["commit"] != pinned["commit"]:
        raise SystemExit(f"{args.upstream} is at {ref['commit']}, not the pinned {pinned['commit']}")
    got = generate(args.upstream, doc["changed"])
    if args.write:
        doc.update({"upstream": {"tag": pinned["tag"], "commit": pinned["commit"]}, "dbt_core": dbt_version(),
                    "command": " ".join(command(doc["changed"])) if doc["changed"] else NO_CHANGE, "descendants": got})
        LINEAGE.write_text(json.dumps(doc, indent=2) + "\n")
        print(f"lineage.json: {len(got)} models")
        return 0
    problems = []
    if doc["upstream"]["commit"] != pinned["commit"]:
        problems.append(f"lineage.json was computed on {doc['upstream']['tag']}, the pin is {pinned['tag']}")
    added, removed = sorted(set(got) - set(doc["descendants"])), sorted(set(doc["descendants"]) - set(got))
    if added or removed:
        problems.append(f"dbt ls disagrees with lineage.json: not listed {added}, no longer descendants {removed}")
    for p in problems:
        print(f"::error::{p}")
    print(f"identity lineage: {len(got)} models, " + ("matches lineage.json" if not problems else "DIVERGES"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
