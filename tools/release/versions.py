"""The one version contract (ADR 0014 D1), loaded from tools/release/versions.json.

Use `is_stable`, `is_candidate` and `is_release_or_candidate` (they use `fullmatch`: Python's `$`
also matches before a trailing newline, unlike RE2 in Terraform and ERE in bash). The compiled
patterns are exposed for `re` users that already call `fullmatch` or `match` on stripped input.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

CONTRACT_FILE = Path(__file__).with_name("versions.json")
CONTRACT = json.loads(CONTRACT_FILE.read_text())


def _compile(key: str) -> re.Pattern:
    # The contract anchors with ^ and $; fullmatch makes the anchors exact in Python.
    return re.compile(CONTRACT[key])


STABLE = _compile("stable")
CANDIDATE = _compile("candidate")
RELEASE_OR_CANDIDATE = _compile("release_or_candidate")


def is_stable(v: str) -> bool:
    return isinstance(v, str) and STABLE.fullmatch(v) is not None


def is_candidate(v: str) -> bool:
    return isinstance(v, str) and CANDIDATE.fullmatch(v) is not None


def is_release_or_candidate(v: str) -> bool:
    return isinstance(v, str) and RELEASE_OR_CANDIDATE.fullmatch(v) is not None
