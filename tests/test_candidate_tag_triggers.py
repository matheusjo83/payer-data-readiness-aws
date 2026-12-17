"""Candidate tags (v*-rc.*) start no secondary workflow (backlog 0.8-56): release and equivalence
keep final release tags, and k6 and ducklake-stress run on branches only."""

import fnmatch
import re
import unittest
from pathlib import Path

WF = Path(__file__).resolve().parents[1] / ".github/workflows"


def tag_patterns(text: str):
    m = re.search(r"^    tags: \[(.*)\]$", text, re.MULTILINE)
    return [p.strip().strip('"') for p in m.group(1).split(",")] if m else None


def matches(patterns, tag):
    ok = False
    for p in patterns:  # GitHub: later patterns override earlier ones; "!" excludes
        if p.startswith("!") and fnmatch.fnmatchcase(tag, p[1:]):
            ok = False
        elif not p.startswith("!") and fnmatch.fnmatchcase(tag, p):
            ok = True
    return ok


class CandidateTagTriggerTest(unittest.TestCase):
    def test_release_and_equivalence_skip_candidate_tags_only(self):
        for name in ("release.yml", "equivalence.yml"):
            pats = tag_patterns((WF / name).read_text())
            self.assertIsNotNone(pats, name)
            for tag in ("v0.8.0-rc.1", "v0.8.0-rc.4", "v1.0.0-rc.12"):
                self.assertFalse(matches(pats, tag), f"{name} {tag}")
            for tag in ("v0.8.0", "v0.7.0", "v1.0.0"):
                self.assertTrue(matches(pats, tag), f"{name} {tag}")

    def test_k6_and_ducklake_push_on_branches_only(self):
        for name in ("k6.yml", "ducklake-stress.yml"):
            text = (WF / name).read_text()
            push = text.split("\n  push:", 1)[1].split("\n  workflow_dispatch:", 1)[0]
            self.assertIn('branches: ["**"]', push, name)
            self.assertNotIn("tags:", push, name)


if __name__ == "__main__":
    unittest.main()
