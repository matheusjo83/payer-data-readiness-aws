"""Docker Hub resilience in CI (backlog 0.8-75 phase 2, item 4): only the image pull is retried,
a bounded number of times, by digest; the pulled image is checked against the digest; no test,
scan or integrity step is retried."""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

CI = (Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml").read_text()


def pull_loop() -> str:
    m = re.search(r"( {10}for wait in [^\n]*\n(?: {12}[^\n]*\n)+ {10}done\n)", CI)
    assert m, "pull loop not found"
    return m.group(1)


class PullRetryTest(unittest.TestCase):
    def test_one_bounded_loop_that_only_pulls(self):
        self.assertEqual(CI.count("for wait in "), 1)
        body = pull_loop()
        self.assertIn('docker pull -q "$PG_IMAGE" && break', body)
        commands = [ln.strip().split()[0] for ln in body.splitlines()[1:-1]]
        self.assertTrue(set(commands) <= {"docker", "[", "echo"}, commands)
        self.assertIn("PG_IMAGE: postgres:16@sha256:", CI)

    def test_the_pulled_image_is_checked_against_the_digest(self):
        self.assertIn("docker image inspect \"$PG_IMAGE\" --format '{{index .RepoDigests 0}}' | grep -qF \"${PG_IMAGE#*@}\"", CI)

    def test_no_other_retry_in_the_workflow(self):
        for word in ("retry-on", "nick-fields/retry", "continue-on-error", "until "):
            self.assertNotIn(word, CI, word)

    def test_the_loop_gives_up_after_four_refusals(self):
        """Run the loop with a docker that always refuses and no real sleep: four pulls, exit 1."""
        with tempfile.TemporaryDirectory() as tmp:
            bin_ = Path(tmp)
            (bin_ / "docker").write_text(f'#!/bin/sh\necho "$@" >> {tmp}/calls\nexit 1\n')
            (bin_ / "sleep").write_text("#!/bin/sh\nexit 0\n")
            for f in ("docker", "sleep"):
                (bin_ / f).chmod(0o755)
            script = "set -e\nPG_IMAGE=postgres:16@sha256:abc\n" + "\n".join(
                ln[10:] for ln in pull_loop().splitlines())
            r = subprocess.run(["bash", "-c", script], env={"PATH": f"{bin_}:/usr/bin:/bin"},
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertEqual((bin_ / "calls").read_text().count("pull"), 4)

    def test_the_loop_stops_at_the_first_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin_ = Path(tmp)
            (bin_ / "docker").write_text(
                f'#!/bin/sh\necho "$@" >> {tmp}/calls\n[ "$(wc -l < {tmp}/calls)" -ge 2 ]\n')
            (bin_ / "sleep").write_text("#!/bin/sh\nexit 0\n")
            for f in ("docker", "sleep"):
                (bin_ / f).chmod(0o755)
            script = "set -e\nPG_IMAGE=postgres:16@sha256:abc\n" + "\n".join(
                ln[10:] for ln in pull_loop().splitlines())
            r = subprocess.run(["bash", "-c", script], env={"PATH": f"{bin_}:/usr/bin:/bin"},
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual((bin_ / "calls").read_text().count("pull"), 2)


class ParallelGroupsFailureTest(unittest.TestCase):
    """tools/checks/parallel_tests.py fails when any group fails, and refuses overlapping groups."""

    def run_groups(self, *groups):
        import sys
        root = Path(__file__).resolve().parents[1]
        args = [sys.executable, str(root / "tools/checks/parallel_tests.py"), "--jobs", "2"]
        for g in groups:
            args += ["--group", g]
        return subprocess.run(args, capture_output=True, text=True, cwd=root)

    def test_a_failing_group_fails_the_run(self):
        r = self.run_groups("tests.test_ci_classify.LaneTest", "tests.no_such_module_for_this_check")
        self.assertEqual(r.returncode, 1, r.stdout[-500:])
        self.assertIn("1 of 2 groups passed; failed: [2]", r.stdout)

    def test_all_groups_passing_passes(self):
        r = self.run_groups("tests.test_ci_classify.LaneTest", "tests.test_mutation_shards.ShardTest")
        self.assertEqual(r.returncode, 0, r.stdout[-500:])

    def test_a_target_in_two_groups_is_refused(self):
        r = self.run_groups("tests.test_ci_classify.LaneTest", "tests.test_ci_classify.LaneTest")
        self.assertNotEqual(r.returncode, 0)


LIFECYCLE_MODULES = ['tests.test_lifecycle', 'tests.test_lifecycle_simulation', 'tests.test_campaign_template', 'tests.test_campaign', 'tests.test_cleanup', 'tests.test_cleanup_template', 'tests.test_lease', 'tests.test_failures', 'tests.test_api_task', 'tests.test_smart_keys']


class LifecycleGroupsTest(unittest.TestCase):
    """The lifecycle step runs every module it ran before 0.8-75, each exactly once."""

    def test_every_module_once(self):
        step = CI[CI.index("tools/checks/parallel_tests.py --jobs 4"):]
        step = step[:step.index("\n\n")]
        groups = re.findall(r'--group "([^"]+)"', step)
        flat = [m for g in groups for m in g.split()]
        self.assertEqual(sorted(flat), sorted(LIFECYCLE_MODULES))
        self.assertEqual(len(flat), len(set(flat)))
        self.assertTrue(all(m.startswith("tests.") for m in flat), flat)


if __name__ == "__main__":
    unittest.main()
