"""The AWS evidence as an outer package in upstream's format (D-50): nested packages unchanged,
their hashes validated, nothing unsanitized published."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.lifecycle import evidence

UPSTREAM_EVIDENCE = ROOT / ".upstream" / "scripts" / "evidence.py"


def upstream_module():
    spec = importlib.util.spec_from_file_location("upstream_evidence", UPSTREAM_EVIDENCE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def inner(path: Path, text: str = "{}\n") -> Path:
    """A package as upstream writes one (its rules, reimplemented without its tree)."""
    (path / "results").mkdir(parents=True)
    (path / "logs").mkdir()
    (path / "results" / "benchmark.json").write_text(text)
    (path / "REPRODUCE.md").write_text("make scale\n")
    (path / "LIMITATIONS.md").write_text("# Limitations\n")
    (path / evidence.MANIFEST).write_text(json.dumps({
        "format": evidence.FORMAT, "kind": "scale-benchmark", "scenario": "1x",
        "facts": {"dataset.fingerprint": {"value": "sha256:ab", "provenance": "recorded"}}}) + "\n")
    evidence.write_sums(path)
    return path


def outer(out: Path, nested: dict) -> tuple[dict, list[str]]:
    return evidence.package(out, {"aws.region": evidence.fact("us-east-1", "recorded"),
                                  "memory.process_peak": evidence.fact(None, "not_recorded", "no workload")},
                            {"inventory.json": "[]\n"}, {}, nested, "run it", ["simulation"])


class NestingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_nested_unchanged_and_recorded(self):
        src = inner(self.t / "in")
        m, problems = outer(self.t / "out", {"upstream-1x": src})
        self.assertEqual(problems, [])
        for p in src.rglob("*"):
            if p.is_file():
                self.assertEqual((self.t / "out" / "upstream-1x" / p.relative_to(src)).read_bytes(), p.read_bytes())
        self.assertEqual(m["nested"]["upstream-1x"]["manifest_sha256"], evidence.sha256_file(src / evidence.MANIFEST))
        self.assertEqual(evidence.verify(self.t / "out"), [])

    def test_tampered_child_is_found_twice(self):
        outer(self.t / "out", {"upstream-1x": inner(self.t / "in")})
        child = self.t / "out" / "upstream-1x"
        (child / "results" / "benchmark.json").write_text('{"x": 1}\n')
        problems = evidence.verify(self.t / "out")
        self.assertIn("upstream-1x/checksum mismatch: results/benchmark.json", problems)
        self.assertIn("checksum mismatch: upstream-1x/results/benchmark.json", problems)
        # a child re-sealed after the change passes its own check, not the outer record
        evidence.write_sums(child)
        problems = evidence.verify(self.t / "out")
        self.assertIn("nested package upstream-1x differs from its recorded hashes", problems)

    def test_child_the_sanitizer_would_change_is_refused_not_rewritten(self):
        account = "1" * 6 + "2" * 6
        src = inner(self.t / "in", '{"task": "arn:aws:ecs:us-east-1:' + account + ':task/c/1"}\n')
        before = (src / "results" / "benchmark.json").read_text()
        m, problems = outer(self.t / "out", {"upstream-1x": src})
        self.assertTrue(any("would be sanitized: results/benchmark.json" in p for p in problems), problems)
        self.assertFalse((self.t / "out" / "upstream-1x").exists())
        self.assertEqual((src / "results" / "benchmark.json").read_text(), before)
        self.assertEqual(m["problems_found"], problems)

    def test_child_failing_its_own_check_is_left_out(self):
        src = inner(self.t / "in")
        (src / "results" / "extra.txt").write_text("x")
        _, problems = outer(self.t / "out", {"upstream-1x": src})
        self.assertIn("upstream-1x: not in SHA256SUMS: results/extra.txt", problems)

    def test_names_and_unknown_provenance(self):
        with self.assertRaises(ValueError):
            outer(self.t / "out", {"1x": inner(self.t / "in")})
        with self.assertRaises(ValueError):
            evidence.fact(1, "guessed")
        self.assertIsNone(evidence.fact(1, "not_recorded")["value"])


@unittest.skipUnless(UPSTREAM_EVIDENCE.is_file(), "upstream not fetched (tools/upstream/fetch.sh)")
class UpstreamFormatTest(unittest.TestCase):
    def test_upstreams_own_package_nests_and_upstreams_verify_accepts_the_outer(self):
        up = upstream_module()
        self.assertEqual((up.FORMAT, up.MANIFEST, up.SUMS, tuple(up.PROVENANCE)),
                         (evidence.FORMAT, evidence.MANIFEST, evidence.SUMS, evidence.PROVENANCE))
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            up.write_package(t / "in", {"kind": "test", "scenario": "1x",
                                        "facts": {"x": up.fact(1, "recorded")}},
                             {"r.json": "{}"}, {"l.log": "ok"}, "again", ["none"])
            _, problems = outer(t / "out", {"upstream-1x": t / "in"})
            self.assertEqual(problems, [])
            self.assertEqual(up.verify(t / "out"), [])
            self.assertEqual(evidence.verify(t / "out"), [])


if __name__ == "__main__":
    unittest.main()
