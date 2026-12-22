"""Unit tests of the pdr-step entry point against a fake upstream Makefile."""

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
seed:
\t@echo seeding
dbt:
\t@exit 1
synthea:
\t@sleep 30
changes:
\t@command -v docker > $(OUT)/which-docker && docker stats --no-stream payer-legacy-db
scale:
\t@echo "$(SCALE)" > $(OUT)/scale-arg
\t@mkdir -p data/scale/$(firstword $(SCALE))x && echo '{"steps": [{"step": "dbt_full", "peak_rss_mb": 900.0}], "machine": {"duckdb_memory_limit": "10991MB"}}' > data/scale/$(firstword $(SCALE))x/benchmark.json
pa-review:
\t@echo "$$DQ_COMMIT $$EVIDENCE_PIPELINE_COMMIT $$DQ_RELEASE" > $(OUT)/ident
"""


class PdrStepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.up = Path(self.tmp.name) / "upstream"
        self.up.mkdir()
        (self.up / "Makefile").write_text(MAKEFILE)
        (self.up / "UPSTREAM").write_text("v3.5.0 fb4d00535af4422fb8297bc9f24aa3a24bcc0dd8\n")
        (self.up / "PATCHES").write_text("abc  0001-x.patch\n")
        self.results = Path(self.tmp.name) / "results"

    def tearDown(self):
        self.tmp.cleanup()

    def step(self, *args, **env):
        e = {**os.environ, "PDR_UPSTREAM_DIR": str(self.up), "PDR_RESULTS_DIR": str(self.results),
             "PDR_DBT_LOCK": "off", **env}
        e.pop("PDR_DOCKER_LOG", None)
        return subprocess.run([str(STEP), *args], env=e, capture_output=True, text=True, timeout=120)

    def result(self, step):
        return json.loads((self.results / f"{step}.json").read_text())

    def test_success_writes_the_result_file(self):
        r = self.step("seed")
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.result("seed")
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["upstream"]["commit"], "fb4d00535af4422fb8297bc9f24aa3a24bcc0dd8")
        self.assertEqual(res["upstream"]["patches"], [{"sha256": "abc", "name": "0001-x.patch"}])
        for key in ("started_at", "ended_at", "seconds", "peak_rss_mb", "cpu_model", "cpu_count", "architecture"):
            self.assertIn(key, res)
        self.assertEqual(json.loads(r.stdout.splitlines()[-1])["exit_code"], 0)

    def test_pinned_identity_reaches_upstream_evidence(self):
        # v3.6.0's evidence packages read the commit from git; the build copy has none (D-50)
        for k in ("DQ_COMMIT", "EVIDENCE_PIPELINE_COMMIT", "DQ_RELEASE"):
            os.environ.pop(k, None)
        r = self.step("pa-review", OUT=self.tmp.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        sha = "fb4d00535af4422fb8297bc9f24aa3a24bcc0dd8"
        self.assertEqual((Path(self.tmp.name) / "ident").read_text().split(), [sha, sha, "v3.5.0"])
        # a value set by the caller wins
        r = self.step("pa-review", OUT=self.tmp.name, DQ_COMMIT="c" * 40)
        self.assertEqual((Path(self.tmp.name) / "ident").read_text().split()[0], "c" * 40)

    def test_scale_records_the_memory_facts_apart(self):
        fhir = self.up / "data" / "synthea" / "fhir"
        fhir.mkdir(parents=True)
        (fhir / "Patient.ndjson").write_text("{}\n")
        r = self.step("scale", "SCALE=1", OUT=self.tmp.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        mem = self.result("scale")["memory"]
        self.assertEqual(mem["duckdb_memory_limit"]["as_written"], "10991MB")
        self.assertEqual(mem["process_peak"]["by_step_mb"]["dbt_full"], 900.0)
        self.assertIn("effective", mem["container_limit"])

    def test_failure_is_exit_1(self):
        r = self.step("dbt")
        self.assertEqual(r.returncode, 1)
        self.assertNotEqual(self.result("dbt")["upstream_exit_code"], 0)

    def test_timeout_is_exit_124(self):
        r = self.step("synthea", PDR_STEP_TIMEOUT="1")
        self.assertEqual(r.returncode, 124)
        self.assertLess(self.result("synthea")["seconds"], 20)

    def test_shim_is_first_on_path(self):
        r = self.step("changes", PDR_PLATFORM="aws", OUT=self.tmp.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        which = Path(self.tmp.name, "which-docker").read_text().strip()
        self.assertEqual(Path(which).resolve(), (ROOT / "adapters" / "bin" / "docker").resolve())
        calls = (self.results / "changes.docker-calls.jsonl").read_text().splitlines()
        self.assertEqual(json.loads(calls[0])["op"], "stats")

    def test_arguments_are_make_variables_from_an_allowlist(self):
        fhir = self.up / "data" / "synthea" / "fhir"
        fhir.mkdir(parents=True)
        (fhir / "Patient.ndjson").write_text("{}\n")
        r = self.step("scale", "SCALE=1 10", OUT=self.tmp.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(Path(self.tmp.name, "scale-arg").read_text().strip(), "1 10")
        self.assertEqual(self.step("scale", "PY=/bin/sh").returncode, 2)
        self.assertEqual(self.step("seed", "SCALE=1").returncode, 2)
        self.assertEqual(self.step("scale", "SCALE=1;rm").returncode, 2)

    def test_precondition_is_exit_3(self):
        self.assertEqual(self.step("scale").returncode, 3)
        self.assertEqual(self.result("scale")["exit_code"], 3)

    def test_unknown_step_is_exit_2_without_a_file(self):
        r = self.step("../../evil")
        self.assertEqual(r.returncode, 2)
        self.assertFalse(any(self.results.rglob("*.json")) if self.results.exists() else False)
        self.assertEqual(self.step("up").returncode, 2)

    def test_slot_drill_uses_the_adapter_on_aws(self):
        # The fake upstream has no scripts/slot_drill.py: the adapter fails importing it, which
        # proves it ran instead of the make target (the real drill is an integration test).
        r = self.step("slot-drill", PDR_PLATFORM="aws")
        self.assertEqual(r.returncode, 1)
        self.assertIn("slot_drill", r.stderr)
        self.assertEqual(self.result("slot-drill")["variant"], "adapter (D-28)")
        r = self.step("slot-drill", PDR_SLOT_DRILL="adapter")
        self.assertEqual(self.result("slot-drill")["variant"], "adapter (D-28)")

    def test_missing_upstream_is_exit_2(self):
        r = self.step("seed", PDR_UPSTREAM_DIR=self.tmp.name)
        self.assertEqual(r.returncode, 2)


class WorkingCopyTest(unittest.TestCase):
    """0.8-76, 0.8-83: on a read-only root every step runs in a writable copy of upstream."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.up = self.base / "upstream"
        self.up.mkdir()
        # as synthea and dbt do: write into upstream's own tree
        (self.up / "Makefile").write_text("seed:\n\t@mkdir -p data/synthea && echo x > data/synthea/out\n")
        (self.up / "UPSTREAM").write_text("v3.5.0 fb4d00535af4422fb8297bc9f24aa3a24bcc0dd8\n")
        self.work = self.base / "scratch" / "upstream"

    def tearDown(self):
        for p in sorted(self.base.rglob("*"), reverse=True):  # restore write access before cleanup
            if not p.is_symlink():
                p.chmod(0o700)
        self.tmp.cleanup()

    def step(self, *args, **env):
        e = {**os.environ, "PDR_UPSTREAM_DIR": str(self.up), "PDR_RESULTS_DIR": str(self.base / "scratch" / "results"),
             "PDR_WORK_DIR": str(self.work), "PDR_DBT_LOCK": "off", **env}
        e.pop("PDR_DOCKER_LOG", None)
        return subprocess.run([str(STEP), *args], env=e, capture_output=True, text=True, timeout=120)

    def test_the_step_writes_in_the_copy_and_never_in_upstream(self):
        for p in [self.up, *self.up.rglob("*")]:
            p.chmod(0o500 if p.is_dir() else 0o400)  # upstream read-only, as on the task's root
        r = self.step("seed")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.work / "data/synthea/out").is_file())
        self.assertFalse((self.up / "data").exists())
        res = json.loads((self.base / "scratch/results/seed.json").read_text())
        self.assertEqual(res["working_copy"], {"linked": []})
        self.assertEqual(res["upstream"]["commit"], "fb4d00535af4422fb8297bc9f24aa3a24bcc0dd8")

    def test_a_retry_replaces_an_earlier_copy(self):
        self.assertEqual(self.step("seed").returncode, 0)
        (self.work / "leftover").write_text("x")
        self.assertEqual(self.step("seed").returncode, 0)
        self.assertFalse((self.work / "leftover").exists())

    def test_a_directory_that_is_not_a_copy_is_refused_and_kept(self):
        self.work.mkdir(parents=True)
        (self.work / "precious").write_text("x")
        r = self.step("seed")
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a working copy", r.stderr)
        self.assertTrue((self.work / "precious").is_file())

    def test_an_unwritable_scratch_fails_cleanly(self):
        # 0.8-83: on Fargate an undeclared volume belongs to root; the step must say so, not crash
        (self.base / "scratch").mkdir()
        (self.base / "scratch").chmod(0o500)
        r = self.step("seed")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("working copy not made", r.stderr)
        self.assertIn("result not written", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_overlapping_directories_are_refused(self):
        r = self.step("seed", PDR_WORK_DIR=str(self.up / "copy"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("overlaps", r.stderr)

    def test_mount_points_are_linked_not_copied(self):
        import sys
        sys.path.insert(0, str(ROOT / "adapters"))
        from pdr_adapters.step import working_copy
        keys = self.up / "data" / "fhir_auth" / "keys"
        keys.mkdir(parents=True)
        (keys / "k.pem").write_text("secret")
        linked = working_copy(self.up, self.work, is_mount=lambda p: Path(p) == keys)
        self.assertEqual(linked, ["data/fhir_auth/keys"])
        copy = self.work / "data" / "fhir_auth" / "keys"
        self.assertTrue(copy.is_symlink())
        self.assertEqual(os.readlink(copy), str(keys.resolve()))
        self.assertEqual((copy / "k.pem").read_text(), "secret")  # read through the link

    def test_an_empty_mount_point_is_not_used(self):
        # The key writer declares no key volume: whatever the platform mounts there, the keys it makes
        # stay in the working copy, which the step can always write.
        import sys
        sys.path.insert(0, str(ROOT / "adapters"))
        from pdr_adapters.step import working_copy
        keys = self.up / "data" / "fhir_auth" / "keys"
        keys.mkdir(parents=True)
        keys.chmod(0o555)
        self.assertEqual(working_copy(self.up, self.work, is_mount=lambda p: Path(p) == keys), [])
        copy = self.work / "data" / "fhir_auth" / "keys"
        self.assertFalse(copy.is_symlink())
        (copy / "new.pem").write_text("key")

    def test_c24_on_aws_a_step_with_inputs_needs_them_before_upstream_runs(self):
        good = self.base / "inputs"
        good.mkdir()
        (good / "manifest.json").write_text(json.dumps({"files": {"s.jar": {
            "kind": "synthea", "target": "tools/s.jar", "sha256": "0" * 64}}}))
        for label, env, code, message in (
                ("PDR_INPUTS not set", {}, 2, "PDR_INPUTS is not set"),
                ("no manifest", {"PDR_INPUTS": str(self.base / "none")}, 3, "no manifest.json"),
                ("file missing", {"PDR_INPUTS": str(good)}, 3, "s.jar not staged")):
            with self.subTest(label):
                r = self.step("synthea", PDR_PLATFORM="aws", **env)
                self.assertEqual(r.returncode, code, r.stderr)
                self.assertIn(message, r.stderr)
                self.assertFalse((self.work / "data/synthea/out").exists(), "upstream started")
        (good / "s.jar").write_bytes(b"another file")
        r = self.step("synthea", PDR_PLATFORM="aws", PDR_INPUTS=str(good))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("SHA-256 differs", r.stderr)


if __name__ == "__main__":
    unittest.main()


class PlatformFactsTest(unittest.TestCase):
    def test_scale_measurements_pair_with_factors(self):
        import sys
        sys.path.insert(0, str(ROOT / "adapters"))
        from pdr_adapters.step import platform_facts
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "facts.jsonl"
            f.write_text("\n".join(json.dumps({"fact": "lakehouse_object_storage", "lakehouse_parquet_mb": mb})
                                   for mb in (1.5, 15.0)) + "\n")
            out = platform_facts("scale", ["SCALE=1 10"], f)
            self.assertEqual(out["lakehouse_object_storage"]["10x"]["lakehouse_parquet_mb"], 15.0)
            out = platform_facts("scale", [], f)  # default 1 10 30: three expected, two found
            self.assertNotIn("lakehouse_object_storage", out)
            self.assertIn("2 measurement(s)", out["unpaired"])
            self.assertIsNone(platform_facts("scale", [], Path(d) / "missing"))
