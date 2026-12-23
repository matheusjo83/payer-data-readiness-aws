"""Canonical form of the one list in upstream's reports whose order says nothing (method 2, D-112 M3).

Upstream's validator summary lists its most frequent messages, highest count first. Messages with the same count
come in the order in which the files were read, which differs between two runs of the same data. The canonical form
sorts neighbours with equal counts by their content. It moves nothing else: a list that is not in descending order
stays as it is, and so does every other list, so those differences are still seen.
"""

from __future__ import annotations

import json
import re
from itertools import groupby

REPORT = re.compile(r"fhir_validation[^/]*/summary\.json")


def canonical(rel: str, doc):
    """`doc` with ties of `top_messages` in one order, if `rel` is a validator summary; otherwise unchanged."""
    if not REPORT.fullmatch(rel) or not isinstance(doc, dict) or not isinstance(doc.get("top_messages"), list):
        return doc
    ties = groupby(doc["top_messages"], key=lambda m: m["count"])
    return {**doc, "top_messages": [m for _, g in ties for m in sorted(g, key=lambda m: json.dumps(m, sort_keys=True))]}
