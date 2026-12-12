"""B2 (D-89) through pdr-step: a producing step publishes its output after success only, a
consuming step restores and verifies it before upstream runs, and a missing manifest stops the
step with exit code 3 before upstream runs. Seed on aws needs the legacy database settings."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEP = ROOT / "adapters" / "bin" / "pdr-step"

MAKEFILE = """\
PY ?= python
pbm:
\t@mkdir -p data/pbm && echo "member,ndc" > data/pbm/claims.csv
synthea:
\t@mkdir -p data/synthea/fhir && echo '{"resourceType":"Patient"}' > data/synthea/fhir/Patient.ndjson
load-pbm:
\t@test -f data/pbm/claims.csv && cp data/pbm/claims.csv $(OUT)/seen.csv
load-fhir:
\t@test -f data/synthea/fhir/Patient.ndjson
"""

FAILING = MAKEFILE.replace('echo "member,ndc" > data/pbm/claims.csv', 'echo "partial" > data/pbm/claims.csv && exit 1')


class StepArtifactsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.store = base / "prepared" / "dep-0001"
        self.ups = {}
        for name in ("producer", "consumer"):
            up = base / name
            up.mkdir()
            (up / "Makefile").write_text(MAKEFILE)
            (up / "UPSTREAM").write_text("v3.9.0 0123456789abcdef0123456789abcdef01234567\n")
            # load-pbm runs upstream's script directly (step.TASKS): a stand-in that needs the feed
            (up / "ingestion").mkdir()
            (up / "ingestion/load_pbm.py").write_text(
                "import pathlib, sys\nsys.exit(0 if pathlib.Path('data/pbm/claims.csv').is_file() else 9)\n")
            self.ups[name] = up

    def tearDown(self):
        self.tmp.cleanup()

    def step(self, where, step, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("PDR_", "LEGACY_PG", "LAKEHOUSE_", "AWS_"))}
        e.update({"PDR_UPSTREAM_DIR": str(self.ups[where]), "PDR_RESULTS_DIR": str(Path(self.tmp.name) / f"r-{where}"),
                  "PDR_DBT_LOCK": "off", "PDR_ARTIFACTS": f"{self.store}/", "PDR_DEPLOYMENT_ID": "dep-0001", **env})
        r = subprocess.run([str(STEP), step], env=e,
                           capture_output=True, text=True, timeout=120)
        rec = json.loads((Path(e["PDR_RESULTS_DIR"]) / f"{step}.json").read_text())
        return r, rec

    def test_producer_then_consumer_in_separate_trees(self):
        r, rec = self.step("producer", "pbm")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(rec["artifacts_published"]["files"], 1)
        manifest = json.loads((self.store / "pbm/manifest.json").read_text())
        self.assertEqual(manifest["upstream_commit"], "0123456789abcdef0123456789abcdef01234567")
        r, rec = self.step("consumer", "load-pbm")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(rec["artifacts_restored"], {"pbm": 1})

    def test_consumer_without_manifest_stops_before_upstream(self):
        r, rec = self.step("consumer", "load-fhir")
        self.assertEqual(r.returncode, 3)
        self.assertIn("run synthea first", rec["error"])
        self.assertNotIn("seconds", rec)  # upstream never ran

    def test_failed_producer_publishes_nothing(self):
        (self.ups["producer"] / "Makefile").write_text(FAILING)
        r, rec = self.step("producer", "pbm")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("artifacts_published", rec)
        self.assertFalse((self.store / "pbm/manifest.json").exists())

    def test_another_deployments_prefix_is_refused(self):
        r, rec = self.step("producer", "pbm", PDR_ARTIFACTS=f"{self.tmp.name}/prepared/other-0002/")
        self.assertEqual(r.returncode, 2)
        self.assertIn("PDR_DEPLOYMENT_ID", rec["error"])

    def test_seed_on_aws_needs_the_legacy_database(self):
        r, rec = self.step("producer", "seed", PDR_PLATFORM="aws")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("legacy database", rec["error"])


if __name__ == "__main__":
    unittest.main()
