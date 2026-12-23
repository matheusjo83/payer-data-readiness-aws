"""Patch 0002 keeps upstream's dbt settings on every target (A-56, D-68).

Upstream v3.9.0 (item 11.4) sets `ducklake_max_retry_count: 100` on its `local` target; DuckLake's
default is 10, the configuration upstream measured failing (3 commit conflicts in 100 runs). The
object-storage targets this repository adds must carry the same settings, or the adapted pipeline
silently falls back to 10. This test reads the patched profile as text (standard library only);
tests/integration/test_dbt_settings.py checks the value DuckDB actually runs with.

Needs tools/upstream/fetch.sh and prepare.sh (skipped otherwise).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHED = ROOT / ".build" / "upstream" / "dbt" / "profiles.yml"
PRISTINE = ROOT / ".upstream" / "dbt" / "profiles.yml"
LAKEHOUSE = ROOT / ".build" / "upstream" / "ingestion" / "lakehouse.py"
TARGETS = ("local", "s3", "s3_emulator")


def outputs(text: str) -> dict[str, dict[str, str]]:
    """Each output of the profile and its `settings` (key: value), from the YAML's indentation:
    outputs at 4 spaces, their keys at 6, settings entries at 8."""
    result: dict[str, dict[str, str]] = {}
    current, in_settings = None, False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        m = re.match(r"^ {4}([A-Za-z0-9_]+):\s*$", line)
        if m:
            current, in_settings = m.group(1), False
            result[current] = {}
            continue
        if current is None:
            continue
        if indent == 6:
            in_settings = line.strip() == "settings:"
        elif indent == 8 and in_settings:
            key, _, value = line.strip().partition(":")
            result[current][key.strip()] = value.strip()
        elif indent < 4:
            current = None
    return result


@unittest.skipUnless(PATCHED.exists() and PRISTINE.exists(), "run tools/upstream/fetch.sh and prepare.sh")
class DbtProfilePatchTest(unittest.TestCase):
    def test_parser_reads_upstream_local_settings(self):
        local = outputs(PRISTINE.read_text())["local"]
        self.assertIn("ducklake_max_retry_count", local, "upstream's local target lost its settings?")

    def test_every_target_has_the_local_settings(self):
        patched = outputs(PATCHED.read_text())
        self.assertEqual(set(TARGETS), set(patched))
        upstream_local = outputs(PRISTINE.read_text())["local"]
        self.assertEqual(patched["local"], upstream_local, "patch 0002 must leave local unchanged")
        for target in TARGETS:
            with self.subTest(target=target):
                self.assertEqual(patched[target], upstream_local)

    def test_retry_count_is_not_the_duckdb_default(self):
        for target, settings in outputs(PATCHED.read_text()).items():
            with self.subTest(target=target):
                self.assertEqual(settings.get("ducklake_max_retry_count"), "100")


class ParserTest(unittest.TestCase):
    def test_missing_settings_is_detected(self):
        text = (
            "p:\n  target: local\n  outputs:\n    local:\n      type: duckdb\n      settings:\n"
            "        ducklake_max_retry_count: 100\n      threads: 4\n    s3:\n      type: duckdb\n"
            "      threads: 4\n"
        )
        parsed = outputs(text)
        self.assertEqual(parsed["local"], {"ducklake_max_retry_count": "100"})
        self.assertEqual(parsed["s3"], {})


@unittest.skipUnless(LAKEHOUSE.exists() and PRISTINE.exists(), "run tools/upstream/fetch.sh and prepare.sh")
class LakehousePatchTest(unittest.TestCase):
    def test_patch_0001_only_changes_what_it_lists(self):
        """v3.10.0 added DuckDB connection limits next to the patched lines (D-110): the patch keeps them, and
        the only upstream lines it replaces are the data path's."""
        import difflib

        before = (ROOT / ".upstream" / "ingestion" / "lakehouse.py").read_text().splitlines()
        after = LAKEHOUSE.read_text().splitlines()
        removed = [ln[2:].strip() for ln in difflib.ndiff(before, after) if ln.startswith("- ")]
        self.assertEqual(len(removed), 4, removed)
        self.assertTrue(removed[0].startswith("LAKEHOUSE_DATA_PATH "))
        self.assertTrue(removed[1].startswith("DATA_PATH = Path("))
        self.assertTrue(removed[2].startswith("options = [f\"DATA_PATH"))
        self.assertEqual(removed[3], "if not read_only:")
        self.assertIn('for setting in ("memory_limit", "threads", "temp_directory")', LAKEHOUSE.read_text())



if __name__ == "__main__":
    unittest.main()
