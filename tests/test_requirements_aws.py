"""tools/requirements-aws.txt (F-13, D-85): the AWS SDK of the credentialed GitHub jobs. Every
package, transitive ones included, is pinned with a wheel hash (pip --require-hashes --no-deps,
D-36), and boto3 is the version of the development environment (tools/requirements-dev.txt), the
one the controllers and their tests run with. Standard library only."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.security import scan

REQ = ROOT / "tools/requirements-aws.txt"
# boto3's dependency closure: with --no-deps, a missing package fails at import, not at install.
CLOSURE = {"boto3", "botocore", "jmespath", "python-dateutil", "s3transfer", "six", "urllib3"}


def entries(text: str) -> dict[str, tuple[str, list[str]]]:
    out = {}
    for block in re.sub(r"\\\n\s*", " ", text).splitlines():
        block = block.split("#", 1)[0].strip()
        if not block:
            continue
        m = re.fullmatch(r"([A-Za-z0-9_.-]+)==(\S+)((?:\s+--hash=sha256:[0-9a-f]{64})+)", block)
        if not m:
            raise AssertionError(f"not a hash-pinned requirement: {block}")
        out[m.group(1).lower()] = (m.group(2), re.findall(r"[0-9a-f]{64}", m.group(3)))
    return out


class RequirementsAwsTest(unittest.TestCase):
    def test_every_package_is_pinned_with_a_hash(self):
        found = entries(REQ.read_text())
        self.assertEqual(set(found), CLOSURE)
        for name, (version, hashes) in found.items():
            self.assertTrue(hashes, name)
            self.assertNotRegex(version, r"[*<>~!]", name)

    def test_boto3_matches_the_development_environment(self):
        dev = dict(re.findall(r"^([A-Za-z0-9_.-]+)==(\S+)", (ROOT / "tools/requirements-dev.txt").read_text(), re.MULTILINE))
        found = entries(REQ.read_text())
        self.assertEqual(found["boto3"][0], dev["boto3"])
        self.assertEqual(found["botocore"][0], dev["boto3"], "botocore moves in step with boto3")

    def test_mutation_an_unhashed_line_is_refused(self):
        with self.assertRaises(AssertionError):
            entries(REQ.read_text() + "\nrequests==2.32.0\n")

    def test_the_dependency_scan_covers_it(self):
        """The gate finds the files by itself (D-126), and both jobs of the CI run it without a list."""
        self.assertTrue(scan.DEPENDENCY_FILE.search(REQ.relative_to(ROOT).as_posix()))
        self.assertRegex((ROOT / ".github/workflows/ci.yml").read_text(), r"scan\.py deps --kev \S+ --out scan\n")


if __name__ == "__main__":
    unittest.main()
