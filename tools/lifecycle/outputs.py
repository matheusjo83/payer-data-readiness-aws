#!/usr/bin/env python3
"""Job outputs of the cleanup execute job (`cleanup.yml`): the verdict and the failure count only.
Job outputs appear in the run's log and API, so nothing that identifies a resource goes here."""

from __future__ import annotations

import json
import sys
from pathlib import Path

VERDICTS = {"clean", "residual", "incomplete", "refused", "inconsistent", "locked"}


def outputs(directory: Path) -> dict[str, str]:
    for name in ("execute.json", "execute-refused.json", "execute-error.json"):
        p = directory / name
        if p.exists():
            rep = json.loads(p.read_text())
            verdict = rep.get("verdict") if rep.get("verdict") in VERDICTS else "incomplete"
            return {"verdict": verdict, "failures": str(len(rep.get("failures") or {}))}
    return {"verdict": "incomplete", "failures": "0"}


def main(argv: list[str]) -> int:
    for k, v in outputs(Path(argv[0])).items():
        print(f"{k}={v}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
