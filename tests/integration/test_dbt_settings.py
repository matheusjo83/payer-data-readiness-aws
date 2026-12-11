"""The DuckLake retry count dbt actually runs with, per target of the patched profile (A-56, D-68).

Upstream v3.9.0 (item 11.4) sets `ducklake_max_retry_count: 100` in dbt's `local` target; patch 0002
adds the `s3` and `s3_emulator` targets. Each target here is opened by dbt itself (dbt-duckdb,
the DuckLake catalog attached in PostgreSQL) and asked `current_setting('ducklake_max_retry_count')`.
A control without the settings block reads DuckDB's default, so a silent fall back to 10 shows.

Needs: tools/upstream/fetch.sh and prepare.sh; PDR_TEST_CATALOG (libpq string of a PostgreSQL
database for the catalog); PDR_TEST_S3_ENDPOINT (moto); dbt-duckdb from tools/requirements-dev.txt.
Skipped unless PDR_INTEGRATION=1. No real AWS: fixed dummy credentials, the emulator only.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / ".build" / "upstream" / "dbt" / "profiles.yml"
ENABLED = os.environ.get("PDR_INTEGRATION") == "1"
EMULATOR_CREDENTIALS = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}
MARK = "PDR_SETTING="
MACRO = (
    "{% macro pdr_setting() %}\n"
    "  {% set r = run_query(\"select current_setting('ducklake_max_retry_count')\") %}\n"
    "  {{ log('" + MARK + "' ~ r.columns[0].values()[0], info=True) }}\n"
    "{% endmacro %}\n"
)
SETTINGS_BLOCK = "      settings:\n        ducklake_max_retry_count: 100\n"


def dbt_bin() -> str:
    return shutil.which("dbt") or str(Path(sys.executable).with_name("dbt"))


@unittest.skipUnless(ENABLED and PROFILE.exists(), "set PDR_INTEGRATION=1 after prepare.sh (needs PostgreSQL, moto)")
class EffectiveDbtSettingsTest(unittest.TestCase):
    def effective(self, profile_text: str, target: str) -> str:
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as data:
            project = Path(d)
            (project / "macros").mkdir()
            (project / "macros" / "pdr_setting.sql").write_text(MACRO)
            (project / "dbt_project.yml").write_text(
                "name: pdr_settings_probe\nversion: '1.0'\nconfig-version: 2\nprofile: payer_data_readiness\n")
            (project / "profiles.yml").write_text(profile_text)
            env = {
                "PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"),
                "DBT_TARGET": target, "LAKEHOUSE_CATALOG": os.environ["PDR_TEST_CATALOG"],
                "LAKEHOUSE_DATA_PATH": data + "/", "LAKEHOUSE_S3_ENDPOINT": os.environ["PDR_TEST_S3_ENDPOINT"],
                "AWS_DEFAULT_REGION": "us-east-1", **EMULATOR_CREDENTIALS,
            }
            r = subprocess.run([dbt_bin(), "run-operation", "pdr_setting", "--profiles-dir", "."], cwd=project,
                               env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            values = [ln.split(MARK, 1)[1].strip() for ln in r.stdout.splitlines() if MARK in ln]
            self.assertEqual(len(values), 1, r.stdout)
            return values[0]

    def test_every_target_runs_with_100_retries(self):
        text = PROFILE.read_text()
        for target in ("local", "s3", "s3_emulator"):
            with self.subTest(target=target):
                self.assertEqual(self.effective(text, target), "100")

    def test_control_without_settings_reads_duckdbs_default(self):
        text = PROFILE.read_text()
        self.assertEqual(text.count(SETTINGS_BLOCK), 3, "one settings block per target expected")
        self.assertEqual(self.effective(text.replace(SETTINGS_BLOCK, ""), "s3_emulator"), "10")


if __name__ == "__main__":
    unittest.main()
