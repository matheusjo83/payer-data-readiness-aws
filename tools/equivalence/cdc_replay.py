#!/usr/bin/env python3
"""Python command for the matched CI cdc-check target, used only by run.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from snapshot import legacy_tables

SIMULATOR = "legacy_db/seed/simulate_changes.py"


def main() -> int:
    args = sys.argv[1:]
    python = os.environ["EQ_CDC_PYTHON"]
    if not args or args[0] != SIMULATOR:
        os.execv(python, [python, *args])

    if args[1:] != ["--events", "200", "--duration", "20"]:
        raise SystemExit("the pinned cdc-check simulator recipe changed; review the matched CDC workload")
    out = Path(os.environ["EQ_CDC_EVIDENCE"])
    if out.exists():
        raise SystemExit("the matched CDC simulator was invoked more than once")
    generation = json.loads(Path("data/generation/legacy.json").read_text())
    as_of = date.fromisoformat(generation["as_of"]).isoformat()
    batch = {"events": 200, "duration": 0, "seed": 42, "as-of": as_of, "names": "original"}
    before = legacy_tables()
    command = [python, SIMULATOR]
    for name, value in batch.items():
        command.extend([f"--{name}", str(value)])
    rc = subprocess.run(command).returncode
    if rc:
        return rc
    after = legacy_tables()
    if not before or before.keys() != after.keys() or before == after:
        raise SystemExit("matched CDC replay did not record a change against the same legacy tables")
    out.write_text(json.dumps({"batch": batch, "before": before, "after": after}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
