"""ADR 0014 D1: one version contract for Python, Terraform and the workflows.

The C1 attempt of 2026-12-13 stopped at `terraform plan` because the context module accepted only
vX.Y.Z while every tool before it accepted vX.Y.Z-rc.N. These tests hold every consumer to
tools/release/versions.json and run the same cases through each regex engine in use: Python `re`
(fullmatch), bash ERE (`[[ =~ ]]`, the workflows) and RE2 (Terraform; `terraform test` in
modules/context and roots/campaign, with the literal compared here).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.lifecycle import image_digests, preflight
from tools.release import candidate, gate, versions

CONTRACT = json.loads((ROOT / "tools/release/versions.json").read_text())

STABLE_OK = ["v0.8.0", "v1.0.0", "v10.20.30", "v0.0.0"]
CANDIDATE_OK = ["v0.8.0-rc.1", "v0.8.0-rc.2", "v0.8.0-rc.10", "v12.0.3-rc.99"]
NEITHER = [
    "", "0.8.0", "v0.8", "v0.8.0-rc.0", "v0.8.0-rc.01", "v0.8.0-rc", "v0.8.0-rc.", "v0.8.0-RC.1",
    "v0.8.0-beta.1", "v0.8.0-rc.1-x", "v0.8.0+build", "V0.8.0", " v0.8.0", "v0.8.0 ", "v0.8.0\n",
    "v0.8.0-rc.1\n", "v0.8.0\nv0.8.1", "v0.8.0-rc.1\nx", "v0.8.0rc.1", "v0.8.0-rc.-1", "v０.8.0",
]

# Every bash pattern in a workflow that checks a version, and the contract key it must equal.
WORKFLOW_PATTERNS = [
    ("infra/github/templates/campaign.yml", "RELEASE", "candidate"),
    ("infra/github/templates/publish.yml", "RELEASE", "release_or_candidate"),
    (".github/workflows/release.yml", "VERSION", "candidate"),
]
TERRAFORM = ROOT / "infra/terraform/modules/context/variables.tf"


def bash_patterns(path: Path, var: str) -> list[str]:
    return re.findall(r'\[\[ "\$' + var + r'" =~ (\S+) \]\]', path.read_text())


class Contract(unittest.TestCase):
    def test_keys_and_relation(self):
        self.assertEqual(CONTRACT["schema"], 1)
        self.assertEqual(CONTRACT["release_or_candidate"],
                         CONTRACT["stable"][:-1] + "(-rc\\.[1-9][0-9]*)?$",
                         "release_or_candidate is stable plus the optional candidate suffix")
        self.assertEqual(CONTRACT["candidate"], CONTRACT["stable"][:-1] + "-rc\\.[1-9][0-9]*$")

    def test_python_cases(self):
        for v in STABLE_OK:
            self.assertTrue(versions.is_stable(v) and versions.is_release_or_candidate(v), v)
            self.assertFalse(versions.is_candidate(v), v)
        for v in CANDIDATE_OK:
            self.assertTrue(versions.is_candidate(v) and versions.is_release_or_candidate(v), v)
            self.assertFalse(versions.is_stable(v), v)
        for v in NEITHER:
            self.assertFalse(versions.is_stable(v) or versions.is_candidate(v)
                             or versions.is_release_or_candidate(v), repr(v))
        for v in (None, 1, b"v0.8.0"):
            self.assertFalse(versions.is_release_or_candidate(v))

    def test_python_dollar_trap_is_closed(self):
        # Python's `$` matches before a final newline; the helpers use fullmatch, so it does not leak.
        self.assertIsNotNone(re.match(CONTRACT["stable"], "v0.8.0\n"))
        self.assertFalse(versions.is_stable("v0.8.0\n"))

    def test_consumers_use_the_contract(self):
        self.assertIs(preflight.CANDIDATE, versions.CANDIDATE)
        self.assertIs(gate.FINAL, versions.STABLE)
        self.assertIs(image_digests.TAG, versions.RELEASE_OR_CANDIDATE)
        for v in CANDIDATE_OK + STABLE_OK + NEITHER:
            self.assertEqual(preflight.is_candidate(v), versions.is_candidate(v), repr(v))
            entry, _ = candidate.structure({"candidates": []}, v)
            self.assertIsNone(entry)
        # candidate.structure refuses a non-candidate form before looking at the gates
        for v in NEITHER + STABLE_OK:
            _, problems = candidate.structure({"candidates": []}, v)
            self.assertIn("is not a candidate version", problems[0], repr(v))
        for v in CANDIDATE_OK:
            _, problems = candidate.structure({"candidates": []}, v)
            self.assertIn("defined 0 times", problems[0], v)

    def test_rc_zero_no_longer_a_candidate_in_preflight(self):
        # the former preflight pattern admitted rc.0; candidate.py never did
        self.assertFalse(preflight.is_candidate("v0.8.0-rc.0"))

    def test_terraform_literal_equals_the_contract(self):
        found = re.findall(r'can\(regex\("(.+?)", var\.release\)\)', TERRAFORM.read_text())
        self.assertEqual(len(found), 1)
        hcl = found[0].replace("\\\\", "\\")  # HCL string escapes: \\ is one backslash
        self.assertEqual(hcl, CONTRACT["release_or_candidate"])

    def test_json_schema_patterns_equal_the_contract(self):
        # the cost reconciliation record (D-41) is built for candidates too (C1 runs a candidate)
        doc = json.loads((ROOT / "schemas/reconciliation.schema.json").read_text())
        self.assertEqual(doc["properties"]["release"]["pattern"], CONTRACT["release_or_candidate"])

    def test_workflow_patterns_equal_the_contract(self):
        for rel, var, key in WORKFLOW_PATTERNS:
            pats = bash_patterns(ROOT / rel, var)
            self.assertTrue(pats, f"{rel}: no version check found")
            for p in pats:
                self.assertEqual(p, CONTRACT[key], rel)

    def test_active_copies_follow_their_templates(self):
        for name in ("campaign.yml", "publish.yml"):
            active = ROOT / ".github/workflows" / name
            if active.exists():
                self.assertEqual(bash_patterns(active, "RELEASE"),
                                 bash_patterns(ROOT / "infra/github/templates" / name, "RELEASE"))

    @unittest.skipUnless(shutil.which("bash"), "bash not available")
    def test_bash_engine_agrees_with_python(self):
        script = 'p="$1"; shift; for v in "$@"; do if [[ "$v" =~ $p ]]; then echo 1; else echo 0; fi; done'
        cases = STABLE_OK + CANDIDATE_OK + [v for v in NEITHER if "\x00" not in v]
        for key, fn in (("stable", versions.is_stable), ("candidate", versions.is_candidate),
                        ("release_or_candidate", versions.is_release_or_candidate)):
            out = subprocess.run(["bash", "-c", script, "bash", CONTRACT[key], *cases],
                                 capture_output=True, text=True, check=True).stdout.split()
            self.assertEqual(out, ["1" if fn(v) else "0" for v in cases], key)


if __name__ == "__main__":
    unittest.main()
