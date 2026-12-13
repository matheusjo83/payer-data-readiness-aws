"""B4 (D-88): the activation exception for cleanup.yml and publish.yml in tools/checks/check_repo.py.
Same rule as A1b: a path fixed in the code, a manifest with the SHA-256 of the reviewed bytes, a
byte-for-byte copy of the template; a missing manifest refuses. Standard library only."""

from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "checks"))
import check_repo as CR

CASES = {".github/workflows/cleanup.yml": "infra/github/templates/cleanup.yml",
         ".github/workflows/publish.yml": "infra/github/templates/publish.yml",
         ".github/workflows/campaign.yml": "infra/github/templates/campaign.yml"}  # ADR 0011: the O-3 path


def manifest_for(path: str, data: bytes) -> dict:
    return {"file": CASES[path], "activate_as": path, "sha256": hashlib.sha256(data).hexdigest()}


class ActivationB4Test(unittest.TestCase):
    def test_table_is_fixed_and_limited(self):
        self.assertEqual({p: s for p, (s, _m) in CR.ACTIVATIONS.items()}, CASES)
        # ADR 0011: the A1b path is in the table, and its A1b copy keeps its own exception until O-3
        self.assertIn(CR.A1B_ACTIVE, CR.ACTIVATIONS)

    def test_reviewed_copy_accepted_and_each_condition_refuses(self):
        for path, src in CASES.items():
            data = (ROOT / src).read_bytes()
            m = manifest_for(path, data)
            with self.subTest(path):
                self.assertEqual(CR.activation_refusal(path, data, m, data), "")
                self.assertIn("SHA-256 differs", CR.activation_refusal(path, data + b"\n", m, data + b"\n"))
                self.assertIn("no SHA-256", CR.activation_refusal(path, data, {**m, "sha256": ""}, data))
                coherent = data + b"# edited in place only\n"
                self.assertIn("byte-for-byte", CR.activation_refusal(path, coherent, manifest_for(path, coherent), data))
                self.assertIn("byte-for-byte", CR.activation_refusal(path, data, m, None))
                other_src = "infra/github/templates/k6.yml" if src.endswith("campaign.yml") else "infra/github/templates/campaign.yml"
                for key, value in (("activate_as", ".github/workflows/other.yml"), ("file", other_src)):
                    self.assertIn("does not name", CR.activation_refusal(path, data, {**m, key: value}, data))

    def test_other_paths_refused(self):
        data = (ROOT / CASES[".github/workflows/cleanup.yml"]).read_bytes()
        for path in (".github/workflows/reconcile.yml", ".github/workflows/cleanup.yaml", ".github/workflows/x/cleanup.yml"):
            self.assertEqual(CR.activation_refusal(path, data, {}, data), "not an approved activation path")

    def test_end_to_end_missing_or_divergent_manifest_fails_the_check(self):
        for path, src in CASES.items():
            with self.subTest(path), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for rel in (src, "infra/terraform/modules/iam-guardrails/variables.tf"):
                    (root / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(ROOT / rel, root / rel)
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / src, root / path)
                old = CR.ROOT
                CR.ROOT = root
                try:
                    missing = CR.check_guards([path])
                    (root / CR.ACTIVATIONS[path][1]).write_text(
                        __import__("json").dumps(manifest_for(path, (root / src).read_bytes())))
                    accepted = CR.check_guards([path])
                    (root / path).write_bytes((root / src).read_bytes() + b"# changed\n")
                    divergent = CR.check_guards([path])
                finally:
                    CR.ROOT = old
                # the campaign path reports both exceptions (A1b copy, then the operational copy)
                self.assertTrue(missing and all("exception refused" in e and "cannot read" in e for e in missing), missing)
                self.assertFalse([e for e in accepted if "OIDC" in e or "credentials" in e], accepted)
                self.assertTrue(divergent and all("SHA-256 differs" in e for e in divergent), divergent)

    def test_no_manifest_in_the_repository_yet(self):
        """Only activated workflows have a manifest: cleanup.yml since O-1; publish.yml not yet; the
        campaign path holds the A1b copy (its own exception) until the O-3 activation adds the manifest."""
        for path, (_s, man) in CR.ACTIVATIONS.items():
            active = (ROOT / path).exists()
            if path == CR.A1B_ACTIVE and active and CR.a1b_exception(path) == "":
                self.assertFalse((ROOT / man).exists(), f"{man}: added only by the O-3 activation")
                continue
            self.assertEqual((ROOT / man).exists(), active, f"{man}: exists exactly when {path} is active")
            if active:
                self.assertEqual(CR.activation_exception(path), "")


if __name__ == "__main__":
    unittest.main()
