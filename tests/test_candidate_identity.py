"""ADR 0011 (option (a)): the candidate's identity. The code is the pinned commit, reached through the
candidate's tag; the authorization is read from the executing commit (HEAD), a descendant whose
changes since the pinned commit are records only, each checked for meaning. The full sequence is
replayed offline in a temporary git repository: pin, authorize and activate publish.yml, tag,
publish (digest record), activate campaign.yml, run, and every refusal on its own."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import digest_records

from tests.test_candidate import APPROVED, GATES, MODEL, REQ, FakeGitHub, committed, verifier
from tools.release import candidate as C
from tools.release import gate

V = "v0.8.0-rc.1"
TEMPLATES = {"infra/github/templates/publish.yml": "name: publish\n# reviewed\n",
             "infra/github/templates/campaign.yml": "name: campaign\n# reviewed\n"}


def proposed() -> dict:
    g = copy.deepcopy(GATES)
    g["candidates"][0].update(status="proposed", commit=None)
    return g


class Sequence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        self.write({"release-gates.json": json.dumps(proposed(), indent=1), "docs/05-approvals.md": "# Approvals\n",
                    "docs/status.md": "status\n", "src/app.py": "print(1)\n", "images/pipeline/Dockerfile": "FROM x\n",
                    "tests/test_app.py": "# gate test\n", "infra/terraform/main.tf": "# tf\n",
                    ".github/workflows/campaign.yml": "name: a1b\n", **TEMPLATES})
        self.pinned = self.commit("code: the candidate's content")
        self.repo = C.Repo(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args) -> str:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, check=True).stdout.strip()

    def write(self, files: dict):
        for rel, text in files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)

    def commit(self, msg: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)
        return self.git("rev-parse", "HEAD")

    def manifest(self, wf: str) -> str:
        tpl = C.ACTIVATED[wf][0]
        return json.dumps({"file": tpl, "activate_as": wf, "sha256": hashlib.sha256(TEMPLATES[tpl].encode()).hexdigest()})

    def authorize(self, **change) -> str:
        """The O-2 pull request: the authorization and the activation of publish.yml, records only."""
        g = proposed()
        g["candidates"][0].update(status="authorized", commit=self.pinned, **change)
        self.write({"release-gates.json": json.dumps(g, indent=1),
                    "docs/05-approvals.md": "# Approvals\n" + APPROVED, "docs/status.md": "status: O-2\n",
                    ".github/workflows/publish.yml": TEMPLATES["infra/github/templates/publish.yml"],
                    "infra/github/templates/approved-publish.json": self.manifest(".github/workflows/publish.yml")})
        head = self.commit("O-2: authorize the candidate, activate publish.yml")
        self.git("tag", V, self.pinned)
        return head

    def check(self, head: str, campaign="C1-smoke", images=None, commit=None):
        with mock.patch.object(gate, "file_at", committed), verifier():
            return C.check(V, commit or self.repo.tag(V) or self.pinned, campaign, FakeGitHub(), None, REQ, None,
                           {"v0.7.0"}, images=images, model=MODEL, head=head, repo=self.repo, verify_images=lambda doc: [])

    def refused(self, head: str, **kw) -> dict:
        out = self.check(head, **kw)
        self.assertFalse(out["ok"])
        return {r["condition"]: r["detail"] for r in out["results"] if not r["ok"]}

    # the sequence ---------------------------------------------------------------------------------

    def test_full_sequence_passes_and_names_five_identities(self):
        head = self.authorize()
        out = self.check(head, campaign=None)  # publish.yml: the publication's view
        self.assertTrue(out["ok"], out)
        ids = out["identities"]
        self.assertEqual((ids["code"]["commit"], ids["code"]["tag_commit"]), (self.pinned, self.pinned))
        self.assertEqual(ids["authorization"]["commit"], head)
        self.assertEqual(ids["authorization"]["approval_row"], "D-99")
        self.assertEqual(set(ids), {"code", "authorization", "workflow", "image", "execution"})
        # the publication's record, then O-3's activation: still records only
        digests = digest_records.record(V, self.pinned, executor=head)
        self.write({"images/digests.json": json.dumps(digests)})
        self.commit("digest record")
        self.write({".github/workflows/campaign.yml": TEMPLATES["infra/github/templates/campaign.yml"],
                    "infra/github/templates/approved-campaign.json": self.manifest(".github/workflows/campaign.yml"),
                    "docs/evidence/v0.8.0/o3-results.md": "# O-3\n"})
        head = self.commit("O-3: activate campaign.yml")
        out = self.check(head, images=digests)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["identities"]["image"]["pipeline"]["digest"], digests["images"]["pipeline"]["digest"])
        # published by a commit that is not between the candidate and this one
        self.assertIn("image digests", self.refused(head, images=digest_records.record(V, self.pinned, executor="f" * 40)))

    def test_without_head_the_old_rule_still_refuses_self_reference(self):
        head = self.authorize()
        with mock.patch.object(gate, "file_at", committed), verifier():
            out = C.check(V, head, "C1-smoke", FakeGitHub(), json.loads((self.root / "release-gates.json").read_text()),
                          REQ, APPROVED, {"v0.7.0"}, model=MODEL, tag_of=lambda t: self.pinned)
        self.assertFalse(out["ok"])  # HEAD is not the pinned commit: no commit can pin itself

    # refusals, each on its own --------------------------------------------------------------------

    def test_the_tag_must_exist_and_point_at_the_pinned_commit(self):
        head = self.authorize()
        self.git("tag", "-d", V)
        self.assertIn("commit pinned", self.refused(head, commit=self.pinned))
        self.git("tag", V, head)  # a tag on the authorization commit, not on the code
        self.assertIn("commit pinned", self.refused(head))

    def test_the_pinned_commit_must_be_an_ancestor(self):
        self.authorize()
        self.git("checkout", "-q", "--orphan", "other")
        self.write({"x": "y"})
        other = self.commit("unrelated history")
        self.assertIn("ancestor of the executing commit", self.refused(other, commit=self.pinned))

    def test_any_change_outside_the_records_refuses(self):
        for rel, text in (("src/app.py", "print(2)\n"), ("images/pipeline/Dockerfile", "FROM y\n"),
                          ("infra/terraform/main.tf", "# changed\n"), ("tests/test_app.py", "# weakened\n"),
                          ("tools/run.sh", "echo\n"), ("requirements.txt", "boto3==9\n"),
                          ("infra/github/templates/publish.yml", "name: publish\n# edited after review\n"),
                          ("docs/evidence/v0.8.0/sub/x.md", "nested\n"), ("docs/evidence/v0.8.0/data.json", "{}\n"),
                          ("docs/06-runbook.md", "not a listed record\n")):
            with self.subTest(rel):
                head = self.authorize()
                self.write({rel: text})
                head = self.commit(f"change {rel}")
                self.assertIn(rel, self.refused(head)["record-only delta"])
                self.git("reset", "-q", "--hard", self.pinned)
                self.git("tag", "-d", V)

    def test_campaign_evidence_is_added_never_changed(self):
        head = self.authorize()
        rel = "docs/evidence/v0.8.0/campaigns/aws/v0.8.0-rc.1/C1-smoke/dep/SHA256SUMS"
        self.write({rel: "a  b\n"})
        head = self.commit("durable copy of C1's evidence")
        self.assertTrue(self.check(head)["ok"])
        self.write({rel: "edited\n"})
        self.assertIn("never changed", self.refused(self.commit("edit evidence"))["record-only delta"])

    def test_a_deleted_record_refuses(self):
        head = self.authorize()
        self.git("rm", "-q", "docs/status.md")
        head = self.commit("delete a record")
        self.assertIn("docs/status.md: D", self.refused(head)["record-only delta"])

    def test_activations_must_be_the_reviewed_bytes(self):
        head = self.authorize()
        self.write({".github/workflows/publish.yml": "name: publish\n# edited in place\n"})
        self.assertIn("byte-for-byte", self.refused(self.commit("edited workflow"))["record-only delta"])
        self.write({".github/workflows/publish.yml": TEMPLATES["infra/github/templates/publish.yml"],
                    "infra/github/templates/approved-publish.json": json.dumps(
                        {"file": "infra/github/templates/publish.yml", "activate_as": ".github/workflows/publish.yml",
                         "sha256": "0" * 64})})
        self.assertIn("SHA-256", self.refused(self.commit("wrong manifest"))["record-only delta"])
        self.assertTrue(head)

    def test_the_authorization_cannot_be_repointed_or_rewritten(self):
        other = "d" * 40
        cases = {"repointed": {"commit": other}, "cap raised": {"max_authorized_aws_spend_usd": 12},
                 "campaign added": {"campaigns": ["C1-smoke", "C2-benchmark"]}, "spend lowered": None,
                 "status backward": None}
        for name, change in cases.items():
            with self.subTest(name):
                self.authorize()
                g = json.loads((self.root / "release-gates.json").read_text())
                c = g["candidates"][0]
                if name == "spend lowered":
                    c["recorded_aws_spend_usd"] = -1
                elif name == "status backward":
                    c["status"] = "proposed"
                else:
                    c.update(change)
                self.write({"release-gates.json": json.dumps(g, indent=1)})
                detail = self.refused(self.commit(name))
                # status back to proposed is refused by the status condition (the delta is pinned..HEAD)
                self.assertTrue(any("release-gates.json" in d or "pinned" in d or "status proposed" in d
                                    for d in detail.values()), detail)
                self.git("reset", "-q", "--hard", self.pinned)
                self.git("tag", "-d", V)

    def test_other_entries_of_the_gates_are_fixed(self):
        head = self.authorize()
        g = json.loads((self.root / "release-gates.json").read_text())
        g["releases"][1]["status"] = "released"
        self.write({"release-gates.json": json.dumps(g, indent=1)})
        self.assertIn("outside the entry", self.refused(self.commit("release flipped"))["record-only delta"])
        self.assertTrue(head)

    def test_approvals_are_append_only(self):
        head = self.authorize()
        self.write({"docs/05-approvals.md": "# Approvals (rewritten)\n" + APPROVED})
        self.assertIn("append-only", self.refused(self.commit("rewrite"))["record-only delta"])
        self.assertTrue(head)

    def test_the_digest_record_must_be_this_candidates(self):
        head = self.authorize()
        self.write({"images/digests.json": json.dumps({"release": V, "commit": "e" * 40})})
        self.assertIn("images/digests.json", self.refused(self.commit("wrong record"))["record-only delta"])
        self.assertTrue(head)


class RepositoryTest(unittest.TestCase):
    def test_lists_are_explicit_and_docs_are_not_a_wildcard(self):
        self.assertEqual(set(C.ACTIVATED), {".github/workflows/publish.yml", ".github/workflows/campaign.yml"})
        self.assertNotIn("docs/", C.NARRATIVE)
        self.assertTrue(C.NARRATIVE_DIR.startswith("docs/evidence/"))

    def test_no_tool_reads_a_narrative_record_as_input(self):
        """The narrative records may change after pinning only because nothing executable reads them.
        The approvals file is read (gate.py, candidate.py), so it is append-only, never narrative."""
        names = [*C.NARRATIVE, C.NARRATIVE_DIR]
        for py in [*ROOT.glob("tools/**/*.py"), *ROOT.glob("lifecycle/**/*.py"), *ROOT.glob("adapters/**/*.py")]:
            text = py.read_text()
            for n in names:
                if n in text and py.name != "candidate.py":
                    for line in (l for l in text.splitlines() if n in l):
                        self.assertTrue(line.lstrip().startswith("#") or '"""' in text.split(n)[0][-400:]
                                        or "read" not in line, f"{py}: reads {n}?")


if __name__ == "__main__":
    unittest.main()
