"""tools/contract/compare_runs.py: exact values fail on any difference, observed ones never do (D-110)."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from tools.contract import compare_runs as C

LOG = [
    "Loaded: 5094 member rows (94 duplicates), 300 providers, 25000 claims, 62795 claim lines (312 orphans), 3000 prior auths",
    json.dumps({"step": "load-fhir", "message": "[success] synthea.Patient -> bronze.fhir_patient (556 rows, 1.0 s)"}),
    "12 of 402 WARN 44 not_null_stg_legacy__members_birth_date  [WARN 44 in 0.1s]",
    "Done. PASS=396 WARN=6 ERROR=0 SKIP=0 NO-OP=0 REUSED=0 TOTAL=402",
]


class CompareRunsTest(unittest.TestCase):
    def run_dir(self, root: Path, name: str, lines=LOG, seconds=1.0, passed=True, image="sha256:a") -> Path:
        d = root / name
        d.mkdir()
        (d / "task-01-x.log").write_text("\n".join(lines) + "\n")
        (d / "result.json").write_text(json.dumps({"passed": passed, "image_id": image, "commit": "c",
                                                   "steps": [{"step": "seed", "seconds": seconds, "peak_rss_mb": 10}]}))
        return d

    def main(self, *dirs, baseline=None):
        out = dirs[0].parent / "out.json"
        extra = []
        if baseline is not None:
            b = dirs[0].parent / "base.json"
            b.write_text(json.dumps(baseline))
            extra = ["--baseline", str(b)]
        code = C.main([*map(str, dirs), "--out", str(out), *extra])
        return code, json.loads(out.read_text())

    def test_times_may_differ_values_may_not(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            a, b = self.run_dir(root, "a"), self.run_dir(root, "b", seconds=9.0)
            code, doc = self.main(a, b)
            self.assertEqual((code, doc["identical"]), (0, True))
            self.assertEqual(doc["observed"]["seed"]["seconds"], [1.0, 9.0])
            self.assertEqual(doc["exact"]["fhir resources"], 556)
            self.assertEqual(doc["exact"]["dbt total"], 402)
            c = self.run_dir(root, "c", [x.replace("556", "557") for x in LOG])
            code, doc = self.main(a, c)
            self.assertEqual((code, doc["identical"]), (1, False))
            self.assertIn("rows bronze.fhir_patient", doc["differences_between_runs"]["run 1 and run 2"])

    def test_a_missing_value_another_image_a_failed_or_an_empty_run_fail(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            a = self.run_dir(root, "a")
            for name, kw in (("m", {"lines": LOG[:-1]}), ("i", {"image": "sha256:b"}), ("f", {"passed": False})):
                self.assertEqual(self.main(a, self.run_dir(root, name, **kw))[0], 1, name)
            self.assertEqual(self.main(self.run_dir(root, "e1", []), self.run_dir(root, "e2", []))[0], 1)

    def test_a_difference_from_the_baseline_is_listed_not_judged(self):
        with tempfile.TemporaryDirectory() as t:
            a = self.run_dir(Path(t), "a")
            facts = {"workload": copy.deepcopy(C.workload_facts.parse(LOG)), "dbt": [C.dbt_total(LOG)]}
            code, doc = self.main(a, baseline=facts)
            self.assertEqual((code, doc["differences_from_baseline"]), (0, {}))
            facts["dbt"][0]["total"] = 401
            code, doc = self.main(a, baseline=facts)
            self.assertEqual((code, doc["differences_from_baseline"]), (0, {"dbt total": [401, 402]}))


if __name__ == "__main__":
    unittest.main()
