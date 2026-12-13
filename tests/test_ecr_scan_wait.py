"""ADR 0014 D3 (0.8-45): the bounded registry scan wait of publish.yml, with a fake AWS CLI and clock.

O-2 run 49128327489 failed because `aws ecr wait image-scan-complete` gave up at the first
ScanNotFoundException, two seconds after the push. The wait now retries only the expected
transient states, within 300 s, and fails at once on anything else.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.release import ecr_scan_wait as W

DIGEST = "sha256:" + "a" * 64


class Clock:
    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def run(answers, timeout=300):
    clock, seen = Clock(), []

    def call(repo, digest):
        seen.append((repo, digest))
        clock.t += 1  # each call takes a second
        return answers[min(len(seen) - 1, len(answers) - 1)]
    ok, attempts = W.wait("pdr-images/pipeline", DIGEST, timeout, call=call, sleep=clock.sleep, clock=clock.now, log=lambda m: None)
    return ok, attempts, clock


NOT_FOUND = (None, "ScanNotFoundException", "")


class Wait(unittest.TestCase):
    def test_the_o2_race_now_waits(self):
        ok, attempts, clock = run([NOT_FOUND, NOT_FOUND, ("IN_PROGRESS", None, ""), ("COMPLETE", None, "")])
        self.assertTrue(ok)
        self.assertEqual(len(attempts), 4)
        self.assertEqual(clock.sleeps, [5, 10, 20])

    def test_complete_at_once(self):
        ok, _attempts, clock = run([("COMPLETE", None, "")])
        self.assertTrue(ok)
        self.assertEqual(clock.sleeps, [])

    def test_backoff_caps_at_30_and_the_deadline_holds(self):
        ok, _attempts, clock = run([("PENDING", None, "")])
        self.assertFalse(ok)
        self.assertEqual(clock.sleeps[:5], [5, 10, 20, 30, 30])
        self.assertTrue(all(s <= 30 for s in clock.sleeps))
        self.assertLessEqual(clock.t, 300 + 1)

    def test_throttling_is_transient(self):
        ok, *_ = run([(None, "ThrottlingException", ""), ("COMPLETE", None, "")])
        self.assertTrue(ok)

    def test_definitive_states_fail_at_once(self):
        for status in ("FAILED", "UNSUPPORTED_IMAGE", "FINDINGS_UNAVAILABLE", "SCAN_ELIGIBILITY_EXPIRED", "ACTIVE", "SOMETHING_NEW"):
            with self.subTest(status=status):
                ok, attempts, clock = run([(status, None, ""), ("COMPLETE", None, "")])
                self.assertFalse(ok)
                self.assertEqual((len(attempts), clock.sleeps), (1, []))

    def test_definitive_errors_fail_at_once(self):
        for code in ("AccessDeniedException", "ImageNotFoundException", "RepositoryNotFoundException",
                     "InvalidParameterException", "UnknownError", "UnparsableResponse", "ExpiredTokenException"):
            with self.subTest(code=code):
                ok, attempts, clock = run([(None, code, "x"), ("COMPLETE", None, "")])
                self.assertFalse(ok)
                self.assertEqual((len(attempts), clock.sleeps), (1, []))

    def test_never_pushes_or_tags(self):
        src = (ROOT / "tools/release/ecr_scan_wait.py").read_text()
        for word in ("put-image", "put_image", "docker push", "batch-delete", "put-image-tag", "start-image-scan"):
            self.assertNotIn(word, src)
        self.assertIn('"describe-image-scan-findings"', src)

    def test_arguments(self):
        self.assertEqual(W.main(["--repository", "pdr-images/pipeline", "--digest", "sha256:short"]), 2)
        self.assertEqual(W.main(["--repository", "Bad Repo", "--digest", DIGEST]), 2)
        self.assertEqual(W.main(["--repository", "pdr-images/pipeline", "--digest", DIGEST, "--timeout", "5000"]), 2)

    def test_error_code_parsing(self):
        msg = "An error occurred (ScanNotFoundException) when calling the DescribeImageScanFindings operation: x"
        self.assertEqual(W.ERROR_CODE.search(msg).group(1), "ScanNotFoundException")


class Template(unittest.TestCase):
    def test_publish_uses_the_bounded_wait_and_keeps_the_critical_gate(self):
        text = (ROOT / "infra/github/templates/publish.yml").read_text()
        self.assertNotIn("aws ecr wait image-scan-complete", text)
        self.assertIn("python3 tools/release/ecr_scan_wait.py", text)
        wait_at = text.index("ecr_scan_wait.py")
        self.assertLess(wait_at, text.index("Critical finding(s); the release tag is not added"))
        self.assertLess(wait_at, text.index("aws ecr put-image --repository-name"))


if __name__ == "__main__":
    unittest.main()
