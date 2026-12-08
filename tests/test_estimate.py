"""Unit tests of cost/estimate.py: the expression evaluator and the what-if overrides.

Run with `python -m unittest discover -s tests` from the repository root. Standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("estimate", ROOT / "cost" / "estimate.py")
estimate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(estimate)

MODEL = ROOT / "cost" / "cost-model.json"


class EvaluateTest(unittest.TestCase):
    def test_allowed_operators(self):
        p = {"a": 3, "b": 4}
        self.assertEqual(estimate.evaluate("a + b * 2", p), 11.0)
        self.assertEqual(estimate.evaluate("(a + b) / 2 - 1", p), 2.5)
        self.assertEqual(estimate.evaluate("-a + +b", p), 1.0)
        self.assertEqual(estimate.evaluate("1.5e1", p), 15.0)

    def test_unknown_name_refused(self):
        with self.assertRaises(KeyError):
            estimate.evaluate("a * missing", {"a": 1})

    def test_anything_else_refused(self):
        for expr in ("a ** 2", "a % 2", "a // 2", "abs(a)", "__import__('os')", "a.real",
                     "[a]", "a if a else 1", "'x'", "True", "a < 2", "lambda: 1"):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                estimate.evaluate(expr, {"a": 1})

    def test_syntax_error(self):
        with self.assertRaises(SyntaxError):
            estimate.evaluate("a +", {"a": 1})


class OverrideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = json.loads(MODEL.read_text())
        cls.baseline = estimate.run(MODEL)

    def test_parse(self):
        self.assertEqual(estimate.parse_override("M2-continuous-api.hapi_tasks=4"),
                         ("M2-continuous-api", "hapi_tasks", "4"))
        self.assertEqual(estimate.parse_override(" C2-benchmark.infra_hours = infra_hours*2 "),
                         ("C2-benchmark", "infra_hours", "infra_hours*2"))
        for bad in ("hapi_tasks=4", "M2.hapi_tasks", "M2.=4", ".x=4", "M2.x="):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                estimate.parse_override(bad)

    def test_changes_only_the_named_parameter(self):
        new, rec = estimate.apply_overrides(self.model, ["M2-continuous-api.hapi_tasks=4"])
        self.assertEqual(rec, [{"scenario": "M2-continuous-api", "param": "hapi_tasks", "expr": "4",
                                "from": self._param("M2-continuous-api", "hapi_tasks"), "to": 4.0}])
        for group in estimate.SCENARIO_GROUPS:
            for old_s, new_s in zip(self.model[group], new[group]):
                for k, v in old_s.get("params", {}).items():
                    if (old_s["id"], k) != ("M2-continuous-api", "hapi_tasks"):
                        self.assertEqual(new_s["params"][k], v, (old_s["id"], k))
        self.assertEqual(new["guardrails"], self.model["guardrails"])
        self.assertNotEqual(self._param("M2-continuous-api", "hapi_tasks"), 4,
                            "pick an override value different from the committed one")

    def test_input_model_not_mutated(self):
        before = json.dumps(self.model, sort_keys=True)
        estimate.apply_overrides(self.model, ["C2-benchmark.infra_hours=1"])
        self.assertEqual(json.dumps(self.model, sort_keys=True), before)

    def test_expression_over_committed_params(self):
        hours = self._param("C2-benchmark", "infra_hours")
        _, rec = estimate.apply_overrides(self.model, ["C2-benchmark.infra_hours=infra_hours*1.5"])
        self.assertAlmostEqual(rec[0]["to"], hours * 1.5)

    def test_guardrails_overridable(self):
        new, _ = estimate.apply_overrides(self.model, ["G0-guardrails.log_gb=2"])
        self.assertEqual(new["guardrails"]["params"]["log_gb"], 2.0)

    def test_refusals(self):
        cases = [
            ("X-unknown.infra_hours=1", KeyError),
            ("C2-benchmark.no_such_param=1", KeyError),
            ("C2-benchmark.infra_hours=hapi_tasks", KeyError),  # other scenario's name
            ("C2-benchmark.infra_hours=-1", ValueError),
            ("C2-benchmark.infra_hours=1/0", ZeroDivisionError),
            ("C2-benchmark.infra_hours=infra_hours**2", ValueError),
        ]
        for text, exc in cases:
            with self.subTest(text=text), self.assertRaises(exc):
                estimate.apply_overrides(self.model, [text])
        with self.assertRaises(ValueError):
            estimate.apply_overrides(self.model, ["C2-benchmark.infra_hours=1", "C2-benchmark.infra_hours=2"])

    def test_run_records_and_reprices(self):
        est = estimate.run(MODEL, ["M2-continuous-api.hapi_tasks=4"])
        self.assertEqual(est["overrides"][0]["to"], 4.0)
        m2 = {m["id"]: m for m in est["monthly_projections"]}["M2-continuous-api"]
        m2_base = {m["id"]: m for m in self.baseline["monthly_projections"]}["M2-continuous-api"]
        self.assertNotEqual(m2["subtotal_usd"], m2_base["subtotal_usd"])
        self.assertEqual(est["campaigns"], self.baseline["campaigns"])
        self.assertIn("What-if run", estimate.overrides_markdown(est))

    def test_baseline_has_no_overrides_and_matches_committed_estimate(self):
        self.assertNotIn("overrides", self.baseline)
        committed = (ROOT / "cost" / "estimate.json").read_text()
        self.assertEqual(json.dumps(self.baseline, indent=2) + "\n", committed)

    def _param(self, sid, name):
        for group in estimate.SCENARIO_GROUPS:
            for s in self.model[group]:
                if s["id"] == sid:
                    return s["params"][name]
        raise KeyError(sid)


class CliTest(unittest.TestCase):
    def _run(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "cost" / "estimate.py"), *args],
                              capture_output=True, text=True)

    def test_refuses_to_overwrite_committed_estimate(self):
        r = self._run("--set", "M2-continuous-api.hapi_tasks=4", "--json", str(ROOT / "cost" / "estimate.json"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("refusing", r.stderr)

    def test_bad_override_is_a_clean_error(self):
        r = self._run("--set", "C2-benchmark.nope=1")
        self.assertEqual(r.returncode, 2)
        self.assertIn("error:", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_profile_priced_by_its_scenario(self):
        r = self._run("--profile", "benchmark")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("C2-benchmark", r.stdout)
        committed = json.loads((ROOT / "cost" / "estimate.json").read_text())
        c2 = next(c for c in committed["campaigns"] if c["id"] == "C2-benchmark")
        self.assertIn(f"**{c2['total_with_contingency_usd']:.2f}**", r.stdout)

    def test_local_profile_has_no_cost(self):
        r = self._run("--profile", "local")
        self.assertEqual(r.returncode, 0)
        self.assertIn("no cost", r.stdout)

    def test_unknown_profile(self):
        r = self._run("--profile", "prod")
        self.assertEqual(r.returncode, 2)

    def test_what_if_json_written_elsewhere(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "whatif.json"
            r = self._run("--set", "M2-continuous-api.hapi_tasks=4", "--json", str(out))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("What-if run", r.stdout)
            self.assertEqual(json.loads(out.read_text())["overrides"][0]["param"], "hapi_tasks")


if __name__ == "__main__":
    unittest.main()
