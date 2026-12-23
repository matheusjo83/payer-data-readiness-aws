#!/usr/bin/env python3
"""A readable copy of a C1 pair whose contract.json lost its escaped quotes (0.8-103, D-116).

    python tools/contract/derive_evidence.py KEPT --out DIR

Until 2026-12-23 the sanitizer took the backslash before the quote that follows an ARN inside a string,
so the kept contract.json does not parse. KEPT is the published c1-contract directory. It is only read:
its SHA256SUMS must match before and after. DIR gets every file; the only change is that backslash, put
back after a placeholder where the JSON needs it. derivation.json records, for each file, the checksums
of both and the bytes added, and comparing the two runs again must give the kept results.

The unsanitized files existed only on the runner. This is a derived copy, never the original.
Standard library only, no cloud call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.contract import compare_runs
from tools.security.sanitize import Sanitizer, is_json

LOST = re.compile(r'(?<=\\")(<arn-[0-9]+>)(?=")')  # opened by an escaped quote, closed by a bare one


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked(kept: Path) -> dict[str, str]:
    """{file: checksum} of KEPT, or a refusal: every file listed, none changed."""
    sums = {name: digest for digest, name in (x.split("  ", 1) for x in (kept / "SHA256SUMS").read_text().splitlines())}
    found = {p.relative_to(kept).as_posix(): sha256(p.read_bytes()) for p in kept.rglob("*") if p.is_file()}
    found.pop("SHA256SUMS")
    if found != sums:
        raise SystemExit(f"{kept}: the files are not those of SHA256SUMS")
    return sums


def repaired(text: str) -> tuple[str, int]:
    return LOST.subn(r"\1\\", text)


def derive(kept: Path, out: Path) -> dict:
    sums, files = checked(kept), {}
    if out.exists():
        raise SystemExit(f"{out} exists")
    for name in sorted(sums):
        data, added = (kept / name).read_bytes(), 0
        if name.endswith(".json") and not is_json(data.decode()):
            text, added = repaired(data.decode())
            if not is_json(text):
                raise SystemExit(f"{name}: not JSON after the repair")
            data = text.encode()
        if Sanitizer().text(data.decode()) != data.decode():
            raise SystemExit(f"{name}: holds a value the sanitizer removes")
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(data)
        files[name] = {"kept_sha256": sums[name], "derived_sha256": sha256(data), "backslashes_added": added}
    before = json.loads((kept / "comparison.json").read_text())
    after = compare_runs.compare([compare_runs.read_run(out / f"run-{n}") for n in (1, 2)])
    results = [c for c in before["exact"] if c != "conditions"]
    differ = [c for c in results if before["exact"][c] != after["exact"][c]]
    if differ or not (after["passed"] and before["passed"]) or after["observed"] != before["observed"]:
        raise SystemExit(f"the derived copy gives other results: {differ or 'verdict or observed values'}")
    record = {"schema": "pdr-c1-derived/1", "class": "derived", "of": sha256((kept / "SHA256SUMS").read_bytes()),
              "commit": before["exact"]["conditions"]["commit"], "rule": "one backslash after an ARN placeholder that an escaped quote opens and a bare one closes",
              "changed": sorted(n for n, f in files.items() if f["backslashes_added"]), "results_equal": results,
              "contract_sha256": {"published": before["exact"]["conditions"]["contract sha256"], "of the masked text": after["exact"]["conditions"]["contract sha256"]},
              "files": files}
    (out / "derivation.json").write_text(json.dumps(record, indent=1) + "\n")
    names = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    (out / "SHA256SUMS").write_text("".join(f"{sha256((out / n).read_bytes())}  {n}\n" for n in names))
    checked(kept)
    return record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("kept", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="a new directory")
    args = ap.parse_args(argv)
    r = derive(args.kept, args.out)
    print(json.dumps({k: r[k] for k in ("changed", "results_equal", "contract_sha256")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
