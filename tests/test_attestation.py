"""0.8-110: the provenance is what a verified certificate says, never a word in a record."""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import digest_records

from tools.release import attestation as A

MANIFEST = digest_records.MANIFEST.encode()
DIGEST = hashlib.sha256(MANIFEST).hexdigest()
REVISION, RUN = "e" * 40, "123"


def answer(**change) -> dict:
    cert = {"issuer": A.ISSUER, "sourceRepositoryURI": A.URL, "sourceRepositoryDigest": REVISION, "buildSignerURI": A.BUILD,
            "runInvocationURI": f"{A.URL}/actions/runs/{RUN}/attempts/1", "runnerEnvironment": "github-hosted"}
    digest, predicate = change.pop("digest", DIGEST), change.pop("predicate", A.PREDICATE)
    return {"verificationResult": {"signature": {"certificate": cert | change},
                                   "statement": {"predicateType": predicate, "subject": [{"digest": {"sha256": digest}}]}}}


class VerifyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def tool(self, out: str, code: int = 0) -> str:
        """A verifier that answers `out`, and records what it was asked and about which bytes."""
        (self.dir / "answer").write_text(out)
        p = self.dir / "gh"
        p.write_text(f'#!/bin/sh\necho "$@" > {self.dir}/asked\ncp "$3" {self.dir}/subject\ncat {self.dir}/answer\nexit {code}\n')
        p.chmod(0o755)
        return str(p)

    def verify(self, *answers, code=0):
        return A.verify(MANIFEST, REVISION, RUN, self.tool(json.dumps(list(answers)), code))

    def test_the_expected_publication_is_accepted(self):
        found, problems = self.verify(answer())
        self.assertEqual(problems, [])
        self.assertEqual(found, A.expected(DIGEST, REVISION, RUN))
        self.assertEqual((self.dir / "subject").read_bytes(), MANIFEST)
        asked = (self.dir / "asked").read_text()
        for part in (f"--repo {A.REPOSITORY}", f"--cert-oidc-issuer {A.ISSUER}", "--deny-self-hosted-runners"):
            self.assertIn(part, asked)

    def test_every_field_refuses_on_its_own(self):
        cases = {"issuer": {"issuer": "https://other.invalid"}, "repository": {"sourceRepositoryURI": "https://github.com/x/y"},
                 "commit": {"sourceRepositoryDigest": "d" * 40}, "workflow": {"buildSignerURI": A.BUILD.replace("publish", "images")},
                 "branch": {"buildSignerURI": A.BUILD.replace("main", "other")},
                 "run": {"runInvocationURI": f"{A.URL}/actions/runs/124/attempts/1"},
                 "runner": {"runnerEnvironment": "self-hosted"}, "digest": {"digest": "0" * 64},
                 "another kind of statement": {"predicate": "https://example.invalid/v1"}}
        for name, change in cases.items():
            with self.subTest(name):
                self.assertTrue(self.verify(answer(**change))[1])

    def test_the_right_one_among_several(self):
        self.assertEqual(self.verify(answer(runInvocationURI=f"{A.URL}/actions/runs/9/attempts/1"), answer())[1], [])

    def test_no_answer_is_a_refusal(self):
        self.assertTrue(self.verify(answer(), code=1)[1])  # the signature does not verify
        self.assertTrue(self.verify()[1])  # no attestation
        self.assertTrue(A.verify(MANIFEST, REVISION, RUN, self.tool("not json"))[1])
        self.assertTrue(A.verify(MANIFEST, REVISION, RUN, str(self.dir / "absent"))[1])

    def test_a_forged_record_does_not_pass_the_verifier(self):
        """The record is consistent, and nobody signed it: only the verifier can tell."""
        doc = digest_records.record()
        from tools.lifecycle import image_digests as D
        self.assertEqual(D.validate(doc), [])
        self.assertTrue(A.check_record(doc, self.tool("[]", 1)))
        self.assertEqual(A.check_record(doc, self.tool(json.dumps([answer()]))), [])
        other = copy.deepcopy(doc)
        other["images"]["pipeline"]["manifest"] += " "
        self.assertTrue(D.validate(other))


if __name__ == "__main__":
    unittest.main()
