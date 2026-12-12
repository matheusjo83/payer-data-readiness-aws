"""B2 (D-89): data one task generates for another, published with a SHA-256 manifest and restored
with verification (adapters/pdr_adapters/artifacts.py), on a local directory and on moto's S3."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))

from pdr_adapters import artifacts
from pdr_adapters.common import ConfigError

try:
    import boto3
    from moto import mock_aws
    HAVE_MOTO = True
except ImportError:
    HAVE_MOTO = False

DEP = "c1-smoke-0001"


def producer_tree(base: Path) -> None:
    (base / "data/pbm").mkdir(parents=True)
    (base / "data/pbm/claims.csv").write_text("member,ndc\nm1,0001\n")
    (base / "data/synthea/fhir").mkdir(parents=True)
    (base / "data/synthea/fhir/Patient.ndjson").write_text('{"resourceType":"Patient"}\n')
    (base / "data/synthea/settings.json").write_text('{"population": 10}\n')


class LocationTest(unittest.TestCase):
    def test_unset_does_nothing(self):
        self.assertEqual(artifacts.location({}), "")
        self.assertEqual(artifacts.publish("pbm", Path("/nonexistent"), ""), {})
        self.assertEqual(artifacts.restore("load-pbm", Path("/nonexistent"), ""), {})

    def test_one_deployment_one_prefix(self):
        env = {"PDR_ARTIFACTS": f"s3://bucket/prepared/{DEP}/", "PDR_DEPLOYMENT_ID": DEP}
        self.assertEqual(artifacts.location(env), env["PDR_ARTIFACTS"])
        for bad in ("s3://bucket/prepared/other-dep/", f"s3://bucket/prepared/{DEP}", f"http://host/{DEP}/"):
            with self.assertRaises(ConfigError, msg=bad):
                artifacts.location({"PDR_ARTIFACTS": bad, "PDR_DEPLOYMENT_ID": DEP})

    def test_steps_not_involved_are_untouched(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(artifacts.publish("seed", Path(t), t + "/"), {})
            self.assertEqual(artifacts.restore("dbt-build", Path(t), t + "/"), {})


class LocalRoundTripTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.prod, self.cons, self.loc = base / "producer", base / "consumer", str(base / "store") + "/"
        producer_tree(self.prod)
        self.cons.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_publish_then_restore_identical_files(self):
        self.assertEqual(artifacts.publish("pbm", self.prod, self.loc, "abc")["files"], 1)
        self.assertEqual(artifacts.publish("synthea", self.prod, self.loc, "abc")["files"], 2)
        self.assertEqual(artifacts.restore("load-fhir", self.cons, self.loc), {"synthea": 2})
        self.assertEqual(artifacts.restore("load-pbm", self.cons, self.loc), {"pbm": 1})
        for rel in ("data/pbm/claims.csv", "data/synthea/fhir/Patient.ndjson", "data/synthea/settings.json"):
            self.assertEqual((self.cons / rel).read_bytes(), (self.prod / rel).read_bytes(), rel)

    def test_manifest_holds_digests_and_no_secret(self):
        os.environ["PDR_TEST_SECRET"] = "s3cr3t-value"
        try:
            artifacts.publish("pbm", self.prod, self.loc, "abc")
        finally:
            del os.environ["PDR_TEST_SECRET"]
        manifest = json.loads((Path(self.loc) / "pbm/manifest.json").read_text())
        self.assertEqual(set(manifest), {"schema", "step", "upstream_commit", "files"})
        self.assertEqual(set(manifest["files"]["data/pbm/claims.csv"]), {"sha256", "bytes"})
        self.assertNotIn("s3cr3t", json.dumps(manifest))
        self.assertNotIn("postgres", json.dumps(manifest))

    def test_missing_manifest_is_a_precondition(self):
        with self.assertRaises(artifacts.MissingArtifact):
            artifacts.restore("load-pbm", self.cons, self.loc)

    def test_files_without_a_manifest_are_not_a_complete_set(self):
        artifacts.publish("pbm", self.prod, self.loc)
        (Path(self.loc) / "pbm/manifest.json").unlink()  # the producer died before its last write
        with self.assertRaises(artifacts.MissingArtifact):
            artifacts.restore("load-pbm", self.cons, self.loc)

    def test_a_changed_file_is_refused(self):
        artifacts.publish("pbm", self.prod, self.loc)
        (Path(self.loc) / "pbm/files/data/pbm/claims.csv").write_text("tampered\n")
        with self.assertRaises(ConfigError):
            artifacts.restore("load-pbm", self.cons, self.loc)
        self.assertFalse((self.cons / "data/pbm/claims.csv").exists())

    def test_a_manifest_path_outside_the_step_is_refused(self):
        artifacts.publish("pbm", self.prod, self.loc)
        m = Path(self.loc) / "pbm/manifest.json"
        d = json.loads(m.read_text())
        d["files"]["data/../../etc/x"] = {"sha256": "0" * 64, "bytes": 1}
        m.write_text(json.dumps(d))
        with self.assertRaises(ConfigError):
            artifacts.restore("load-pbm", self.cons, self.loc)

    def test_idempotent_publish_and_restore(self):
        artifacts.publish("pbm", self.prod, self.loc)
        artifacts.publish("pbm", self.prod, self.loc)  # a retried producer
        (self.cons / "data/pbm").mkdir(parents=True)
        (self.cons / "data/pbm/stale.csv").write_text("left over by an earlier attempt\n")
        artifacts.restore("load-pbm", self.cons, self.loc)
        artifacts.restore("load-pbm", self.cons, self.loc)  # a retried consumer
        self.assertEqual(sorted(p.name for p in (self.cons / "data/pbm").iterdir()), ["claims.csv"])

    def test_empty_or_missing_output_is_refused(self):
        (self.prod / "data/pbm/claims.csv").unlink()
        with self.assertRaises(ConfigError):
            artifacts.publish("pbm", self.prod, self.loc)

    def test_a_link_is_never_published(self):
        (self.prod / "data/pbm/link").symlink_to("/etc/hostname")
        with self.assertRaises(ConfigError):
            artifacts.publish("pbm", self.prod, self.loc)


@unittest.skipUnless(HAVE_MOTO, "needs moto (adapters job)")
class S3RoundTripTest(unittest.TestCase):
    def test_round_trip_and_isolation_on_s3(self):
        env = {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing", "AWS_DEFAULT_REGION": "us-east-1"}
        with mock.patch.dict(os.environ, env), mock_aws(), tempfile.TemporaryDirectory() as t:
            os.environ.pop("LAKEHOUSE_S3_ENDPOINT", None)
            boto3.client("s3").create_bucket(Bucket="lakehouse")
            prod, cons = Path(t) / "p", Path(t) / "c"
            producer_tree(prod)
            cons.mkdir()
            loc = f"s3://lakehouse/prepared/{DEP}/"
            artifacts.publish("synthea", prod, loc, "abc")
            keys = sorted(o["Key"] for o in boto3.client("s3").list_objects_v2(Bucket="lakehouse")["Contents"])
            self.assertTrue(all(k.startswith(f"prepared/{DEP}/synthea/") for k in keys), keys)
            self.assertIn(f"prepared/{DEP}/synthea/manifest.json", keys)
            self.assertEqual(artifacts.restore("load-fhir", cons, loc), {"synthea": 2})
            with self.assertRaises(artifacts.MissingArtifact):
                artifacts.restore("load-fhir", cons, "s3://lakehouse/prepared/another-0002/")


if __name__ == "__main__":
    unittest.main()
