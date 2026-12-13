"""EEF on AWS (ADR 0012): the vendored kit is unchanged, the AWS adapter produces conformant
pdr.cec/1.0 documents, missing required evidence cannot be masked, and the AWS sanitizer pack
is the repository's single pattern table. Offline only; nothing here is evidence of a cloud run."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eef.core import contract
from eef.core.checkpoints import CHECKPOINTS
from eef.core.sanitize import Sanitizer
from eef.providers.aws import catalog, collectors
from eef.providers.aws.patterns import PACK
from tools.evidence import collector as EC
from tools.security.patterns import REPLACE

FIXTURE = ROOT / "docs/evidence/v0.8.0/evidence-collector/fixture-aws/v0.8.0-rc.1/C1-smoke/smoke-01011000-fixture"
ACCOUNT = "4" * 4 + "5" * 4 + "6" * 4  # built so this file holds no literal account ID


def rec(name, value, classification="measured", limitations=None):
    return EC.record(name, value, classification, limitations=limitations)


def build(d: Path, fixture=True, phase="final"):
    EC.fixture_records(d)
    with tempfile.TemporaryDirectory() as out:
        pkg, comp, problems = EC.build(d, Path(out), phase, repo={}, digests=EC.FIXTURE_DIGESTS, fixture=fixture)
        return json.loads((pkg / "results/eef/cec.json").read_text()), comp, problems


TAR_SHA256 = "70718580dc69b2d28c3659f6094426a7eb27850d141d4e6fcf8534206805e7ad"  # published with eef-kit-v1.0.0
KIT_SYNTHETIC = ROOT / "eef/fixtures/synthetic/valid"


def conformance(*dirs: Path) -> tuple[subprocess.CompletedProcess, dict]:
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "conformance.json"
        r = subprocess.run([sys.executable, "-I", "eef/conformance/run.py", *map(str, dirs), "--json", str(out)],
                           cwd=ROOT, capture_output=True, text=True)
        return r, (json.loads(out.read_text()) if out.exists() else {})


class KitTest(unittest.TestCase):
    def test_the_vendored_kit_is_byte_for_byte_the_locked_version(self):
        lock = json.loads((ROOT / "eef.lock").read_text())
        manifest = ROOT / "KIT-MANIFEST.json"
        self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(), lock["kit_manifest_sha256"])
        man = json.loads(manifest.read_text())
        for f in man["files"]:
            with self.subTest(f["path"]):
                self.assertEqual(hashlib.sha256((ROOT / f["path"]).read_bytes()).hexdigest(), f["sha256"])
        self.assertEqual((ROOT / "eef/VERSION").read_text().strip(), lock["version"])
        self.assertEqual((man["kit"], man["version"], man["contract"]), (lock["kit"], lock["version"], lock["contract"]))
        self.assertRegex(lock["source"]["commit"], r"^[0-9a-f]{40}$")

    def test_the_lock_names_the_published_kit_release_and_this_adapter(self):
        from eef.providers import aws
        lock = json.loads((ROOT / "eef.lock").read_text())
        self.assertEqual(lock["tar_sha256"], TAR_SHA256)
        self.assertEqual(lock["source"]["tag"], f"eef-kit-v{lock['version']}")
        self.assertEqual(lock["source"]["repository"], "matheusjo83/payer-data-readiness-gcp")
        self.assertEqual(lock["adapter"], {"name": "eef.providers.aws", "version": aws.ADAPTER_VERSION})
        self.assertTrue(lock["version"].startswith(aws.REQUIRES_KIT + "."))
        self.assertFalse((ROOT / "eef.lock.json").exists())  # one lock only
        self.assertFalse((ROOT / "eef/KIT-MANIFEST.json").exists())  # one manifest only

    def test_provider_files_stay_outside_the_kit(self):
        kit = {f["path"] for f in json.loads((ROOT / "KIT-MANIFEST.json").read_text())["files"]}
        self.assertFalse(any(p.startswith("eef/providers/aws/") for p in kit))
        self.assertFalse((ROOT / "eef/contracts/platform/aws-v1.schema.json").exists())
        self.assertTrue((ROOT / "eef/providers/aws/contracts/platform/aws-v1.schema.json").is_file())
        # the kit's placeholder stays the platform.aws schema the kit itself applies
        self.assertEqual(contract.platform_schemas()["aws"].root["$id"], "pdr.cec.platform.aws/0.1")

    def test_the_conformance_suite_passes_on_the_committed_fixture(self):
        r, res = conformance(KIT_SYNTHETIC, FIXTURE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(res["results"], key=lambda k: int(k[1:])), [f"K{i}" for i in range(1, 10)])
        self.assertTrue(all(v["pass"] for v in res["results"].values()), res["results"])
        self.assertGreaterEqual(res["documents"], 1)

    def test_k9_detects_a_modified_shared_file_or_a_stale_lock(self):
        import shutil
        for case in ("modified", "added", "lock"):
            with self.subTest(case), tempfile.TemporaryDirectory() as t:
                base = Path(t)
                shutil.copytree(ROOT / "eef", base / "eef", ignore=shutil.ignore_patterns("__pycache__"))
                for f in ("KIT-MANIFEST.json", "eef.lock"):
                    shutil.copy(ROOT / f, base / f)
                if case == "modified":
                    with (base / "eef/core/status.py").open("a") as fh:
                        fh.write("\n# local edit\n")
                elif case == "added":
                    shutil.copy(base / "eef/providers/aws/contracts/platform/aws-v1.schema.json",
                                base / "eef/contracts/platform/aws-v1.schema.json")
                else:
                    lock = json.loads((base / "eef.lock").read_text())
                    lock["kit_manifest_sha256"] = "0" * 64
                    (base / "eef.lock").write_text(json.dumps(lock))
                out = base / "conformance.json"
                r = subprocess.run([sys.executable, "-I", "eef/conformance/run.py", "--json", str(out)],
                                   cwd=base, capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertFalse(json.loads(out.read_text())["results"]["K9"]["pass"])


class PlatformSchemaTest(unittest.TestCase):
    def test_the_fixture_document_passes_kit_and_aws_validation(self):
        from eef.providers.aws import platform
        doc = json.loads((FIXTURE / "results/eef/cec.json").read_text())
        self.assertEqual(contract.validate(doc), [])
        self.assertEqual(platform.validate(doc), [])

    def test_the_aws_schema_still_rejects_a_malformed_extension(self):
        from eef.providers.aws import platform
        doc = json.loads((FIXTURE / "results/eef/cec.json").read_text())
        del doc["platform"]["aws"]["required_complete"]
        doc["platform"]["aws"]["account_ref"] = "x"
        self.assertEqual(contract.validate(doc), [])  # the kit placeholder accepts any object
        errs = platform.validate(doc)
        self.assertTrue(any("required_complete" in e for e in errs), errs)
        self.assertTrue(any("account_ref" in e for e in errs), errs)

    def test_the_kit_aws_example_differs_from_the_aws_schema_as_reported(self):
        """Recorded divergence (0.8-41): the kit's synthetic aws-minimal.json does not follow
        platform.aws v1. When a kit release aligns them, this test fails and is updated."""
        from eef.providers.aws import platform
        doc = json.loads((KIT_SYNTHETIC / "aws-minimal.json").read_text())
        self.assertEqual(contract.validate(doc), [])
        self.assertTrue(platform.platform_errors(doc))


class AdapterTest(unittest.TestCase):
    def test_the_fixture_document_is_valid_simulated_and_never_observed(self):
        with tempfile.TemporaryDirectory() as t:
            doc, _, problems = build(Path(t))
        self.assertEqual(problems, [])
        self.assertEqual(contract.validate(doc), [])
        self.assertEqual(doc["experiment"]["collection_mode"], "simulated")
        self.assertEqual(doc["experiment"]["classification"]["status"], "simulated")
        self.assertIn("FIXTURE", doc["limitations"][0])
        self.assertFalse(doc["platform"]["aws"]["required_complete"])
        statuses = {m["status"] for m in doc["metrics"]} | {c["status"] for c in doc["lifecycle"]["checkpoints"]}
        self.assertNotIn("observed", statuses)
        self.assertEqual([c["name"] for c in doc["lifecycle"]["checkpoints"]], list(CHECKPOINTS))

    def test_every_indicator_is_kept_and_classifications_map_one_to_one(self):
        with tempfile.TemporaryDirectory() as t:
            doc, _, _ = build(Path(t))
        names = {i["name"] for i in EC.CONTRACT["indicators"]}
        self.assertEqual({r["name"] for r in doc["platform"]["aws"]["indicators"]}, names)
        self.assertEqual(EC.CONTRACT["eef"]["classification_to_status"], collectors.STATUS)
        self.assertEqual(set(collectors.STATUS), set(EC.CLASSES))

    def test_a_real_run_with_gaps_is_partial_not_observed(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            EC.fixture_records(d)
            (d / "audit/audit.json").unlink()
            with tempfile.TemporaryDirectory() as out:
                pkg, comp, problems = EC.build(d, Path(out), "final", repo={}, digests=EC.FIXTURE_DIGESTS)
                doc = json.loads((pkg / "results/eef/cec.json").read_text())
        self.assertFalse(comp["complete"])
        self.assertEqual(problems, [])
        self.assertEqual(doc["experiment"]["classification"]["status"], "partial")
        self.assertEqual(doc["experiment"]["collection_mode"], "live")
        audit = next(c for c in doc["lifecycle"]["checkpoints"] if c["name"] == "post_cleanup_audit")
        self.assertEqual(audit["status"], "not_collected")
        self.assertTrue(audit["limitations"])
        self.assertTrue(any("not a full experimental success" in x for x in doc["limitations"]))

    def test_pre_cleanup_leaves_cleanup_and_audit_pending(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            EC.fixture_records(d)
            for s in ("destroy", "audit", "report"):
                for f in (d / s).glob("*.json"):
                    f.unlink()
            with tempfile.TemporaryDirectory() as out:
                pkg, _, problems = EC.build(d, Path(out), "pre-cleanup", repo={}, digests=EC.FIXTURE_DIGESTS)
                doc = json.loads((pkg / "results/eef/cec.json").read_text())
        self.assertEqual(problems, [])
        cps = {c["name"]: c["status"] for c in doc["lifecycle"]["checkpoints"]}
        self.assertEqual(cps["cleanup"], "pending")
        self.assertEqual(cps["post_cleanup_audit"], "pending")
        self.assertEqual(doc["cleanup"]["status"], "pending")

    def test_a_failed_stage_stays_failed_with_its_error(self):
        stages = {"destroy": {"outcome": "failure", "reason": "residual resources", "started_at": "2026-01-01T10:40:00Z",
                              "finished_at": "2026-01-01T10:50:00Z"}}
        c = collectors._checkpoint("cleanup", {}, stages, "final", fixture=False)
        self.assertEqual(c["status"], "failed")
        self.assertEqual(c["errors"], ["residual resources"])

    def test_costs_keep_their_kinds_and_billing_stays_pending(self):
        with tempfile.TemporaryDirectory() as t:
            doc, _, _ = build(Path(t), fixture=False)
        kinds = {c["kind"]: c["value"]["status"] for c in doc["costs"]["entries"]}
        self.assertEqual(kinds["billed_gross"], "pending")
        self.assertEqual(kinds["estimate"], "estimated")
        self.assertEqual(doc["costs"]["reconciliation"]["status"], "pending")


class MaskingTest(unittest.TestCase):
    def test_a_required_indicator_cannot_be_not_applicable(self):
        with self.assertRaises(ValueError):
            rec("cleanup.outcome", None, "not_applicable", limitations=["no reason is enough"])
        self.assertFalse([i for i in EC.CONTRACT["indicators"] if i["tier"] == EC.REQUIRED and i.get("not_applicable_when")])

    def test_a_missing_value_must_state_its_reason(self):
        for cls in ("not_available", "not_applicable", "inconclusive"):
            with self.subTest(cls), self.assertRaises(ValueError):
                rec("fhir.validation", None, cls)

    def test_a_measurement_without_a_value_becomes_a_reasoned_gap(self):
        r = rec("audit.result", None, "measured")
        self.assertEqual(r["classification"], "not_available")
        self.assertTrue(r["limitations"])

    def test_not_available_required_evidence_is_a_gap(self):
        recs = [rec(i["name"], 1, "measured") if i["name"] != "audit.result" else EC.missing("audit.result", "no audit record")
                for i in EC.CONTRACT["indicators"] if i["tier"] == EC.REQUIRED]
        comp = EC.completeness(recs, "final")
        self.assertEqual(comp["gaps"], ["audit.result"])
        self.assertFalse(comp["complete"])


class SanitizerPackTest(unittest.TestCase):
    def test_the_pack_is_the_repository_pattern_table(self):
        self.assertEqual(set(PACK), set(REPLACE))
        self.assertTrue(all(PACK[k] is REPLACE[k][0] for k in PACK))

    def test_aws_identifiers_are_replaced(self):
        s = Sanitizer([PACK])
        text = (f"account {ACCOUNT} role " + "arn:aws:iam::" + ACCOUNT + ":role/pdr-x key " + "AKIA" + "ABCDEFGHIJKLMNOP"
                + " db pdr-x.abcdefghijkl.us-east-1." + "rds." + "amazonaws.com")
        out = s.text(text)
        self.assertNotIn(ACCOUNT, out)
        self.assertNotIn("AKIA", out)
        self.assertNotIn("rds." + "amazonaws.com", out)
        self.assertEqual(s.findings(out), [])


class CatalogTest(unittest.TestCase):
    def test_every_collector_is_described_and_needs_no_new_permission(self):
        for c in catalog.COLLECTORS:
            with self.subTest(c["id"]):
                self.assertEqual(set(catalog.FIELDS) - set(c), set())
                self.assertTrue(set(c["checkpoints"]) <= set(CHECKPOINTS))
                self.assertTrue(all("already granted" in p or p.startswith("deploy role") for p in c["permissions"]))

    def test_the_provider_package_calls_no_cloud_api(self):
        for f in (ROOT / "eef/providers/aws").glob("*.py"):
            for node in ast.walk(ast.parse(f.read_text())):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                    self.assertFalse(any(n.split(".")[0] in ("boto3", "botocore") for n in names), f.name)


if __name__ == "__main__":
    unittest.main()
