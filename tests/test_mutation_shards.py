"""Mutation shards (backlog 0.8-75): the parts are disjoint, cover every mutation exactly once,
are stable, and no mutation is dropped to save time. The CI wiring fails if any part fails."""

import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = runpy.run_path(str(ROOT / "tools/checks/lease_mutations.py"), run_name="lease_mutations")
MUTATIONS, shard = RUNNER["MUTATIONS"], RUNNER["shard"]


class ShardTest(unittest.TestCase):
    def test_parts_cover_every_mutation_exactly_once(self):
        names = [m.name for m in MUTATIONS]
        self.assertEqual(len(names), len(set(names)))
        for n in range(1, 9):
            parts = [[m.name for m in shard(MUTATIONS, f"{k}/{n}")] for k in range(1, n + 1)]
            flat = [x for p in parts for x in p]
            self.assertEqual(sorted(flat), sorted(names), n)
            self.assertEqual(len(flat), len(set(flat)), n)
            self.assertTrue(all(parts), n)

    def test_parts_are_stable(self):
        self.assertEqual([m.name for m in shard(MUTATIONS, "2/4")], [m.name for m in shard(MUTATIONS, "2/4")])

    def test_no_shard_is_the_whole_list(self):
        self.assertEqual(shard(MUTATIONS, None), list(MUTATIONS))

    def test_invalid_specs_are_refused(self):
        for spec in ("0/4", "5/4", "x/4", "4", "1/0", "-1/4"):
            with self.assertRaises(SystemExit, msg=spec):
                shard(MUTATIONS, spec)

    def test_every_mutation_names_tests(self):
        for m in MUTATIONS:
            self.assertTrue(m.tests, m.name)
            self.assertTrue(all(t.startswith("tests.") for t in m.tests), m.name)


class TargetedTestsTest(unittest.TestCase):
    """The 23 StageTest mutations name the tests that detected them; every named test exists, and
    a StageTest mutation without a measured detector still runs the whole StageTest."""

    def test_every_named_stage_test_exists(self):
        import tests.test_campaign as tc
        for name, tests in RUNNER["STAGE_DETECTORS"].items():
            self.assertTrue(tests, name)
            for t in tests:
                self.assertTrue(hasattr(tc.StageTest, t), f"{name}: {t}")

    def test_every_detector_belongs_to_a_registered_mutation(self):
        names = {m.name for m in MUTATIONS}
        self.assertLessEqual(set(RUNNER["STAGE_DETECTORS"]), names)

    def test_stage_mutations_are_targeted_or_whole(self):
        for m in MUTATIONS:
            if any(t.startswith("tests.test_campaign.StageTest") for t in m.tests):
                whole = m.tests == ("tests.test_campaign.StageTest",)
                self.assertTrue(whole or m.name in RUNNER["STAGE_DETECTORS"] or len(m.tests) == 1, m.name)


class WorkflowTest(unittest.TestCase):
    ci = (ROOT / ".github/workflows/ci.yml").read_text()

    def test_every_part_runs_and_the_result_is_consolidated(self):
        self.assertIn("shard: [1, 2]", self.ci)
        self.assertIn('python tools/checks/lease_mutations.py --shard "$SHARD/2"', self.ci)
        self.assertIn("fail-fast: false", self.ci)
        self.assertIn('test "$SHARDS" = success', self.ci)


if __name__ == "__main__":
    unittest.main()
