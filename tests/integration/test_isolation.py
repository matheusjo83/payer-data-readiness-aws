"""What a task's isolation takes away, seen from inside a container started from its definition (D-125).

SIMULATED: a local Docker container with the options of the container definition (tools/contract/run.py), not Fargate.
Every question is also asked of a container without them, and as root in both: a probe that cannot see the difference
proves nothing. Needs PDR_INTEGRATION=1, Docker and the PostgreSQL image of the `adapters` job.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
IMAGE = "postgres:16@sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a"
PROBE = """
awk '/^Cap(Eff|Bnd)/ {print $1 $2}' /proc/self/status
touch /etc/probe 2>/dev/null && echo root-filesystem-written
touch /tmp/f && chown 1234 /tmp/f 2>/dev/null && echo owner-changed
true
"""
DEFINITION = {"readonlyRootFilesystem": True, "linuxParameters": {"capabilities": {"drop": ["ALL"], "add": []}}}


@unittest.skipUnless(os.environ.get("PDR_INTEGRATION") == "1" and shutil.which("docker"), "set PDR_INTEGRATION=1 (needs Docker)")
class IsolationTest(unittest.TestCase):
    def probe(self, *options: str) -> tuple[dict, str]:
        r = subprocess.run(["docker", "run", "--rm", "--network", "none", "--user", "0", "--tmpfs", "/tmp", *options, "--entrypoint", "sh",
                            IMAGE, "-c", PROBE], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return {k: int(v, 16) for k, v in re.findall(r"(Cap\w+):([0-9a-f]+)", r.stdout)}, r.stdout

    def test_nothing_is_left_even_for_root(self):
        from tools.contract import run
        caps, out = self.probe(*run.isolation(DEFINITION))
        self.assertEqual(caps, {"CapEff": 0, "CapBnd": 0})
        self.assertNotIn("written", out)
        self.assertNotIn("changed", out)

    def test_the_probe_sees_what_is_not_taken_away(self):
        caps, out = self.probe()
        self.assertTrue(caps["CapEff"] and caps["CapBnd"])
        self.assertIn("root-filesystem-written", out)
        self.assertIn("owner-changed", out)


if __name__ == "__main__":
    unittest.main()
