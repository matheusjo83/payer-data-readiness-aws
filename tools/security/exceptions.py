"""Exceptions to the scan gates, checked by a program (D-37, D-124, 0.8-109).

The five classifications are those of the original project's contract, and they are kept apart:

  component-absent, version-not-affected, vulnerability-not-applicable   release a finding, with evidence
  reduced-exposure, accepted-risk                                        release nothing that is used in operation

A finding that is known to be exploited is released only by evidence that the code is absent or not affected; an
exception given before it entered KEV stops counting by itself. Also ended without anybody's action: expiry (90 days at
the most), another version, architecture, file or identifier, and a severity worse than the one it was given for.
Standard library only.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
WAIVERS, OPERATIONAL = HERE / "waivers.json", HERE / "operational.json"
SCHEMA, VALIDITY = "pdr-exceptions/1", dt.timedelta(days=90)
EVIDENCED = ("component-absent", "version-not-affected", "vulnerability-not-applicable")
CLASSES = (*EVIDENCED, "reduced-exposure", "accepted-risk")
EXPLOITED = ("component-absent", "version-not-affected")
CI_ONLY, OPERATION = "ci-only", "operational"
ORDER = {"Negligible": 0, "Low": 1, "Medium": 2, "High": 3, "Critical": 4, "Unknown": 5}
TEXT = ("package", "version", "reason", "owner", "decision", "approved_by")


def operational(path: Path = OPERATIONAL) -> dict:
    doc = json.loads(path.read_text())
    if doc.get("schema") != "pdr-operational/1" or not doc.get("architectures") or not doc.get("images"):
        raise ValueError(f"{path.name}: not understood")
    return doc


def context_of(scope: str, op: dict) -> str:
    """Only an image listed as never used in operation is ci-only; whatever is not known is operational."""
    kind, _, name = scope.partition(":")
    return CI_ONLY if kind == "image" and name in ("dashboard", "legacy-db") and name not in op["images"] else OPERATION


def problems(w: dict, today: dt.date, op: dict) -> list[str]:
    """Why an exception does not count, whatever it is applied to."""
    out = [f"{k} is missing" for k in TEXT if not str(w.get(k) or "").strip()]
    if not re.fullmatch(r"deps|image:[a-z0-9-]+|artifact:[A-Za-z0-9._-]+", str(w.get("scope"))):
        out.append("scope is missing or generic")
    if w.get("architecture") not in ("amd64", "arm64", "any"):
        out.append("architecture is missing")
    if any(c in f"{w.get('package')}{w.get('version')}" for c in "*?"):
        out.append("generic: one package at one version")
    ids = w.get("ids")
    if not isinstance(ids, list) or not ids or not all(re.fullmatch(r"[A-Z][A-Za-z0-9]*(-[A-Za-z0-9]+)+", str(i)) for i in ids):
        out.append("ids: each vulnerability by its identifier")
    if not isinstance(w.get("evidence"), list) or not w.get("evidence"):
        out.append("evidence is missing")
    if w.get("severity") not in ORDER:
        out.append("severity it was given for is missing")
    if w.get("classification") not in CLASSES:
        out.append("classification is missing")
    if str(w.get("scope")).startswith("artifact:") and not re.fullmatch(r"[0-9a-f]{64}", str(w.get("sha256"))):
        out.append("an artifact's exception names the file's sha256")
    context = context_of(str(w.get("scope")), op)
    if w.get("context") != context:
        out.append(f"context must be {context}")
    if context == OPERATION and w.get("classification") not in EVIDENCED:
        out.append(f"{w.get('classification')} releases nothing that is used in operation")
    if w.get("revoked"):
        out.append(f"revoked: {w['revoked']}")
    try:
        approved, expires = (dt.date.fromisoformat(str(w.get(k))) for k in ("approved_on", "expires"))
    except ValueError:
        return [*out, "approved_on and expires must be dates"]
    if approved > today:
        out.append("approved in the future")
    if expires < today:
        out.append(f"expired on {expires}")
    if expires - approved > VALIDITY:
        out.append(f"longer than {VALIDITY.days} days")
    return out


def matching(w: dict, scope: str, architecture: str, finding: dict) -> bool:
    return (w.get("scope") == scope and w.get("package") == finding["package"] and w.get("version") == finding["version"]
            and w.get("architecture") in ("any", architecture) and bool(set(finding["ids"]) & set(w.get("ids") or []))
            and (not scope.startswith("artifact:") or w.get("sha256") in finding.get("files", [])))


def releases(w: dict, finding: dict) -> str:
    """"" when a valid exception releases the finding; otherwise why it stopped counting."""
    if finding.get("exploited") and w["classification"] not in EXPLOITED:
        return "known to be exploited: revoked"
    if ORDER.get(finding.get("severity") or "Unknown", 5) > ORDER[w["severity"]]:
        return "the severity is worse than when it was given"
    return ""


def load(path: Path = WAIVERS) -> list[dict]:
    doc = json.loads(path.read_text())
    if doc.get("schema") != SCHEMA or not isinstance(doc.get("waivers"), list):
        raise ValueError(f"{path.name}: not a {SCHEMA} document")
    return doc["waivers"]
