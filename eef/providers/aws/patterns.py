"""AWS sensitive-value pattern pack for eef.core.sanitize.Sanitizer.

Not a second sanitizer: the pack is built from this repository's single pattern table,
tools/security/patterns.py (REPLACE: account IDs, ARNs, endpoints, access keys, tokens, ...),
which check_repo.py and tools/security/sanitize.py already use. A pattern added there is in the
EEF sanitizer too.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.security.patterns import REPLACE

PACK: dict[str, re.Pattern] = {kind: rx for kind, (rx, _) in REPLACE.items()}
