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


if __name__ == "__main__":
    unittest.main()
