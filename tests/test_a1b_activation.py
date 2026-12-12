"""The A1b activation exception in tools/checks/check_repo.py (D-86): only
.github/workflows/campaign.yml, only holding the reviewed bytes (SHA-256 in approved.json, a
byte-for-byte copy of infra/github/validation/campaign.yml), only when a1b_workflow.py accepts it,
and only for the two OIDC rules. Mutations show each condition refusing; two tests record what
the automated checks cannot catch, which the owner's review of the pull request covers.
Structural cases need PyYAML (the `adapters` CI job); the rest is standard library."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "checks"))
sys.path.insert(0, str(ROOT / "tests"))
import check_repo as CR

try:
    import a1b_workflow as W
    from test_a1b_workflow import MUTATIONS, mutate
except ImportError:  # pragma: no cover - no PyYAML
    W = None

ACTIVE = ".github/workflows/campaign.yml"
SOURCE = ROOT / "infra/github/validation/campaign.yml"
MANIFEST = json.loads((ROOT / "infra/github/validation/approved.json").read_text())


def coherent(data: bytes) -> tuple[dict, bytes]:
    """A change made to the workflow, its source and the manifest together, in one pull request."""
    return {**MANIFEST, "sha256": hashlib.sha256(data).hexdigest()}, data


class ActivationExceptionTest(unittest.TestCase):
    def setUp(self):
        self.data = SOURCE.read_bytes()

    def refusal(self, path=ACTIVE, data=None, manifest=None, source=None, structural=None):
        data = self.data if data is None else data
        return CR.a1b_activation_refusal(path, data, MANIFEST if manifest is None else manifest,
                                         self.data if source is None else source, structural)

    def test_the_reviewed_copy_is_accepted_and_the_repository_is_clean(self):
        # The A1b copy is still what the A1b check accepts; at O-3 the operational workflow took
        # the path (B4 table, checked first), so the A1b exception is retired there.
        self.assertEqual(self.refusal(), "")
        self.assertEqual((ROOT / ACTIVE).read_bytes(), (ROOT / "infra/github/templates/campaign.yml").read_bytes())
        self.assertNotEqual(CR.a1b_exception(ACTIVE), "")
        self.assertIn(ACTIVE, CR.ACTIVATIONS)
        self.assertEqual(CR.check_guards([ACTIVE]), [])

    def test_hash_divergent(self):
        self.assertIn("SHA-256", self.refusal(manifest={**MANIFEST, "sha256": "0" * 64}))
        self.assertIn("SHA-256", self.refusal(manifest={**MANIFEST, "sha256": ""}))

    def test_workflow_modified(self):
        for data in (self.data + b"\n", self.data.replace(b"timeout-minutes: 10", b"timeout-minutes: 11", 1),
                     self.data.replace(b"\n", b"\r\n")):
            self.assertIn("SHA-256", self.refusal(data=data))

    def test_copy_differs_from_the_reviewed_source(self):
        manifest, data = coherent(self.data + b"# edited only in place\n")
        self.assertIn("byte-for-byte", self.refusal(data=data, manifest=manifest))
        self.assertIn("byte-for-byte", self.refusal(source=b"", data=self.data))

    def test_additional_workflow_and_unauthorized_paths(self):
        for path in (".github/workflows/a1b.yml", ".github/workflows/campaign.yaml", ".github/workflows/x/campaign.yml",
                     ".github/workflows/cleanup.yml", ".github/workflows/publish.yml", "campaign.yml"):
            self.assertEqual(self.refusal(path=path), "not the A1b activation path")
            found = CR.workflow_findings(path, self.data.decode())
            self.assertTrue(any("OIDC token permission" in f for f in found), path)

    def test_the_manifest_cannot_move_the_exception(self):
        for key, value in (("activate_as", ".github/workflows/other.yml"), ("file", "infra/github/templates/campaign.yml")):
            self.assertIn("approved.json", self.refusal(manifest={**MANIFEST, key: value}))

    def test_only_the_two_oidc_rules_are_lifted(self):
        text = self.data.decode() + "      - run: terraform apply -auto-approve\n"
        found = CR.workflow_findings(ACTIVE, text, exempt=CR.OIDC_LABELS)
        self.assertEqual([f.rsplit(": ", 1)[1] for f in found], ["terraform plan or apply"])
        self.assertEqual(CR.OIDC_LABELS, ("OIDC token permission", "AWS credentials action"))
        envs = CR.environment_findings(".github/workflows/campaign.yml", self.data.decode().replace(
            "environment: aws-audit", "environment: aws-publish"))
        self.assertTrue(envs, "the environment rule still applies to the active file")

    def test_every_other_workflow_keeps_every_rule(self):
        for p in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
            rel = p.relative_to(ROOT).as_posix()
            if rel == ACTIVE:
                continue
            self.assertEqual(CR.a1b_exception(rel), "not the A1b activation path", rel)
            if rel in CR.ACTIVATIONS:  # B4 (D-89): its own exception, which must hold, never the A1b one
                self.assertEqual(CR.activation_exception(rel), "", rel)
                continue
            self.assertNotIn("id-token: write", p.read_text(), rel)

    def test_end_to_end_a_modified_active_file_fails_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in (ACTIVE, "infra/github/validation/campaign.yml", "infra/github/validation/approved.json",
                        "infra/github/templates/campaign.yml", "infra/github/templates/approved-campaign.json",
                        "tools/checks/a1b_workflow.py", "infra/terraform/modules/iam-guardrails/variables.tf"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / rel, root / rel)
            old = CR.ROOT
            CR.ROOT = root
            try:
                (root / ACTIVE).write_bytes((ROOT / ACTIVE).read_bytes() + b"# changed\n")
                errors = CR.check_guards([ACTIVE])
                (root / ACTIVE).write_bytes(self.data)  # the A1b copy: retired at O-3, refused now
                retired = CR.check_guards([ACTIVE])
            finally:
                CR.ROOT = old
            self.assertTrue(errors)
            self.assertTrue(all("activation exception refused: SHA-256 differs" in e for e in errors), errors)
            self.assertTrue(retired)
            self.assertTrue(all("activation exception refused" in e for e in retired), retired)

    @unittest.skipIf(W is None, "PyYAML not installed")
    def test_coherent_operational_changes_are_refused_by_the_structure(self):
        """Workflow, source and manifest changed together (the hash then matches): the structural
        check still refuses a changed trigger or environment, an operational job, provisioning
        commands, a mode input, and every other mutation of tests/test_a1b_workflow.py."""
        text = self.data.decode()
        for name, (old, new, *nth) in MUTATIONS.items():
            with self.subTest(name):
                manifest, data = coherent(mutate(text, old, new, nth[0] if nth else None).encode())
                self.assertEqual(self.refusal(data=data, manifest=manifest, source=data), "")  # hash and copy pass
                why = self.refusal(data=data, manifest=manifest, source=data, structural=W.findings)
                self.assertTrue(why.startswith("a1b_workflow.py: "), name)

    @unittest.skipIf(W is None, "PyYAML not installed")
    def test_limits_recorded_what_only_the_review_catches(self):
        """1. A coherent change that stays inside the allow lists (here a job timeout) passes every
        automated check: the owner's review of the pull request is the control, and approved.json
        changes make it visible. 2. Without PyYAML (the `checks` job) the structure is not checked
        by check_repo; the `adapters` job checks it, and both are required."""
        manifest, data = coherent(self.data.replace(b"timeout-minutes: 10", b"timeout-minutes: 9", 1))
        self.assertEqual(self.refusal(data=data, manifest=manifest, source=data, structural=W.findings), "")
        bad, bad_data = coherent(mutate(self.data.decode(), *MUTATIONS["a deploy job"]).encode())
        self.assertEqual(self.refusal(data=bad_data, manifest=bad, source=bad_data, structural=None), "")
        self.assertIn("a1b_workflow.py", self.refusal(data=bad_data, manifest=bad, source=bad_data, structural=W.findings))

    @unittest.skipIf(W is None, "PyYAML not installed")
    def test_the_active_file_passes_the_structural_check(self):
        self.assertEqual(W.findings(SOURCE.read_text()), [])  # the A1b source (the active file is operational since O-3)
        self.assertIsNotNone(CR._a1b_structural())


if __name__ == "__main__":
    unittest.main()
