"""Input staging (tools/inputs/stage.py) and placement (adapters/pdr_adapters/inputs.py), offline."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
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

    def test_missing_kind_is_a_precondition(self):
        with self.assertRaises(inputs.MissingInput):
            self.place("synthea")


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
