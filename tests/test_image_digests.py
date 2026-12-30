"""The image digest record (A-81): validated before any deploy, resolved only with the caller's account.
Standard library only."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tools" / "checks"))
import check_repo
import digest_records

from tools.lifecycle import image_digests as D

ACCOUNT = "1" * 12  # the documented placeholder


def record() -> dict:
    return digest_records.record()


class ValidateTest(unittest.TestCase):
    def test_valid_record(self):
        self.assertEqual(D.validate(record()), [])

    def assertRefused(self, mutate, needed=("pipeline",)):
        doc = copy.deepcopy(record())
        mutate(doc)
        self.assertTrue(D.validate(doc, needed), doc)

    def test_refusals(self):
        img = lambda d: d["images"]["pipeline"]
        cases = {
            "schema": lambda d: d.update(schema="other/1"),
            "tag instead of digest": lambda d: img(d).update(digest="latest"),
            "short digest": lambda d: img(d).update(digest="sha256:abc"),
            "campaign repository": lambda d: img(d).update(repository="pdr-smoke-c1/pipeline"),
            "release latest": lambda d: d.update(release="latest"),
            "tag differs from release": lambda d: img(d).update(tag="v0.7.0"),
            "critical finding": lambda d: img(d)["scan"].update(critical=1),
            "scan incomplete": lambda d: img(d)["scan"].update(status="IN_PROGRESS"),
            "no SBOM": lambda d: img(d).pop("sbom_sha256"),
            "no provenance": lambda d: img(d).update(provenance="none"),
            "a word instead of a provenance": lambda d: img(d).update(provenance="attested"),
            "provenance of another run": lambda d: img(d)["provenance"].update(run="https://github.com/x/y/actions/runs/1"),
            "provenance of another workflow": lambda d: img(d)["provenance"].update(build="x"),
            "provenance of another digest": lambda d: img(d)["provenance"].update(subject_sha256="0" * 64),
            "no executing commit": lambda d: d.pop("executor"),
            "no run": lambda d: d.pop("run_id"),
            "ARM64 (D-125)": lambda d: img(d).update(architecture="arm64"),
            "no architecture": lambda d: img(d).pop("architecture"),
            "another manifest": lambda d: img(d).update(manifest="{}"),
            "no manifest": lambda d: img(d).pop("manifest"),
            "schema 1": lambda d: d.update(schema="pdr-image-digests/1"),
            "short commit": lambda d: d.update(commit="abc"),
            "k6": lambda d: d["images"].update(k6=dict(img(d), repository="pdr-images/k6")),
            "unused image": lambda d: d["images"].update(api=dict(img(d), repository="pdr-images/api")),
            "no images": lambda d: d.update(images={}),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                self.assertRefused(mutate)
        self.assertTrue(D.validate([]))

    def test_the_form_of_the_digest_is_refused_by_its_own_rule(self):
        """The manifest's comparison refuses these too: each of the two rules has to stand alone."""
        for digest in ("latest", "sha256:abc"):
            doc = copy.deepcopy(record())
            doc["images"]["pipeline"]["digest"] = digest
            self.assertIn("image pipeline: not a sha256 digest", D.validate(doc))

    def test_missing_needed_image(self):
        self.assertTrue(D.validate(record(), ("pipeline", "api")))


class HistoryTest(unittest.TestCase):
    def test_the_record_of_rc7_is_kept_and_deploys_nothing(self):
        """Published before the verification existed (0.8-110): evidence of the C1 smoke, not a deployable record."""
        doc = json.loads((ROOT / "images/digests.json").read_text())
        if doc["release"] == "v0.8.0-rc.7":
            self.assertTrue(any("schema" in p for p in D.validate(doc)))


class ResolveTest(unittest.TestCase):
    def test_references_are_digests_of_the_persistent_registry(self):
        images, arns = D.resolve(record(), ACCOUNT)
        self.assertRegex(images["pipeline"], r"^1{12}\.dkr\.ecr\.us-east-1\.amazonaws\.com/pdr-images/pipeline@sha256:[0-9a-f]{64}$")
        self.assertEqual(arns["pipeline"], "arn:aws:ecr:us-east-1:" + ACCOUNT + ":repository/pdr-images/pipeline")

    def test_bad_account_or_region(self):
        for acct, region in (("123", "us-east-1"), (ACCOUNT, "us-west-2")):
            with self.assertRaises(ValueError):
                D.resolve(record(), acct, region)

    def test_record_holds_no_account_or_registry_host(self):
        text = json.dumps(record())
        self.assertNotIn("dkr.ecr", text)
        self.assertEqual(check_repo.sensitive_findings("digests.json", text), [])


if __name__ == "__main__":
    unittest.main()
