"""Input staging (tools/inputs/stage.py) and placement (adapters/pdr_adapters/inputs.py), offline."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))
sys.path.insert(0, str(ROOT / "tools" / "inputs"))

import stage
from pdr_adapters import inputs
from pdr_adapters.common import ConfigError


def tgz(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class StagedSource:
    def __init__(self, entries: dict[str, tuple[dict, bytes]]):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        files = {}
        for key, (entry, data) in entries.items():
            (self.dir / key).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / key).write_bytes(data)
            files[key] = {**entry, "sha256": hashlib.sha256(data).hexdigest()}
        (self.dir / "manifest.json").write_text(json.dumps({"files": files}))


class PlacementTest(unittest.TestCase):
    def setUp(self):
        self.src = StagedSource({
            "validator/v.jar": ({"kind": "validator", "target": "tools/v.jar"}, b"jar"),
            "fhir-packages/p#1.0.0.tgz": ({"kind": "fhir-packages", "target": "~/.fhir/packages/p#1.0.0/",
                                           "extract": "fhir-package"},
                                          tgz({"package/package.json": b'{"name":"p"}', "package/.index.json": b'{"files": []}',
                                               "package/StructureDefinition-x.json": b"{}", "../evil": b"x"})),
            "terminology/ndctext.zip": ({"kind": "ndc", "target": "data/terminology/ndctext.zip",
                                         "last_modified": "Mon, 07 Dec 2026 09:15:36 GMT"}, b"zip"),
            "terminology/icd10cm_fy2026.zip": ({"kind": "icd10cm", "target": "data/terminology/icd10cm_fy2026.zip"},
                                               b"icd"),
            "sof-tests/c.tar.gz": ({"kind": "sof-tests", "target": "data/sof_tests/", "extract": "sof-tests"},
                                   tgz({"repo-c/tests/a.json": b"{}", "repo-c/README.md": b"r"})),
        })
        self.up = Path(tempfile.mkdtemp())
        self.home = Path(tempfile.mkdtemp())

    def place(self, step):
        return inputs.materialize(step, self.up, str(self.src.dir), self.home)

    def test_validator_and_packages_placed_safely(self):
        placed = self.place("fhir-validate-all")
        self.assertEqual(len(placed), 2)
        self.assertEqual((self.up / "tools/v.jar").read_bytes(), b"jar")
        self.assertTrue((self.home / ".fhir/packages/p#1.0.0/package/package.json").is_file())
        self.assertFalse((self.home / ".fhir/packages/evil").exists())
        pkg = self.home / ".fhir/packages/p#1.0.0/package"
        self.assertFalse((pkg / ".index.json").exists(), "shipped index dropped, the validator rebuilds it (A-46)")
        self.assertTrue((pkg / "StructureDefinition-x.json").is_file())
        self.assertEqual(self.place("fhir-validate-all"), [], "already in place")

    def test_terminology_with_release_date(self):
        self.place("ingest")
        self.assertEqual((self.up / "data/terminology/ndctext.modified").read_text(),
                         "Mon, 07 Dec 2026 09:15:36 GMT")

    def test_sof_tests_extracted_as_upstream_does(self):
        self.place("conformance")
        self.assertEqual(sorted(p.name for p in (self.up / "data/sof_tests").iterdir()), ["a.json"])

    def test_steps_without_inputs(self):
        self.assertEqual(self.place("dbt"), [])
        self.assertEqual(inputs.materialize("ingest", self.up, None, self.home), [])

    def test_tampered_file_refused(self):
        (self.src.dir / "validator/v.jar").write_bytes(b"other")
        with self.assertRaises(ConfigError):
            self.place("fhir-validate")

    def test_c24_an_unreadable_object_is_a_missing_input(self):
        try:
            import boto3
            from moto import mock_aws
        except ImportError:
            self.skipTest("moto not installed (adapters job)")
        with mock_aws(), unittest.mock.patch.dict("os.environ", {
                "AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing", "AWS_DEFAULT_REGION": "us-east-1"}):
            boto3.client("s3").create_bucket(Bucket="staged")
            with self.assertRaises(inputs.MissingInput):
                inputs.materialize("synthea", self.up, "s3://staged/d/", self.home)

    def test_missing_kind_is_a_precondition(self):
        with self.assertRaises(inputs.MissingInput):
            self.place("synthea")


class CampaignLockTest(unittest.TestCase):
    """0.8-24: tools/inputs/campaign-inputs.lock.json against the C1 workload, upstream and Terraform."""
    files = json.loads((ROOT / "tools/inputs/campaign-inputs.lock.json").read_text())["files"]

    def test_c24_every_input_of_the_c1_workload_is_locked(self):
        steps = set()
        for machine in ("prepare", "lakehouse-full-refresh", "smart-key-writer"):
            doc = json.loads((ROOT / f"infra/state-machines/{machine}.asl.json").read_text())
            steps |= {s["Parameters"]["Overrides"]["ContainerOverrides"][0]["Command"][0]
                      for s in doc["States"].values() if "Overrides" in s.get("Parameters", {})}
        self.assertIn("synthea", steps)
        needed = set().union(*(inputs.STEP_INPUTS.get(s, set()) for s in steps))
        self.assertEqual({e["kind"] for e in self.files.values()}, needed)

    def test_c24_every_entry_is_fixed_and_has_its_provenance(self):
        for key, e in self.files.items():
            with self.subTest(key):
                self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(e["url"].startswith("https://") and e["bytes"] > 0)
                self.assertTrue(all(e.get(k) for k in ("version", "publisher", "license", "pinned_by", "target")))
        ndc = next(e for e in self.files.values() if e["kind"] == "ndc")
        self.assertRegex(ndc["url"], r"/web/\d{14}id_/", "the FDA replaces its own file every week")
        self.assertIn("last_modified", ndc)  # upstream reads the release date from it

    def test_c24_the_task_definition_names_the_uploaded_prefix(self):
        tf = (ROOT / "infra/terraform/roots/campaign/main.tf").read_text()
        self.assertIn('PDR_INPUTS                = "s3://${module.s3.bucket_names["input"]}/staged/${var.deployment_id}/"', tf)
        import campaign
        self.assertEqual(campaign.prefix("DEP"), "staged/DEP/")

    @unittest.skipUnless((ROOT / ".upstream" / "Makefile").is_file(), "run tools/upstream/fetch.sh")
    def test_c24_the_lock_repeats_upstreams_pins(self):
        for item in stage.upstream_inputs(ROOT / ".upstream"):
            if item["kind"] in ("synthea", "icd10cm"):
                e = self.files[item["key"]]
                self.assertEqual((e["sha256"], e["url"], e["target"]), (item["upstream_sha256"], item["url"], item["target"]))


class UpstreamPinsTest(unittest.TestCase):
    @unittest.skipUnless((ROOT / ".upstream" / "Makefile").is_file(), "run tools/upstream/fetch.sh")
    def test_inputs_read_from_upstream(self):
        items = {i["kind"]: i for i in stage.upstream_inputs(ROOT / ".upstream")}
        self.assertEqual(set(items), {"synthea", "validator", "icd10cm", "ndc", "sof-tests"})
        self.assertRegex(items["synthea"]["upstream_sha256"], r"^[0-9a-f]{64}$")
        self.assertIn("hl7.fhir.us.carin-bb#2.1.0", stage.validator_packages(ROOT / ".upstream"))

    def test_lock_covers_every_unpinned_input(self):
        lock = json.loads((ROOT / "tools/inputs/inputs.lock.json").read_text())
        self.assertTrue(any(k.startswith("validator/") for k in lock))
        self.assertTrue(any(k.startswith("fhir-packages/") for k in lock))
        self.assertFalse(any("ndctext" in k for k in lock), "the weekly NDC file is never locked")
        for digest in lock.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_constants_are_read_without_running_code(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.py"
            p.write_text("import os\nA = 'x'\nB = A + 'y'\nC = os.system('false')\nD = {1: (A, 'z')}\n")
            self.assertEqual(stage.module_constants(p, {"A", "B", "C", "D"}), {"A": "x", "B": "xy", "D": {1: ("x", "z")}})


if __name__ == "__main__":
    unittest.main()


class FetchRetryTest(unittest.TestCase):
    """stage.fetch retries rate limits and gateway errors a bounded number of times (loopback)."""

    def serve(self, statuses: list[int], retry_after: str | None = None):
        import http.server
        import threading
        served = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                code = statuses[len(served)] if len(served) < len(statuses) else 200
                served.append(code)
                self.send_response(code)
                if code != 200 and retry_after is not None:
                    self.send_header("Retry-After", retry_after)
                self.end_headers()
                self.wfile.write(b"payload" if code == 200 else b"")

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}/x", served

    def test_retries_429_then_succeeds_honouring_retry_after(self):
        url, served = self.serve([429, 503], retry_after="3")
        waits = []
        self.assertEqual(stage.fetch(url, sleep=waits.append)[0], b"payload")
        self.assertEqual((served, waits), ([429, 503, 200], [3.0, 3.0]))

    def test_gives_up_after_the_bound_and_never_retries_404(self):
        import urllib.error
        url, served = self.serve([429] * 10)
        waits = []
        with self.assertRaises(urllib.error.HTTPError):
            stage.fetch(url, sleep=waits.append)
        self.assertEqual(len(served), stage.RETRIES + 1)
        self.assertTrue(all(w <= stage.MAX_WAIT for w in waits))
        url, served = self.serve([404])
        with self.assertRaises(urllib.error.HTTPError):
            stage.fetch(url, sleep=waits.append)
        self.assertEqual(served, [404])
