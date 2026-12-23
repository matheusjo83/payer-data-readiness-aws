"""Derived EEF reports (tools/eef_report): what they may and may not say. Offline, committed facts."""

import copy
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from eef.providers.aws import platform
from tools.eef_report import __main__ as cli
from tools.eef_report import cec, consistency, extract, figures, page, svg
from tools.evidence import workload_facts

ROOT = Path(__file__).resolve().parents[1]
FACTS = ROOT / "docs/evidence/v0.8.0/eef-editorial/facts"


def facts(rc: int) -> dict:
    return json.loads((FACTS / f"v0.8.0-rc.{rc}.json").read_text())


class LayoutTest(unittest.TestCase):
    def test_text_outside_the_canvas_or_over_other_text_is_refused(self):
        fig = svg.Fig("t", "s", "measured")
        with self.assertRaises(svg.LayoutError):
            fig.text(svg.W - 10, 200, "a label that does not fit")
        fig.text(100, 200, "first label")
        with self.assertRaises(svg.LayoutError):
            fig.text(105, 203, "second label")

    def test_ticks_are_round_and_cover_the_maximum(self):
        for vmax in (0.004, 0.41, 3, 30.6, 173, 4382, 244809):
            t = svg.nice_ticks(vmax)
            self.assertGreaterEqual(t[-1], vmax)
            self.assertLessEqual(len(t), 7)


class WorkloadFactsTest(unittest.TestCase):
    LINES = tuple(json.dumps({"time": "t", "step": s, "stream": "stdout", "message": m}) for s, m in (
        ("synthea", "Population: 500"), ("synthea", "Seed: 42"), ("synthea", "Location: Austin, Texas"),
        ("synthea", "1 -- Jane Synthetic (30 y/o F) Austin, Texas"),
        ("load-fhir", "\x1b[32m[success] synthea.Patient -> bronze.synthea_patient (556 rows, 0.4s)\x1b[0m"),
        ("dbt-build", "12:00:00  Running with dbt=1.12.5")))

    def test_only_allowlisted_values_are_kept(self):
        got = workload_facts.parse(self.LINES)
        self.assertEqual(workload_facts.generator(got), {"population_requested": 500, "seed": 42, "location": "Austin, Texas"})
        self.assertEqual(workload_facts.fhir_by_type(got), {"Patient": 556})
        self.assertEqual(got["facts"]["dbt.version"], "1.12.5")
        self.assertNotIn("Jane", json.dumps(got))

    def test_absent_lines_give_absent_facts(self):
        self.assertEqual(workload_facts.parse(["nothing here"]), {"facts": {}, "loaded": [], "dbt_warnings": [], "dbt_coverage": []})


class ExtractTest(unittest.TestCase):
    def test_a_file_that_differs_from_its_checksum_stops_the_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "pkg"
            d.mkdir()
            (d / "a.json").write_text("{}")
            (d / "SHA256SUMS").write_text(f"{'0' * 64}  a.json\n")
            with self.assertRaises(extract.ChecksumMismatch):
                extract.Sources(Path(tmp)).read("pkg/a.json")
            (d / "SHA256SUMS").write_text(f"{extract.sha256(d / 'a.json')}  a.json\n")
            src = extract.Sources(Path(tmp))
            src.read("pkg/a.json")
            self.assertEqual(src.rows["pkg/a.json"]["check"], "verified against pkg/SHA256SUMS")


class ReportTest(unittest.TestCase):
    def test_committed_reports_are_what_the_generator_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli.main(["report", "--facts", str(FACTS), "--out", tmp])
            cli.main(["fixture", "--out", f"{tmp}/fixture"])
            made = {p.relative_to(tmp).as_posix(): p.read_bytes() for p in Path(tmp).rglob("*") if p.is_file()}
            kept = {p.relative_to(FACTS.parent).as_posix(): p.read_bytes() for p in FACTS.parent.rglob("*")
                    if p.is_file() and FACTS not in p.parents and p.parent != FACTS.parent}
        self.assertEqual(sorted(made), sorted(kept))
        self.assertEqual([n for n in made if made[n] != kept[n]], [])

    def test_html_is_self_contained(self):
        for p in FACTS.parent.glob("*/report.html"):
            html = p.read_text()
            self.assertNotRegex(html, r"<script|<link|<img|@import|url\(", p)
            self.assertEqual([u for u in re.findall(r'(?:src|href)="([^"]+)"', html) if not u.startswith("#")], [], p)
            for target in re.findall(r'href="#([^"]+)"', html):
                self.assertIn(f'id="{target}"', html)
            self.assertIn("NOT SHOWN EQUIVALENT", html)

    def test_a_failed_run_shows_unknown_values_as_unavailable(self):
        f = facts(6)
        self.assertNotIn("fhir", [g.id for g in figures.run_figures(f, None)])
        html = page.report(f, figures.run_figures(f, None), None)
        self.assertIn("The value is not zero; it is unknown.", html)
        self.assertEqual(figures.recovered(f), {})

    def test_the_removal_of_rc4_is_not_shown_as_zero(self):
        g = figures.infrastructure(facts(4))
        self.assertEqual(g.table[-1][2:], [130, 130, "not recorded"])

    def test_rc7_values(self):
        f = facts(7)
        g = {x.id: x for x in figures.run_figures(f, None)}
        self.assertEqual(g["infrastructure"].table[-1][2:], [130, 130, 130])
        self.assertEqual(g["fhir"].table[-1], ["total", 609078])
        self.assertIn("<td>gold</td><td class=\"n\">46</td><td class=\"n\">100.0</td><td class=\"n\">100.0</td><td class=\"n\">396</td>", page.report(f, [], None))

    def test_the_fixture_has_only_simulated_figures(self):
        f = cli.fixture_facts()
        figs = figures.run_figures(f, None)
        self.assertTrue(figs)
        self.assertEqual({g.cls for g in figs}, {"simulated"})
        self.assertIn("SIMULATED", page.report(f, figs, None))


class ReviewTest(unittest.TestCase):
    """The owner's review of 2026-12-23: distinctions the reports must keep."""

    def test_every_format_says_the_same_and_a_difference_is_found(self):
        dirs = [p.parent for p in FACTS.parent.glob("*/report.html")]
        self.assertEqual(len(dirs), 8)
        for d in dirs:
            self.assertEqual(consistency.check(d), [], d.name)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(shutil.copytree(FACTS.parent / "v0.8.0-rc.7", f"{tmp}/r"))
            q = d / "tables/fhir.csv"
            q.write_text(q.read_text().replace("Observation,244809", "Observation,244808"))
            bad = " ".join(consistency.check(d))
            for part in ("differs from the CSV", "not in the figure", "FHIR counts differ", "MANIFEST"):
                self.assertIn(part, bad)

    def test_dbt_tests_are_apart_from_models_and_seeds(self):
        k = figures.dbt_kinds(facts(7))
        self.assertEqual((k["tests"], k["tests_passed"], k["built"]), (325, 319, 77))
        broken = facts(7)
        broken["workload"]["facts"]["dbt.models"] += 1  # the parts no longer add up: no split is claimed
        self.assertIsNone(figures.dbt_kinds(broken))

    def test_a_workload_that_started_is_not_one_never_reached(self):
        got = [figures.functional(facts(n)) for n in range(1, 8)]
        self.assertEqual(got, ["no: workload not reached"] * 3 + ["no: workload started, stopped at seed", "no: workload started, stopped at synthea",
                                                                  "no: workload started, stopped between steps", "yes"])

    def test_provisioned_and_not_provisioned_components(self):
        state = {a: b for col in figures.components(facts(7)) for a, b, _ in col}
        self.assertEqual((state["legacy-cdc-refresh"], state["scale-benchmark"], state["Task definitions: SMART flows"]), ("idle",) * 3)
        self.assertEqual(state["API and dashboard services"], "absent")
        self.assertEqual(figures.exercised(facts(7)), (10, 13))
        self.assertEqual({b for _, b, _ in figures.components(facts(3))[0]}, {"absent"})  # rc.3 created no state machine

    def test_elapsed_time_is_never_called_effort_and_samples_are_given(self):
        html = (FACTS.parent / "v0.8.0-rc.7/report.html").read_text()
        self.assertIn("Human effort was not measured.", html)
        self.assertIn("These are not hours worked.", html)
        self.assertRegex(html, r"last 10 runs before the redesign, [\d.]+ min in the \d+ runs")
        self.assertNotRegex(html, r"peak RSS, MB|16 GB")


class DerivedDocumentTest(unittest.TestCase):
    def test_every_derived_document_follows_the_contract_and_says_what_it_is(self):
        docs = sorted(FACTS.glob("*.cec.json"))
        self.assertEqual(len(docs), 7)
        for p in docs:
            doc = json.loads(p.read_text())
            self.assertEqual(platform.validate(doc), [], p.name)
            self.assertEqual(doc["experiment"]["collection_mode"], "retrospective")
            self.assertEqual(doc["application"]["version"], p.name.removesuffix(".cec.json"))

    def test_the_original_is_not_changed_and_required_indicators_stay(self):
        original = json.loads(next((ROOT / "docs/evidence/v0.8.0/campaigns/C1-smoke").glob("rc.7*/campaign-report/evidence/results/eef/cec.json")).read_text())
        before = copy.deepcopy(original)
        doc = cec.derive(original, facts(7))
        self.assertEqual(original, before)
        self.assertEqual(doc["platform"]["aws"]["gaps"], original["platform"]["aws"]["gaps"])
        changed = [a["name"] for a, b in zip(doc["platform"]["aws"]["indicators"], original["platform"]["aws"]["indicators"], strict=True) if a != b]
        self.assertEqual(sorted(changed), ["dataset.generator", "fhir.resources_by_type", "toolchain.dbt_version"])
        self.assertEqual(sum(v["value"]["value"] for v in doc["dataset"]["volume"] if v["key"].startswith("fhir.")), 609078)


if __name__ == "__main__":
    unittest.main()
