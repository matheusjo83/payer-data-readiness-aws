"""Cross-version regression tools (0.5-05, D-48): the overlay and the classes E, T, Q, R."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


O = load("reg_overlay", ROOT / "tools" / "regression" / "overlay.py")
K = load("reg_classify", ROOT / "tools" / "regression" / "classify.py")

try:
    import duckdb  # noqa: F401
    HAVE_DUCKDB = True
except ImportError:
    HAVE_DUCKDB = False

VERSIONS = {"base": "v3.5.0", "head": "v3.6.0", "control": "v3.6.0", "head_other": "v3.6.0"}
PUB = json.loads((ROOT / "tools" / "regression" / "published.json").read_text())["figures"]


def tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


class OverlayTest(unittest.TestCase):
    def test_upstream_recipe(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            common = {"docker-compose.yml": "", "requirements.txt": "", "scripts/generate_pbm_feed.py": "",
                      "scripts/cdc_reconcile.py": "", "fhir/x": "", "ingestion/x.py": ""}
            base = tree(t / "base", {**{k: f"base {k}" for k in common},
                                     "dbt/models/old.sql": "base", "legacy_db/seed/simulate_changes.py": "base sim",
                                     "legacy_db/seed/generate_legacy_data.py": "base gen"})
            subprocess.run(["git", "init", "-q", str(base)], check=True)
            subprocess.run(["git", "-C", str(base), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(base), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                            "commit", "-q", "-m", "base"], check=True)
            sha = subprocess.run(["git", "-C", str(base), "rev-parse", "HEAD"], capture_output=True,
                                 text=True).stdout.strip()
            harness = tree(t / "harness", {**{k: f"head {k}" for k in common}, "Makefile": "head",
                                           "scripts/scale_benchmark.py": "head bench",
                                           "dbt/models/new_only.sql": "head",
                                           "legacy_db/seed/simulate_changes.py": "head sim",
                                           "legacy_db/seed/name_scenarios.py": "head names"})
            lock = {"pinned": {"tag": "v3.6.0", "commit": "h" * 40},
                    "previous_pins": [{"tag": "v3.5.0", "commit": sha}]}
            rec = O.overlay(base, harness, t / "out", lock)
            out = t / "out"
            self.assertEqual((out / "Makefile").read_text(), "head")                    # harness kept
            self.assertEqual((out / "scripts/scale_benchmark.py").read_text(), "head bench")
            self.assertEqual((out / "requirements.txt").read_text(), "base requirements.txt")
            self.assertTrue((out / "dbt/models/old.sql").is_file())
            self.assertFalse((out / "dbt/models/new_only.sql").exists())                # not laid over
            self.assertEqual((out / "legacy_db/seed/generate_legacy_data.py").read_text(), "base gen")
            self.assertEqual((out / "legacy_db/seed/simulate_changes.py").read_text(), "head sim")  # same batch
            self.assertEqual((out / "legacy_db/seed/name_scenarios.py").read_text(), "head names")
            self.assertEqual((out / "UPSTREAM").read_text().split(), ["v3.5.0", sha])
            self.assertEqual(rec["env"], {"DQ_COMMIT": "h" * 40, "EVIDENCE_PIPELINE_COMMIT": sha, "DQ_RELEASE": "v3.5.0"})
            # another commit than the lock's previous pin is refused
            lock["previous_pins"][0]["commit"] = "0" * 40
            with self.assertRaises(SystemExit):
                O.overlay(base, harness, t / "out2", lock)


class ClassesTest(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(K.klass("member_xref"), "E")
        self.assertEqual(K.klass("fhir_patient"), "E")
        self.assertEqual(K.klass("identity_eval_metrics"), "E")
        self.assertEqual(K.klass("terminology_code_check"), "T")
        self.assertEqual(K.klass("vd_legacy__eob_summary"), "T")
        self.assertEqual(K.klass("vd_legacy__patient_demographics"), "E")  # depends on identity
        self.assertEqual(K.klass("quality_history"), "Q")
        self.assertEqual(K.klass("fct_claims"), "R")
        self.assertEqual(K.relation("bronze._quality_metrics"), "_quality_metrics")


def write_side(base: Path, name: str, version: str, *, fct="(1, 'a')", ident=None, exact="x", queue=None):
    import duckdb
    d = base / name
    (d / "reports" / "data").mkdir(parents=True)
    (d / "gold").mkdir()
    con = duckdb.connect()
    con.execute(f"COPY (SELECT * FROM (VALUES {fct}) t(id, v)) TO '{d / 'gold' / 'fct_claims.parquet'}'")
    f = dict(PUB[version], **(ident or {}))
    q = f["linkage_review_queue"] if queue is None else queue
    con.execute(f"COPY (SELECT 'splink' AS method, 'all' AS scope, {f['linkage_recall']} AS recall, "
                f"{f['linkage_wrong_links']} AS linked_wrong, {q} AS in_review) "
                f"TO '{d / 'gold' / 'identity_match_quality.parquet'}'")
    con.execute(f"COPY (SELECT 'splink' AS method, {f['dedupe_recall']} AS recall, {f['dedupe_precision']} AS precision) "
                f"TO '{d / 'gold' / 'identity_dedupe_quality.parquet'}'")
    (d / "fingerprint.json").write_text(json.dumps({"digest": "d", "exact": {"upstream dataset.fingerprint": exact}}))
    (d / "steps.json").write_text(json.dumps({"steps": [{"step": "scale", "exit": 0}]}))
    (d / "counts.json").write_text(json.dumps({"gold.fct_claims": 1}))
    (d / "reports" / "data" / "dbt_run_results.json").write_text(json.dumps({"results": []}))
    return d


@unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
class ClassifyTest(unittest.TestCase):

    def run_classify(self, **kw):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            base = write_side(t, "base", "v3.5.0", **kw.get("base", {}))
            head = write_side(t, "head", "v3.6.0", **kw.get("head", {}))
            ctl = write_side(t, "control", "v3.6.0", **kw.get("control", {}))
            other = write_side(t, "other", "v3.6.0", **kw.get("other", {}))
            return K.classify(base, head, ctl, other, "reference", VERSIONS)

    def test_same_data_same_results_passes(self):
        r = self.run_classify()
        self.assertTrue(r["passed"], json.dumps(r, indent=1, default=str))
        self.assertTrue(all(f["status"] == "reproduced" for f in r["identity_figures"]))
        # identity relations differ between versions by design: expected, not a regression
        self.assertTrue(all(i["verdict"] == "expected" for i in r["items"] if i["class"] == "E"))

    def test_other_data_stops_the_comparison(self):
        r = self.run_classify(base={"exact": "y"})
        self.assertFalse(r["same_data"])
        self.assertFalse(r["passed"])

    def test_r_difference_is_a_regression(self):
        r = self.run_classify(base={"fct": "(1, 'b')"})
        self.assertIn("fct_claims", r["regressions"])
        self.assertFalse(r["passed"])

    def test_r_difference_in_the_control_is_variation(self):
        r = self.run_classify(base={"fct": "(1, 'b')"}, control={"fct": "(1, 'c')"})
        self.assertTrue(r["passed"], r["regressions"])

    def test_published_figures_diverge_investigate(self):
        r = self.run_classify(head={"queue": 94})
        self.assertIn("head", r["investigate"])
        self.assertFalse(r["passed"])
        bad = next(f for f in r["identity_figures"] if f["run"] == "head")
        self.assertEqual(bad["differences"], {"linkage_review_queue": {"published": 93, "measured": 94}})

    def test_identity_differs_between_sides_is_a_regression(self):
        r = self.run_classify(other={"ident": {"linkage_recall": 0.9734}})
        e = next(i for i in r["items"] if i["item"] == "identity_match_quality")
        self.assertEqual(e["verdict"], "regression")
        self.assertFalse(r["passed"])


if __name__ == "__main__":
    unittest.main()
