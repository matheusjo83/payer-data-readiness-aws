"""IAM mutation runner (backlog 0.8-75 phase 2, item 3; defect 0.8-78): a baseline without any
mutation must pass before a detection counts, the copy holds everything the modules read
(lifecycle/ for the watchdog archive), init runs once per directory and never concurrently."""

import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "tools/checks/iam_mutations.py").read_text()
R = runpy.run_path(str(ROOT / "tools/checks/iam_mutations.py"), run_name="iam_mutations")


class RunnerTest(unittest.TestCase):
    def test_baseline_before_any_mutation(self):
        main = SRC[SRC.index("def main("):]
        self.assertLess(main.index("baseline(dirs, env, prepared)"), main.index("pool.submit(run"))
        self.assertIn("BASELINE FAILED", main)

    def test_the_copy_holds_lifecycle_for_the_watchdog_archive(self):
        tf = (ROOT / "infra/terraform/modules/budget-guardrails/main.tf").read_text()
        self.assertIn('source_dir  = "${path.module}/../../../../lifecycle"', tf)
        self.assertIn('shutil.copytree(ROOT / "lifecycle", base / "lifecycle"', SRC)
        self.assertIn('shutil.copytree(prepared / "lifecycle", Path(tmp) / "lifecycle")', SRC)

    def test_init_only_in_prepare_and_mutations_run_test_only(self):
        run_src = SRC[SRC.index("def run("):SRC.index("def baseline(")]
        self.assertNotIn('"init"', run_src)
        prep = SRC[SRC.index("def prepare("):SRC.index("def run(")]
        self.assertIn('"init"', prep)
        self.assertNotIn("ThreadPoolExecutor", prep)

    def test_every_mutation_is_still_listed_and_applicable(self):
        self.assertEqual(len(R["MUTATIONS"]), 81)
        self.assertEqual(R["check_applicable"](), [])


    def test_an_unknown_name_is_refused_not_passed(self):
        # found 2026-12-21: --only with an unknown name ran nothing and exited 0 ("0 of 0 detected")
        self.assertEqual(R["main"](["--only", "no-such-mutation"]), 2)
        lease = runpy.run_path(str(ROOT / "tools/checks/lease_mutations.py"), run_name="lease_mutations")
        self.assertEqual(lease["main"](["--only", "no-such-mutation"]), 2)


if __name__ == "__main__":
    unittest.main()
