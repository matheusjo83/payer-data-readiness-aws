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
sys.path.insert(0, str(ROOT / "tools" / "checks"))
import check_repo

from tools.lifecycle import image_digests as D

ACCOUNT = "1" * 12  # the documented placeholder


def record() -> dict:
    return {"schema": D.SCHEMA, "release": "v0.8.0", "commit": "c" * 40, "images": {"pipeline": {
        "repository": "pdr-images/pipeline", "digest": "sha256:" + "a" * 64, "tag": "v0.8.0",
        "scan": {"status": "COMPLETE", "critical": 0, "high": 3}, "sbom_sha256": "b" * 64, "provenance": "attested"}}}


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
            "short commit": lambda d: d.update(commit="abc"),
            "k6": lambda d: d["images"].update(k6=dict(img(d), repository="pdr-images/k6")),
            "unused image": lambda d: d["images"].update(api=dict(img(d), repository="pdr-images/api")),
            "no images": lambda d: d.update(images={}),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                self.assertRefused(mutate)
        self.assertTrue(D.validate([]))

    def test_missing_needed_image(self):
        self.assertTrue(D.validate(record(), ("pipeline", "api")))


class ResolveTest(unittest.TestCase):
    def test_references_are_digests_of_the_persistent_registry(self):
        images, arns = D.resolve(record(), ACCOUNT)
        self.assertRegex(images["pipeline"], r"^1{12}\.dkr\.ecr\.us-east-1\.amazonaws\.com/pdr-images/pipeline@sha256:a{64}$")
        self.assertEqual(arns["pipeline"], ":".join(["arn:aws:ecr:us-east-1", ACCOUNT, "repository/pdr-images/pipeline"]))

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
