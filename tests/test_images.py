"""Static checks of the image definitions (0.3-01): bases pinned by digest and recorded in
upstream.lock; the API image's packages equal upstream's gateway image."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "upstream.lock").read_text())["pinned"]["container_images"]["by_digest"]
REF = re.compile(r"([a-z0-9./_-]+:[A-Za-z0-9._-]+)@(sha256:[0-9a-f]{64})")


class ImagesTest(unittest.TestCase):
    def test_every_base_is_pinned_and_locked(self):
        for dockerfile in (ROOT / "images").glob("*/Dockerfile"):
            stages = {"scratch"}  # 0.8-81: an earlier stage of the same file, or the empty base, is not a base image
            for line in dockerfile.read_text().splitlines():
                if line.startswith("FROM "):
                    words = line.split()
                    if len(words) == 4 and words[2].upper() == "AS":
                        stages.add(words[3])
                    if words[1] in stages - {words[-1]} or words[1] == "scratch":
                        continue
                    m = REF.search(line)
                    self.assertIsNotNone(m, f"{dockerfile}: base not pinned by digest: {line}")
                    self.assertEqual(LOCK.get(m.group(1)), m.group(2), f"{dockerfile}: {m.group(1)} not as in upstream.lock")

    def test_named_contexts_match_the_lock(self):
        text = (ROOT / "images" / "build.sh").read_text().replace("docker-image://", " ")
        refs = [r for r in REF.findall(text) if not r[0].startswith("moby/buildkit:")]
        self.assertEqual({r for r, _ in refs}, {"python:3.12-slim", "postgres:16"})
        # The build tool (O-2): the reproducible builder's BuildKit, pinned by digest (not a base).
        self.assertRegex(text, r'BUILDKIT="moby/buildkit:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}"')
        for ref, digest in refs:
            self.assertEqual(LOCK[ref], digest)

    def test_ci_and_test_images_match_the_lock(self):
        for path in (ROOT / ".github" / "workflows").glob("*.yml"):
            for ref, digest in REF.findall(path.read_text()):
                self.assertEqual(LOCK.get(ref), digest, f"{path.name}: {ref}")

    @unittest.skipUnless((ROOT / ".upstream" / "fhir" / "gateway" / "Dockerfile").is_file(), "run tools/upstream/fetch.sh")
    def test_api_packages_equal_upstream_gateway_image(self):
        def pins(text):
            line = next(l for l in text.splitlines() if "pip install" in l)
            return sorted(re.findall(r'"?([A-Za-z0-9_.\[\]-]+==[0-9.]+)"?', line))
        ours = pins((ROOT / "images" / "api" / "Dockerfile").read_text())
        theirs = pins((ROOT / ".upstream" / "fhir" / "gateway" / "Dockerfile").read_text())
        self.assertEqual(ours, theirs)
        self.assertEqual(len(ours), 3)

    def test_images_run_as_non_root(self):
        for dockerfile in (ROOT / "images").glob("*/Dockerfile"):
            users = [l for l in dockerfile.read_text().splitlines() if l.startswith("USER ")]
            self.assertTrue(users and users[-1].split()[1] not in ("0", "root"), dockerfile)


    def test_pipeline_python_packages_are_all_fixed(self):
        """0.8-106 (D-120): exact versions only, the adapters' own pins repeated, and a build that refuses
        any package that is missing, extra or at another version."""
        folder = ROOT / "images" / "pipeline"
        lines = [l for l in (folder / "constraints.txt").read_text().splitlines() if not l.startswith("#")]
        for line in lines:
            self.assertRegex(line, r"^[A-Za-z0-9._-]+==[A-Za-z0-9.+!]+$")
        fixed = dict(l.split("==") for l in lines)
        self.assertEqual(len(fixed), len(lines))
        for name in ("botocore", "s3transfer", "urllib3", "jmespath", "python-dateutil"):
            self.assertIn(name, fixed)
        for line in (folder / "requirements.txt").read_text().splitlines():
            if line and not line.startswith("#"):
                self.assertIn(line, lines)
        install = next(l for l in (folder / "Dockerfile").read_text().replace("\\\n", " ").splitlines() if "pip install" in l)
        self.assertIn("--no-deps", install)
        self.assertIn("-r /tmp/constraints.txt", install)
        self.assertIn("pip check > /tmp/check.txt", install)
        self.assertIn("which is not installed.\" | diff - /tmp/check.txt", install)
        self.assertIn("grep -v '^#' /tmp/constraints.txt | diff - /tmp/installed.txt", install)

    def test_dbt_experimental_parser_is_left_out(self):
        """D-125: the native program is not listed, the build accepts only its absence, and the smoke test looks for it."""
        folder = ROOT / "images" / "pipeline"
        self.assertNotIn("experimental-parser", (folder / "constraints.txt").read_text())
        dbt = next(l for l in (folder / "constraints.txt").read_text().splitlines() if l.startswith("dbt-core=="))
        self.assertIn(f"dbt-core {dbt.split('==')[1]} requires dbt-core-experimental-parser, which is not installed.",
                      (folder / "Dockerfile").read_text())
        self.assertIn("! command -v dbt-core-experimental-parser", (ROOT / "images" / "smoke.sh").read_text())
        for path in [*(ROOT / "adapters").rglob("*"), *(ROOT / "patches").rglob("*"), *(ROOT / "infra").rglob("*.tf")]:
            if path.is_file() and "__pycache__" not in path.parts:
                self.assertNotRegex(path.read_text(errors="replace"), r"(?i)use[-_]v2[-_]parser", path)


if __name__ == "__main__":
    unittest.main()
