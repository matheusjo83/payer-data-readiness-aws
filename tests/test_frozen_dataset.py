"""The frozen Synthea dataset (0.8-112): every planted defect is refused."""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.inputs import frozen_dataset as F


def lines(kind: str, n: int) -> bytes:
    return b"".join(json.dumps({"resourceType": kind, "id": f"{kind}-{i}"}).encode() + b"\n" for i in range(n))


class FrozenDatasetTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "data"
        (self.dir / "fhir").mkdir(parents=True)
        self.data = {"fhir/Patient.ndjson": ("Patient", lines("Patient", 3)), "fhir/Claim.ndjson": ("Claim", lines("Claim", 5))}
        for name, (_, body) in self.data.items():
            (self.dir / name).write_bytes(body)
        self.m = {
            "schema": F.SCHEMA, "mode": F.MODE, "dataset": {"name": "synthetic", "version": "1"}, "generated_at": "2026-12-30T00:00:00Z",
            "generator": {"version": "v4.0.0", "jar_sha256": "a" * 64, "dependencies_sha256": "b" * 64},
            "parameters": {"seed": 1, "clinician_seed": 1, "population": 3, "reference_date": "20260101", "end_date": "20260101", "state": "Texas", "city": "Austin", "timezone": "UTC"},
            "provenance": {"repository": "r", "commit": "c" * 40, "workflow": "w", "run": "1"},
            "files": [{"path": n, "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b), "resource_type": k, "resources": b.count(b"\n")}
                      for n, (k, b) in self.data.items()],
            "totals": {"files": 2, "bytes": sum(len(b) for _, b in self.data.values()), "resources": {"Patient": 3, "Claim": 5}}}

    def check(self, m=None, reviewed=None):
        raw = json.dumps(m or self.m).encode()
        return F.check(self.dir, raw, reviewed or hashlib.sha256(raw).hexdigest())

    def test_the_dataset_as_described(self):
        out = self.check()
        self.assertTrue(out["ok"], out)
        self.assertEqual((out["provenance"], out["mode"]), ("declared", "frozen-dataset"))  # never "verified" here

    def test_another_manifest_than_the_reviewed_one(self):
        self.assertFalse(self.check(reviewed="0" * 64)["ok"])

    def test_what_the_manifest_must_say(self):
        for path in ("schema", "mode", "dataset.version", "generated_at", "generator.version", "generator.jar_sha256", "generator.dependencies_sha256",
                     "parameters.seed", "parameters.clinician_seed", "parameters.population", "parameters.reference_date", "parameters.end_date", "parameters.state", "parameters.city", "parameters.timezone",
                     "provenance.repository", "provenance.commit", "provenance.workflow", "provenance.run", "totals", "files"):
            with self.subTest(path):
                m = copy.deepcopy(self.m)
                *parents, last = path.split(".")
                d = m
                for p in parents:
                    d = d[p]
                del d[last]
                self.assertFalse(self.check(m)["ok"])
        for change in ({"generated_at": "2026-12-30T00:00:00-03:00"}, {"mode": "end-to-end"}, {"parameters": self.m["parameters"] | {"timezone": "America/New_York"}}):
            self.assertFalse(self.check(self.m | change)["ok"], change)

    def test_files_that_are_not_those_of_the_manifest(self):
        patient = self.dir / "fhir/Patient.ndjson"
        body = patient.read_bytes()
        patient.write_bytes(body.replace(b"Patient-0", b"Patient-9"))
        self.assertIn("not the bytes", self.check()["problems"][0])
        patient.unlink()
        self.assertFalse(self.check()["ok"])
        patient.symlink_to(self.dir / "fhir/Claim.ndjson")
        self.assertFalse(self.check()["ok"])
        patient.unlink()
        patient.write_bytes(body)
        (self.dir / "extra").write_text("x")
        self.assertIn("extra: not in the manifest", self.check()["problems"])

    def test_content_that_the_hashes_would_accept(self):
        """The manifest agrees with the bytes: only reading them shows the defect."""
        for name, body in {"another type": lines("Claim", 3), "a repeated id": lines("Patient", 2) + lines("Patient", 1),
                           "not a resource": lines("Patient", 2) + b"{}\n", "fewer": lines("Patient", 2)}.items():
            with self.subTest(name):
                (self.dir / "fhir/Patient.ndjson").write_bytes(body)
                m = copy.deepcopy(self.m)
                m["files"][0].update(sha256=hashlib.sha256(body).hexdigest(), bytes=len(body))
                self.assertFalse(self.check(m)["ok"])

    def test_paths_outside_the_folder_and_wrong_totals(self):
        m = copy.deepcopy(self.m)
        m["files"][0]["path"] = "../Patient.ndjson"
        self.assertFalse(self.check(m)["ok"])
        self.assertFalse(self.check(self.m | {"totals": self.m["totals"] | {"files": 3}})["ok"])


if __name__ == "__main__":
    unittest.main()
