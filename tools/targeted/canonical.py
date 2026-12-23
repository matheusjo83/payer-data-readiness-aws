#!/usr/bin/env python3
"""Study for 0.8-100 (D-111): a canonical form for one list whose order says nothing. NOT part of the comparison.

`tools/equivalence/compare.py` does not use this file, and nothing here changes a criterion or a recorded verdict.

Upstream's validator summary lists its most frequent messages, highest count first. Messages with the same count
come in the order in which the files were read, which differs between two runs of the same data. The canonical form
sorts neighbours with equal counts by resource, severity and message. It moves nothing else: a list that is not in
descending order stays as it is, and so does every other list, so those differences are still seen.

    python tools/targeted/canonical.py EVIDENCE_DIR...    (artifacts of finished runs; prints a simulation)
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from itertools import groupby
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.equivalence import compare

REPORT = re.compile(r"fhir_validation[^/]*/summary\.json")


def canonical(rel: str, doc):
    """`doc` with ties of `top_messages` in one order, if `rel` is a validator summary; otherwise unchanged."""
    if not REPORT.fullmatch(rel) or not isinstance(doc, dict) or not isinstance(doc.get("top_messages"), list):
        return doc
    ties = groupby(doc["top_messages"], key=lambda m: m["count"])
    return {**doc, "top_messages": [m for _, g in ties for m in sorted(g, key=lambda m: json.dumps(m, sort_keys=True))]}


def differences(ref: Path, other: Path, declared: dict, *, canon: bool) -> list[str]:
    """What the official report comparison lists for two `reports/data` directories, on canonical copies if asked."""
    with tempfile.TemporaryDirectory() as t:
        sides = []
        for name, src in (("ref", ref), ("other", other)):
            for p in src.rglob("*.json"):
                rel, dst = p.relative_to(src).as_posix(), Path(t, name, p.relative_to(src))
                dst.parent.mkdir(parents=True, exist_ok=True)
                if canon and REPORT.fullmatch(rel):
                    dst.write_text(json.dumps(canonical(rel, json.loads(p.read_text()))))
                else:
                    shutil.copyfile(p, dst)
            sides.append(Path(t, name))
        reports = compare.compare_reports(*sides, declared)["reports"]
    return [f"{rel} {p}" for rel, r in reports.items() for p in (r.get("difference_paths") or ([] if r["equal"] else ["(missing)"]))]


def main(argv=None) -> int:
    declared = json.loads((ROOT / "tools/equivalence/volatile.json").read_text())["report_values"]
    print("SIMULATION (0.8-100): differing report values, as compared today and in canonical form. No verdict changes.")
    for root in map(Path, argv or sys.argv[1:]):
        for ref in sorted(root.glob("eq-*-reference")):
            for side in ("control", "adapted"):
                other = ref.with_name(ref.name.replace("-reference", f"-{side}"))
                if (other / "reports/data").is_dir():
                    a, b = (differences(ref / "reports/data", other / "reports/data", declared, canon=c) for c in (False, True))
                    new = len(set(b) - set(a))
                    print(f"{root.parent.name} {ref.name.removeprefix('eq-').removesuffix('-reference'):18} {side:8} "
                          f"today {len(a):4}  canonical {len(b):4}  only in canonical {new}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
