"""What a scan was asked with, and whether that can be trusted today (0.8-109, D-125).

- the scanner's database: version, build time, source and checksum; more than 24 hours old, or unidentified: refused;
- the canaries: old releases with known flaws, one for each way of matching. A scanner that finds nothing in one of them
  says nothing about the artifacts either;
- CISA's catalog of known exploited vulnerabilities (KEV), with its version, retrieval time and SHA-256, compared with
  every finding of the whole inventory, whatever its severity.

    python tools/security/sources.py kev --out FILE     fetch the catalog and its record (FILE and FILE.meta.json)

Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

MAX_AGE = dt.timedelta(hours=24)  # the database, KEV and the scan, at the decision (the contract's limit)
# CISA's own mirror of the catalog: cisa.gov refuses some hosted runners.
KEV_URL = "https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json"
CANARIES = Path(__file__).resolve().parent / "canaries.cdx.json"
CVE = re.compile(r"CVE-\d{4}-\d{4,}")


class Untrusted(Exception):
    """The scan cannot be used: it is not a result without findings."""


def when(text: object) -> dt.datetime:
    try:
        t = dt.datetime.fromisoformat(str(text))
    except ValueError as exc:
        raise Untrusted(f"not a time: {str(text)[:40]!r}") from exc
    if t.tzinfo is None:
        raise Untrusted(f"a time without a zone: {text}")
    return t


def fresh(what: str, at: object, now: dt.datetime) -> None:
    age = now - when(at)
    if age < -dt.timedelta(minutes=5):
        raise Untrusted(f"{what} is from the future ({at})")
    if age > MAX_AGE:
        raise Untrusted(f"{what} is older than {MAX_AGE.total_seconds() / 3600:.0f} hours ({at})")


def database(report: dict, now: dt.datetime) -> dict:
    """The identity of Grype's database, from the report itself."""
    d = report.get("descriptor") or {}
    status = (d.get("db") or {}).get("status") or {}
    source = str(status.get("from") or "")
    checksum = re.search(r"checksum=(sha256:[0-9a-f]{64})", urllib.parse.unquote(source))
    if not d.get("version") or not status.get("schemaVersion") or not status.get("built"):
        raise Untrusted("the report does not say which scanner and database it used")
    if not checksum:
        raise Untrusted("the database has no checksum")
    if status.get("valid") is not True or status.get("error"):
        raise Untrusted("the scanner says that its database is not valid")
    fresh("the scanner's database", status["built"], now)
    return {"scanner": d.get("name"), "scanner_version": d["version"], "schema": status["schemaVersion"],
            "built": status["built"], "source": source.split("?")[0], "checksum": checksum[1]}


def check_canaries(report: dict, canaries: Path = CANARIES) -> int:
    expected = {c["name"] for c in json.loads(canaries.read_text())["components"]}
    missing = expected - {m["artifact"]["name"] for m in report.get("matches", [])}
    if not expected or missing:
        raise Untrusted(f"nothing found in the canaries {', '.join(sorted(missing))}: the scanner or its database does not work")
    return len(expected)


class Kev:
    def __init__(self, ids: set[str], record: dict):
        self.ids, self.record = ids, record

    def hits(self, ids: list[str]) -> list[str]:
        """The exploited CVEs among the identifiers of a finding. Bitnami names its copies after the CVE without the prefix
        (BIT-product-2026-12345); in other series, such as GO-2025-4008, the same digits mean another flaw."""
        text = " ".join(ids)
        named = {f"CVE-{y}-{n}" for y, n in re.findall(r"\bBIT-[a-z0-9-]+?-(\d{4})-(\d{4,})\b", text)}
        return sorted((set(CVE.findall(text)) | named) & self.ids)


def load_kev(path: Path, now: dt.datetime) -> Kev:
    try:
        data, meta = path.read_bytes(), json.loads(Path(f"{path}.meta.json").read_text())
        doc = json.loads(data)
        listed = [v["cveID"] for v in doc["vulnerabilities"]]
        version, count = doc["catalogVersion"], doc["count"]
        said = {k: meta[k] for k in ("source", "retrieved_at", "sha256")}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Untrusted(f"KEV: missing or not understood ({type(exc).__name__})") from exc
    if hashlib.sha256(data).hexdigest() != said["sha256"]:
        raise Untrusted("KEV: the file is not the one that was retrieved")
    if not listed or count != len(listed) or not all(CVE.fullmatch(c) for c in listed):
        raise Untrusted("KEV: an empty or incomplete catalog")
    fresh("KEV", said["retrieved_at"], now)
    return Kev(set(listed), {**said, "catalog_version": version, "vulnerabilities": len(listed)})


def fetch_kev(out: Path, get=None, now: dt.datetime | None = None) -> dict:
    def download() -> bytes:
        for wait in (3, 10, 0):
            try:
                with urllib.request.urlopen(KEV_URL, timeout=30) as r:
                    return r.read()
            except OSError:
                if not wait:
                    raise
                time.sleep(wait)
        raise AssertionError
    data = (get or download)()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    at = (now or dt.datetime.now(dt.UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = {"source": KEV_URL, "retrieved_at": at, "sha256": hashlib.sha256(data).hexdigest()}
    Path(f"{out}.meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    return load_kev(out, now or dt.datetime.now(dt.UTC)).record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=["kev"])
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    try:
        print(json.dumps(fetch_kev(a.out)))
    except (Untrusted, OSError) as exc:
        print(f"KEV not usable: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
