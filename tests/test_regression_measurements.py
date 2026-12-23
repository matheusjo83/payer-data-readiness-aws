"""Regression method 2 (D-113): real changes are found although the controls vary, and chance is not called a change."""

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.regression import classify, conditions
from tools.regression import measurements as M

EXPLAINED = json.loads((ROOT / "tools/regression/explained.json").read_text())
SPECS = M.measurement_specs(EXPLAINED)
POOL = ROOT / "docs/evidence/v0.8.0/regression-method-2/calibration-pool.json"
TIME, FREE = ("scale", "step_seconds", "dbt_build"), ("scale", "step_min_available_mb", "dbt_build")
DISK, CPU = ("scale", "disk_mb", "lakehouse_parquet"), ("scale", "container_mean_cpu_pct", "legacy-db:pbm_load")
NOISY = [30.0, 41.0, 33.0, 36.0, 45.0]  # controls that vary by half


def runs(key, base, head, controls):
    return [{key: v} if v is not None else {} for v in (base, head, *controls)]


def both(key, base, head, controls, adapted=None):
    r = runs(key, base, head, controls)
    return {"reference": r, "adapted": adapted if adapted is not None else r}


class RuleTest(unittest.TestCase):
    def cls(self, sides, accepted=()):
        r = M.evaluate(sides, SPECS, accepted)
        self.assertEqual(r["problems"], [])
        self.assertEqual(len(r["items"]), 1)
        return r["items"][0]["class"], r["passed"]

    def test_the_same_distribution_is_natural_variation(self):
        self.assertEqual(self.cls(both(TIME, 35.0, 38.0, NOISY)), (M.NATURAL, True))

    def test_a_regression_is_found_although_the_controls_vary(self):
        self.assertEqual(self.cls(both(TIME, 35.0, 114.0, [3 * v for v in NOISY])), (M.PROVEN, False))
        # method 1 accepted the same difference, because its one control differed from the evaluated run
        entry = dict(next(s for s in SPECS if M.spec_of(TIME, [s])), family=classify.family_of_metric)
        old = classify.judge_entry(entry, TIME, (35.0, 114.0), {"control_families": {"scale.step_seconds"}})
        self.assertEqual(old[0], "run-to-run variation")

    def test_the_spread_that_grows_with_the_regression_does_not_hide_it(self):
        for factor in (3, 5, 20):
            self.assertFalse(self.cls(both(TIME, 35.0, 38.0 * factor, [v * factor for v in NOISY]))[1], factor)

    def test_one_control_that_differs_decides_nothing(self):
        self.assertFalse(self.cls(both(DISK, 269.3, 300.0, [300.0, 300.0, 300.0, 300.0, 301.0], runs(DISK, 0.0, 0.0, [0.0] * 5)))[1])

    def test_run_51392932321_would_not_depend_on_one_equal_control(self):
        side = both(DISK, 269.8, 269.3, [269.3, 268.8, 269.9, 269.5, 269.2], runs(DISK, 0.0, 0.0, [0.0] * 5))
        self.assertEqual(self.cls(side), (M.NATURAL, True))

    def test_a_regression_of_one_side_only_blocks(self):
        ok = runs(TIME, 35.0, 38.0, NOISY)
        for side in M.SIDES:
            sides = {s: ok for s in M.SIDES} | {side: runs(TIME, 35.0, 380.0, [10 * v for v in NOISY])}
            self.assertEqual(self.cls(sides), (M.ADVERSE, False))

    def test_a_small_separation_is_inconclusive_and_never_natural(self):
        self.assertEqual(self.cls(both(TIME, 29.0, 38.0, NOISY)), (M.INCONCLUSIVE, True))

    def test_a_change_repeated_on_both_sides_is_measurable(self):
        self.assertEqual(self.cls(both(TIME, 22.0, 38.0, NOISY)), (M.ADVERSE, False))

    def test_direction(self):
        free = [13000.0, 13100.0, 13050.0, 13020.0, 13080.0]
        self.assertEqual(self.cls(both(FREE, 15000.0, 13040.0, free))[0], M.PROVEN)  # less free memory is worse
        self.assertEqual(self.cls(both(FREE, 11000.0, 13040.0, free)), (M.FAVOURABLE, True))
        self.assertEqual(self.cls(both(TIME, 120.0, 38.0, NOISY)), (M.FAVOURABLE, True))

    def test_one_lucky_or_unlucky_evaluated_run_is_not_the_version(self):
        self.assertEqual(self.cls(both(TIME, 35.0, 200.0, NOISY)), (M.NATURAL, True))
        self.assertEqual(M.evaluate(both(TIME, 35.0, 200.0, NOISY), SPECS)["items"][0]["sides"]["adapted"]["head_outside_controls"] > 3, True)

    def test_from_zero_to_something(self):
        self.assertFalse(self.cls(both(TIME, 0.0, 38.0, NOISY))[1])

    def test_identical_values(self):
        self.assertEqual(self.cls(both(TIME, 35.0, 35.0, [35.0] * 5)), (M.NATURAL, True))
        self.assertFalse(self.cls(both(TIME, 35.0, 36.0, [36.0] * 5))[1])

    def test_controls_without_spread_and_one_rounding_unit(self):
        self.assertEqual(self.cls(both(TIME, 0.01, 0.02, [0.02] * 5)), (M.INCONCLUSIVE, True))  # twice, but one unit
        self.assertFalse(self.cls(both(TIME, 0.01, 0.03, [0.03] * 5))[1])
        self.assertEqual(self.cls(both(DISK, 269.2, 269.3, [269.3] * 5)), (M.INCONCLUSIVE, True))
        self.assertFalse(self.cls(both(DISK, 269.0, 269.3, [269.3] * 5))[1])

    def test_order_of_the_classes(self):
        strong = {"gap": 9.0, "separation": 9.0}
        self.assertEqual(M.judge({"reference": strong, "adapted": strong}), M.PROVEN)  # before "measurable change"
        self.assertEqual(M.judge({"reference": strong, "adapted": {"gap": -9.0, "separation": 9.0}}), M.ADVERSE)  # worse before better
        self.assertEqual(M.judge({"reference": strong, "adapted": None}), M.ADVERSE)
        self.assertEqual(M.judge({"reference": None, "adapted": None}), M.MISSING)


class EvidenceTest(unittest.TestCase):
    def test_five_controls_on_both_sides(self):
        self.assertFalse(M.evaluate(both(TIME, 35.0, 38.0, NOISY[:4]), SPECS)["passed"])
        self.assertFalse(M.evaluate({"reference": runs(TIME, 35.0, 38.0, NOISY)}, SPECS)["passed"])
        self.assertFalse(M.evaluate({s: [{} for _ in range(7)] for s in M.SIDES}, SPECS)["passed"])

    def test_a_missing_or_impossible_value_blocks(self):
        for bad in (None, -1.0, float("nan"), float("inf")):
            for at in range(7):
                v = [35.0, 38.0, *NOISY]
                v[at] = bad
                r = M.evaluate(both(TIME, v[0], v[1], v[2:]), SPECS)
                self.assertEqual((r["items"][0]["class"], r["passed"]), (M.MISSING, False), (bad, at))

    def test_only_a_short_step_may_lack_a_container_reading(self):
        step = ("scale", "step_seconds", "pbm_load")
        for seconds, passed in ((0.5, True), (30.0, False)):
            side = [{CPU: 5.0, step: seconds} for _ in range(7)]
            side[1] = {step: seconds}
            self.assertEqual(M.evaluate({s: side for s in M.SIDES}, SPECS)["passed"], passed)

    def test_a_polled_reading_needs_a_change_larger_than_its_own_jumps(self):
        key, step = ("scale", "container_peak_mem_mb", "lakehouse-catalog:dbt_incremental"), ("scale", "step_seconds", "dbt_incremental")
        for factor, passed in ((1, True), (3, False)):  # 31.4 and 46 MB were both read on one version
            side = [{key: v * (factor if i else 1), step: 8.0} for i, v in enumerate((31.4, 46.1, 46.3, 46.7, 47.1, 46.6, 46.5))]
            r = M.evaluate({"reference": side, "adapted": [{step: 8.0}] * 7}, SPECS)
            self.assertEqual(r["passed"], passed)
            self.assertIn(r["items"][0]["class"], (M.INCONCLUSIVE, M.ADVERSE))

    def test_other_metrics_are_not_judged_here(self):
        for key in (("scale", "disk_mb", "lakehouse_catalog"), ("scale", "parquet_files", ""), ("linkage", "match_recall", "splink"),
                    ("scale", "candidate_pairs", "link")):
            self.assertIsNone(M.spec_of(key, SPECS), key)


class AcceptedChangeTest(unittest.TestCase):
    """D-114: a limit per operation and side, not a waiver."""

    V: ClassVar = {"base": "v3.9.0", "head": "v3.10.0"}
    KEY = ("scale", "step_peak_rss_mb", "dbt_build")
    UP: ClassVar = (2300.0, 2900.0, [2750.0, 2850.0, 2950.0, 2800.0, 2900.0])
    FLAT: ClassVar = (2850.0, 2900.0, [2750.0, 2850.0, 2950.0, 2800.0, 2900.0])
    ENTRIES: ClassVar = [e for e in EXPLAINED["accepted_changes"] if e["item"].endswith("dbt_build")]

    def item(self, reference, adapted=None, key=None, entries=None, versions=None):
        key = key or self.KEY
        r = M.evaluate({"reference": runs(key, *reference), "adapted": runs(key, *(adapted or reference))}, SPECS,
                       self.ENTRIES if entries is None else entries, versions or self.V)
        return r["items"][0], r["passed"]

    def test_within_the_bound_it_is_an_accepted_change(self):
        i, passed = self.item(self.UP)
        self.assertEqual((i["class"], passed), (M.ACCEPTED, True))
        self.assertIn(i["measured_class"], (M.PROVEN, M.ADVERSE))
        self.assertFalse(self.item(self.UP, entries=[])[1])

    def test_it_is_never_natural_even_if_this_run_shows_no_change(self):
        i, passed = self.item(self.FLAT)
        self.assertEqual((i["class"], i["measured_class"], passed), (M.ACCEPTED, M.NATURAL, True))

    def test_one_run_over_the_bound_blocks_whatever_the_class(self):
        for at in range(6):
            v = [2900.0, *self.FLAT[2]]
            v[at] = 2850.0 * 1.5 + 1
            i, passed = self.item((2850.0, v[0], v[1:]))
            self.assertEqual((i["class"], passed), (M.OVER, False), at)

    def test_a_better_side_does_not_make_up_for_the_other(self):
        over = (1900.0, 2900.0, [2750.0, 2850.0, 2950.0, 2800.0, 2900.0])
        better = (5000.0, 2900.0, [2750.0, 2850.0, 2950.0, 2800.0, 2900.0])
        self.assertEqual(self.item(over, better)[0]["class"], M.OVER)
        self.assertEqual(self.item(better, over)[0]["class"], M.OVER)

    def test_missing_evidence_blocks(self):
        nothing = (None, None, [None] * 5)
        for r, a in ((self.UP, nothing), (nothing, self.UP), ((2300.0, None, self.UP[2]), self.UP)):
            self.assertEqual((self.item(r, a)[0]["class"], self.item(r, a)[1]), (M.MISSING, False))
        other = both(TIME, 35.0, 38.0, NOISY)
        self.assertFalse(M.evaluate(other, SPECS, self.ENTRIES, self.V)["passed"])  # the operation is not there at all

    def test_no_other_operation_metric_or_version(self):
        for key in (("scale", "step_peak_rss_mb", "dbt_incremental"), ("scale", "step_peak_rss_mb", "dbt_build2")):
            r = M.evaluate(both(key, *self.UP), SPECS, self.ENTRIES, self.V)
            self.assertIn(r["items"][0]["class"], (M.PROVEN, M.ADVERSE))
        for v in ({"base": "v3.9.0", "head": "v3.11.0"}, {"base": "v3.7.0", "head": "v3.10.0"}):
            self.assertFalse(self.item(self.UP, versions=v)[1])

    def test_exactly_the_two_approved_operations_are_registered(self):
        self.assertEqual([(e["item"], e["versions"], e["max_ratio"], e["decision"]) for e in EXPLAINED["accepted_changes"]],
                         [(f"scale / step_peak_rss_mb / {o}", self.V, 1.5, "D-114") for o in ("dbt_build", "dbt_rebuild")])


class LimitsTest(unittest.TestCase):
    def problems(self, steps, r22):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            if steps is not None:
                (d / "steps.json").write_text(json.dumps({"steps": steps}))
            if r22 is not None:
                (d / "memory.json").write_text(json.dumps({"r22": r22}))
            return M.limits({"reference": [d]})

    def test_operational_limits(self):
        ok, good = [{"step": "scale", "exit": 0}, {"step": "scale-check", "exit": 0}], {"peak_over_trigger": False}
        self.assertEqual(self.problems(ok, good), [])
        for steps, r22 in (([{"step": "scale", "exit": -9}], good), ([{"step": "scale", "exit": 137}], good), ([], good), (None, good),
                           (ok, None), (ok, {}), (ok, {"peak_over_trigger": True}), (ok, {"peak_over_trigger": None})):
            self.assertTrue(self.problems(steps, r22), (steps, r22))


class PreservedRunsTest(unittest.TestCase):
    """The rule on 36 preserved runs of v3.10.0: seven of them per side play one regression."""

    def setUp(self):
        self.pool, self.rng = M.load_pool(POOL), random.Random(5)

    def test_chance_is_seldom_called_a_regression(self):
        found = [M.evaluate(M.draw(self.pool, self.rng, "v3.10.0"), SPECS) for _ in range(150)]
        self.assertLess(sum(not r["passed"] for r in found) / 150, 0.25)
        self.assertLess(sum(any(i["class"] == M.PROVEN for i in r["items"]) for r in found) / 150, 0.06)

    def test_injected_regressions_are_found(self):
        for match, factor, least in ((r"^scale / step_seconds / dbt_build$", 3, 0.95), (r"^scale / total_seconds", 3, 0.95),
                                     (r"^scale / step_peak_rss_mb / dbt_build$", 1.5, 0.95),
                                     (r"^scale / step_min_available_mb / dbt_build$", 1.1, 0.95),
                                     (r"^scale / disk_mb / lakehouse_parquet$", 1.03, 0.95)):
            hit = 0
            for _ in range(60):
                r = M.evaluate(M.worsen(M.draw(self.pool, self.rng, "v3.10.0"), match, factor, SPECS), SPECS)
                hit += any(M.re.search(match, b) for b in r["blocking"])
            self.assertGreaterEqual(hit / 60, least, match)

    def test_the_memory_of_dbt_in_v3_10_0_is_not_called_natural(self):
        """Measured before the rule was used: method 1 had called it run-to-run variation."""
        worst = 0
        for _ in range(60):
            new = M.draw(self.pool, self.rng, "v3.10.0")
            old = M.draw(self.pool, self.rng, "v3.9.0")
            r = M.evaluate({s: [old[s][0], *new[s][1:]] for s in M.SIDES}, SPECS)
            worst += any("step_peak_rss_mb / dbt_" in b for b in r["blocking"])
        self.assertGreater(worst / 60, 0.7)


class ClassifierTest(unittest.TestCase):
    def verdict(self, kind, measured, key=TIME, **entry):
        e = {"kind": kind, "cause": "c", "family": classify.family_of_metric, **entry}
        return classify.judge_entry(e, key, (1.0, 2.0), {"control_families": {classify.family_of_metric(key)}, "metric_net": 0,
                                                         "eob": {}, "measurements": measured})[0]

    def test_method_2_takes_the_class_and_never_the_single_control(self):
        name = " / ".join(TIME)
        for cls, want in ((M.PROVEN, "regression"), (M.ADVERSE, "unexplained"), (M.MISSING, "unexplained"),
                          (M.NATURAL, M.NATURAL), (M.INCONCLUSIVE, M.INCONCLUSIVE), (M.ACCEPTED, M.ACCEPTED), (M.OVER, "regression")):
            self.assertEqual(self.verdict("measurement", {name: cls}), want)
        self.assertEqual(self.verdict("measurement", {}), "unexplained")

    def test_a_measurement_class_never_excuses_data_counts_or_quality(self):
        measured = {" / ".join(TIME): M.NATURAL}
        self.assertEqual(self.verdict("metric_count", measured), "regression")
        self.assertEqual(self.verdict("eob_net", measured), "regression")
        self.assertEqual(self.verdict("exact_values", measured, base="a", head="b"), "regression")
        self.assertEqual(classify.judge_entry(None, TIME, (1, 2), {"measurements": measured})[0], "unexplained")

    def test_method_1_is_unchanged(self):
        self.assertEqual(self.verdict("measurement", None), "run-to-run variation")

    def test_the_result_never_hides_an_accepted_change(self):
        r = {"passed": True, "method": 2, "accepted_changes": ["x"]}
        self.assertIn("ACCEPTED CHANGES", classify.result(r))
        self.assertNotIn("PERFORMANCE", classify.result(r | {"accepted_changes": []}))
        self.assertEqual(classify.result({"passed": True, "method": 1}), "NO REGRESSION")
        self.assertEqual(classify.result(r | {"passed": False}), "NOT SHOWN FREE OF REGRESSION")

    def test_every_measurement_says_its_unit_and_direction(self):
        for s in SPECS:
            self.assertGreater(s["unit"], 0)
            self.assertIn(s["worse"], ("higher", "lower"))


class ConditionsTest(unittest.TestCase):
    def dirs(self, root, change=None):
        lock, out = json.loads((ROOT / "upstream.lock").read_text()), {}
        for side in M.SIDES:
            out[side] = []
            for i, p in enumerate(["base", "head", *["control"] * 5]):
                d = Path(root) / f"{side}-{i}"
                d.mkdir()
                pin = lock["previous_pins"][0] if p == "base" else lock["pinned"]
                c = {f: "same" for f in conditions.SAME} | {"side": side, "pipeline": p, "machine": d.name, "cpu_model": "x",
                                                            "upstream": {"version": pin["version"], "commit": pin["commit"]}}
                if change and d.name == "reference-4":
                    c.update(change)
                (d / "conditions.json").write_text(json.dumps(c))
                out[side].append(d)
        return out

    def problems(self, change=None):
        with tempfile.TemporaryDirectory() as t:
            return conditions.check(self.dirs(t, change))

    def test_independent_runs_with_equal_conditions(self):
        self.assertEqual(self.problems()["problems"], [])

    def test_what_makes_a_run_no_control(self):
        for change in ({"machine": "reference-3"}, {"machine": None}, {"commit": "other"}, {"locks": "other"}, {"cpus": 2}, {"inputs_key": ""},
                       {"attempt": "2"}, {"pipeline": "head"}, {"side": "adapted"}, {"upstream": {"commit": "v3.9.0"}}):
            self.assertTrue(self.problems(change)["problems"], change)

    def test_another_processor_is_reported_not_hidden(self):
        r = self.problems({"cpu_model": "y"})
        self.assertEqual((r["problems"], r["warnings"]), ([], ["cpu_model: x, y"]))

    def test_no_record_no_control(self):
        with tempfile.TemporaryDirectory() as t:
            d = self.dirs(t)
            (d["adapted"][3] / "conditions.json").unlink()
            self.assertTrue(conditions.check(d)["problems"])

    def test_the_machine_is_kept_only_as_a_hash(self):
        c = conditions.collect("reference", "control", "2", "k")
        self.assertRegex(c["machine"] or "0" * 16, r"^[0-9a-f]{16}$")
        self.assertNotIn("hostname", json.dumps(c))


class WorkflowTest(unittest.TestCase):
    def test_five_judging_controls_on_each_side(self):
        text = (ROOT / ".github/workflows/regression.yml").read_text()
        if "--method 2" not in text:
            self.skipTest("the workflow change is not pushed yet")
        for side in M.SIDES:
            for rep in range(1, 6):
                self.assertIn(f"{{side: {side}, pipeline: control, rep: {rep}}}", text)
        self.assertIn("tools/regression/conditions.py", text)
        self.assertEqual(text.count("--method 2 --measurements report-measurements/measurements.json"), 2)
        self.assertIn("|| status=1", text)
        self.assertEqual(text.count("contents: read"), 1)
        self.assertNotRegex(text, r"id-token|\{\{[^}]*secrets\.|: write")


if __name__ == "__main__":
    unittest.main()
