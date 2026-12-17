"""CI lane classifier (backlog 0.8-75 phase 1): only editorial Markdown takes the fast lane;
everything critical, unknown or cross-cutting gets every job, and any doubt is `full`."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.ci import classify as C

RECORDS = [
    "release-gates.json", "images/digests.json", "docs/05-approvals.md",
    "infra/github/templates/approved-campaign.json", "infra/github/templates/approved-publish.json",
    "docs/releases/v0.8.0.md", "docs/evidence/v0.8.0/campaigns/C1-smoke/run-1/SHA256SUMS",
    "docs/evidence/v0.8.0/campaigns/C1-smoke/run-1/summary.md",
    "docs/evidence/v0.8.0/evidence-collector/results/summary.md",
]
CRITICAL = [
    "upstream.lock", "eef.lock", "tools/inputs/inputs.lock.json",
    "infra/github/templates/campaign.yml", "infra/github/templates/publish.yml", ".github/workflows/ci.yml", ".github/workflows/campaign.yml",
    "tools/ci/classify.py", "tools/checks/lease_mutations.py", "tools/requirements-dev.txt",
    "tools/release/candidate.py", "tests/test_ci_classify.py", "eef/contracts/aws.json", "eef/GOVERNANCE.md",
    "docs/evidence/v0.8.0/rc4-provenance.json", "docs/evidence/v0.8.0/other-package/summary.md",
    "docs/releases/sub/v0.7.0.md", "docs/releases/v0.7.0.json",
    "README.md", "CLAUDE.md", "AGENTS.md", "docs/figure.png", "docs/notes.txt", "Makefile",
    "patches/upstream/0001.patch", "lifecycle/pdr_lifecycle/cleanup.py", "infra/terraform/modules/ecs/main.tf",
]
EDITORIAL = [
    "docs/status.md", "docs/collaboration/HANDOFF.md", "docs/collaboration/WORK_LOG.md",
    "docs/04-release-plan.md", "docs/adr/0015-tag-on-create.md", "docs/evidence/v0.8.0/rc4-publication.md",
    "docs/evidence/v0.8.0/c1-rc4-go-no-go.md", "docs/17-oidc-iam-roles.md",
]


class LaneTest(unittest.TestCase):
    def test_editorial_markdown_takes_the_fast_lane(self):
        for p in EDITORIAL:
            self.assertEqual(C.lane_of(p)[0], C.EDITORIAL, p)
        self.assertEqual(C.decide("pull_request", EDITORIAL)[0], C.EDITORIAL)

    def test_no_critical_path_is_editorial(self):
        for p in CRITICAL:
            self.assertEqual(C.lane_of(p)[0], C.FULL, p)

    def test_one_critical_path_among_editorial_ones_forces_full(self):
        for p in CRITICAL:
            self.assertEqual(C.decide("pull_request", EDITORIAL + [p])[0], C.FULL, p)

    def test_records_take_the_records_lane(self):
        for p in RECORDS:
            self.assertEqual(C.lane_of(p)[0], C.RECORDS, p)
        self.assertEqual(C.decide("pull_request", RECORDS)[0], C.RECORDS)
        self.assertEqual(C.decide("pull_request", RECORDS + EDITORIAL)[0], C.RECORDS)

    def test_one_full_path_among_records_forces_full(self):
        for p in CRITICAL:
            self.assertEqual(C.decide("pull_request", RECORDS + [p])[0], C.FULL, p)

    def test_records_never_reach_the_editorial_lane(self):
        for p in RECORDS:
            self.assertEqual(C.decide("pull_request", EDITORIAL + [p])[0], C.RECORDS, p)

    def test_the_lane_machinery_itself_is_never_a_record(self):
        for p in ("tools/ci/classify.py", ".github/workflows/ci.yml", "tests/test_ci_classify.py",
                  "tools/checks/lease_mutations.py", "tools/requirements-dev.txt", "tools/release/candidate.py",
                  "tests/test_candidate.py", "tools/release/prepin.py", "tools/lifecycle/image_digests.py"):
            self.assertEqual(C.lane_of(p)[0], C.FULL, p)

    def test_every_test_that_reads_a_record_runs_in_the_records_lane(self):
        """A test module that names a record file must be in RECORD_TESTS (whole, or the class that
        names it). Fails when a new test starts reading a record and nobody adds it to the lane."""
        import ast
        root = Path(__file__).resolve().parent
        names = [*C.RECORD_FILES, "docs/releases/", "docs/evidence/"]
        missing = []
        for f in sorted(root.glob("test_*.py")):
            mod = f"tests.{f.stem}"
            if mod == "tests.test_ci_classify" or mod in C.RECORD_TESTS:
                continue
            tree = ast.parse(f.read_text())
            for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
                text = ast.get_source_segment(f.read_text(), cls) or ""
                if any(n in text for n in names) and f"{mod}.{cls.name}" not in C.RECORD_TESTS:
                    missing.append(f"{mod}.{cls.name}")
        self.assertEqual(missing, [])

    def test_unusual_names_are_full(self):
        for p in ("docs/../release-gates.json", "/docs/x.md", "docs/a b.md", "docs/x.md\n", "docs/é.md", ""):
            self.assertEqual(C.lane_of(p)[0], C.FULL, repr(p))

    def test_fail_closed_decisions(self):
        self.assertEqual(C.decide("push", EDITORIAL)[0], C.FULL)
        self.assertEqual(C.decide("workflow_dispatch", EDITORIAL)[0], C.FULL)
        self.assertEqual(C.decide("", EDITORIAL)[0], C.FULL)
        self.assertEqual(C.decide("pull_request_target", EDITORIAL)[0], C.FULL)
        self.assertEqual(C.decide("pull_request", None)[0], C.FULL)
        self.assertEqual(C.decide("pull_request", [])[0], C.FULL)


class GitTest(unittest.TestCase):
    """The change list comes from the merge commit, renames count twice, no merge commit is full."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        self.git("init", "-q", "-b", "main")
        self.write("docs/status.md", "a\n")
        self.write("release-gates.json", "{}\n")
        self.commit("base")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], env=self.env, check=True, capture_output=True)

    def write(self, rel, text):
        (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / rel).write_text(text)

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def merge(self, change):
        self.git("checkout", "-q", "-b", "pr")
        change()
        self.commit("pr")
        self.git("checkout", "-q", "main")
        self.write("docs/other.md", "main moved on\n")
        self.commit("main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "pr")

    def run_main(self, event="pull_request"):
        out = self.repo / "out.txt"
        self.assertEqual(C.main(["--repo", str(self.repo), "--event", event, "--github-output", str(out)]), 0)
        return out.read_text().strip()

    def test_editorial_pull_request(self):
        self.merge(lambda: self.write("docs/status.md", "b\n"))
        self.assertEqual(C.changed_paths(self.repo), ["docs/status.md"])
        self.assertEqual(self.run_main(), "lane=editorial")

    def test_main_side_changes_are_not_the_pull_requests(self):
        self.merge(lambda: self.write("docs/status.md", "b\n"))
        self.assertNotIn("docs/other.md", C.changed_paths(self.repo))

    def test_critical_pull_request(self):
        self.merge(lambda: self.write("upstream.lock", '{"x": 1}\n'))
        self.assertEqual(self.run_main(), "lane=full")

    def test_records_pull_request(self):
        self.merge(lambda: self.write("release-gates.json", '{"x": 1}\n'))
        self.assertEqual(self.run_main(), "lane=records")

    def test_records_with_a_tool_change_is_full(self):
        def change():
            self.write("release-gates.json", '{"x": 2}\n')
            self.write("tools/ci/classify.py", "print('editorial')\n")
        self.merge(change)
        self.assertEqual(self.run_main(), "lane=full")

    def test_rename_of_a_record_into_docs_counts_both_paths(self):
        self.merge(lambda: self.git("mv", "release-gates.json", "docs/gates.md"))
        self.assertEqual(sorted(C.changed_paths(self.repo)), ["docs/gates.md", "release-gates.json"])
        self.assertEqual(self.run_main(), "lane=records")

    def test_no_merge_commit_is_full(self):
        self.write("docs/status.md", "c\n")
        self.commit("direct")
        self.assertIsNone(C.changed_paths(self.repo))
        self.assertEqual(self.run_main(), "lane=full")

    def test_push_is_full(self):
        self.merge(lambda: self.write("docs/status.md", "b\n"))
        self.assertEqual(self.run_main("push"), "lane=full")

    def test_not_a_repository_is_full(self):
        out = self.repo / "o.txt"
        C.main(["--repo", str(self.repo / "nowhere"), "--event", "pull_request", "--github-output", str(out)])
        self.assertEqual(out.read_text().strip(), "lane=full")


class WorkflowTest(unittest.TestCase):
    """The workflow wiring: the judge comes from the base commit, the skippable jobs run unless
    the answer is exactly `editorial`, and the cheap jobs never depend on the classifier."""

    ci = (Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml").read_text()

    def job(self, name):
        start = self.ci.index(f"\n  {name}:\n")
        nxt = self.ci.find("\n  ", start + 1)
        while nxt != -1 and self.ci[nxt + 3] == " ":
            nxt = self.ci.find("\n  ", nxt + 1)
        return self.ci[start:nxt if nxt != -1 else None]

    def test_judge_from_the_base_commit(self):
        j = self.job("classify")
        self.assertIn("git archive 'HEAD^1' tools/ci/classify.py", j)
        self.assertIn("python3 -I", j)
        self.assertIn("fetch-depth: 2", j)

    REQUIRED = ("checks", "lint", "security", "terraform", "adapters")  # ruleset protect-main

    def test_full_only_jobs_skip_in_the_editorial_and_records_lanes_only(self):
        cond = ("if: ${{ !cancelled() && needs.classify.outputs.lane != 'editorial' "
                "&& needs.classify.outputs.lane != 'records' }}")
        for name in ("terraform", "mutations-shard", "mutations"):
            j = self.job(name)
            self.assertIn("needs:", j, name)
            self.assertIn(cond, j, name)

    def test_adapters_runs_in_every_lane_but_editorial(self):
        j = self.job("adapters")
        self.assertIn("needs: classify", j)
        self.assertIn("if: ${{ !cancelled() && needs.classify.outputs.lane != 'editorial' }}", j)

    def test_record_tests_run_in_a_required_job(self):
        """A failure of the record tests must block the merge: they run in adapters (required),
        never in a job of their own, which the ruleset would not require."""
        self.assertNotIn("\n  records:\n", self.ci)
        self.assertIn("adapters", self.REQUIRED)
        j = self.job("adapters")
        for step in ("Record tests (records lane)", "Mutations inside the record tests (records lane)"):
            block = j[j.index(step):].split("\n      - ", 1)[0]
            self.assertIn("if: needs.classify.outputs.lane == 'records'", block, step)
        self.assertIn("tools/ci/classify.py --record-tests", j)
        self.assertIn("lease_mutations.py --within", j)

    def test_heavy_adapters_steps_never_run_in_the_records_lane(self):
        steps = self.job("adapters").split("\n      - ")[1:]
        heavy = [st for st in steps if st.startswith("name: ") and "records lane" not in st.split("\n")[0]
                 and not st.startswith("name: Install pinned")]
        self.assertGreaterEqual(len(heavy), 7)
        for st in heavy:
            self.assertIn("if: needs.classify.outputs.lane != 'records'", st, st.split("\n")[0])

    def test_cheap_jobs_do_not_depend_on_the_classifier(self):
        for name in ("checks", "lint", "security"):
            j = self.job(name)
            self.assertNotIn("needs:", j, name)
            self.assertNotIn("if:", j.split("steps:")[0], name)


if __name__ == "__main__":
    unittest.main()

# CI acceptance (0.8-75), throwaway
