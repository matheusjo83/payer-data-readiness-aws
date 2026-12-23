"""Cross-version regression tools (0.5-05, D-48): the overlay and the classes E, T, Q, R."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


O = load("reg_overlay", ROOT / "tools" / "regression" / "overlay.py")
K = load("reg_classify", ROOT / "tools" / "regression" / "classify.py")
# The class E machinery is tested on the v3.5.0 -> v3.6.0 lineage (tag v0.5.0): the current pair,
# v3.9.0 -> v3.10.0, changed no identity model and leaves class E empty (D-64, D-68, D-110).
PAIR_V36_IDENTITY = {
    "fct_pbm_claims", "fhir_explanation_of_benefit", "fhir_explanation_of_benefit_basis", "fhir_patient",
    "fhir_view_parity", "identity_dedupe_quality", "identity_eval_metrics", "identity_match_quality",
    "identity_matches_deterministic", "identity_matches_splink", "identity_pbm_duplicates_splink", "identity_people",
    "identity_pr_curve", "identity_review_audit", "identity_review_queue", "member_xref", "pbm_duplicate_pairs",
    "pbm_persons", "terminology_code_check", "vd_legacy__eob_items", "vd_legacy__eob_summary",
    "vd_legacy__patient_demographics",
}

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


class BasePatchesTest(unittest.TestCase):
    """The base pipeline gets the patch its release was adapted with (D-110): patch 0001 has another form since
    v3.10.0, and the one of v3.9.0 is kept unchanged."""

    def test_previous_pin_uses_its_own_patch(self):
        lock = json.loads((ROOT / "upstream.lock").read_text())
        root = ROOT / "patches" / "upstream"
        now = O.patches_for(lock["pinned"]["tag"])
        self.assertEqual(now, sorted(root.glob("*.patch")))
        base = O.patches_for("v3.9.0")
        self.assertEqual([p.name for p in base], [p.name for p in now])
        self.assertEqual(base[0].parent, root / "previous" / "v3.9.0")
        self.assertEqual(base[1].parent, root)
        for d in (root / "previous").iterdir():  # every kept patch replaces a current one
            self.assertTrue({p.name for p in d.glob("*.patch")} <= {p.name for p in now}, d)


class ClassesTest(unittest.TestCase):
    @mock.patch.object(K, "IDENTITY", PAIR_V36_IDENTITY)
    def test_classes(self):
        self.assertEqual(K.klass("member_xref"), "E")
        self.assertEqual(K.klass("fhir_patient"), "E")
        self.assertEqual(K.klass("identity_eval_metrics"), "E")
        self.assertEqual(K.klass("terminology_code_check"), "T")
        self.assertEqual(K.klass("vd_legacy__eob_summary"), "T")
        self.assertEqual(K.klass("vd_legacy__patient_demographics"), "T")  # identity descendant, no same-input check
        self.assertEqual(K.klass("fhir_explanation_of_benefit"), "E")
        self.assertEqual(K.klass("quality_history"), "Q")
        self.assertEqual(K.klass("fct_claims"), "R")
        self.assertEqual(K.relation("bronze._quality_metrics"), "_quality_metrics")

    def test_lineage_is_dbts_and_has_the_relations_the_assessment_missed(self):
        lin = json.loads((ROOT / "tools" / "regression" / "lineage.json").read_text())
        lock = json.loads((ROOT / "upstream.lock").read_text())["pinned"]
        self.assertEqual(lin["upstream"]["commit"], lock["commit"])
        if lin["changed"]:
            self.assertTrue(lin["command"].startswith("dbt ls "))
            self.assertTrue(set(lin["changed"]) <= set(lin["descendants"]))
        else:
            # v3.10.0 against v3.9.0 (D-110), as v3.9.0 against v3.7.0 (D-68): no identity model changed, so class E is empty and an
            # identity relation that differs is a regression, not an expected difference.
            self.assertEqual(lin["descendants"], [])
            self.assertEqual(K.IDENTITY, set())
            self.assertEqual(K.klass("identity_people"), "R")
            self.assertEqual(K.klass("terminology_code_check"), "T")

    def test_explanations_are_well_formed(self):
        x = json.loads((ROOT / "tools" / "regression" / "explained.json").read_text())
        kinds = {"identity", "eob_net", "metric_count", "new", "removed", "release", "release_tag", "exact_values", "source_runs", "measurement", "dashboard_row", "storage_files", "storage_catalog", "pending"}
        for section in ("quality_metrics", "quality_runs", "checks"):
            for e in x[section]:
                self.assertIn(e["kind"], kinds, e)
                self.assertTrue(e["cause"].strip(), e)
                for f in ("area", "metric", "dimension", "column", "check"):
                    if f in e:
                        self.assertTrue(e[f].startswith("^") and e[f].endswith("$"), e)  # anchored


def write_slot_evidence(d: Path, *, consumed=5600, final=5600, loader=4000, capture="c1", probe=True, extra=None):
    """A run's slot gate evidence: probe samples, the loader's two sync observations, the capture."""
    def sample(t, lsn, confirmed):
        return {"local_time": f"2026-12-08T17:29:{t:06.3f}+00:00", "wal_lsn": "x", "wal_lsn_bytes": lsn,
                "slots": [] if confirmed is None else [{"slot_name": "s", "confirmed_flush_bytes": confirmed}],
                "pg_stat_wal": {"wal_records": 0, "wal_fpi": 0, "wal_bytes": 0, "stats_reset": "r"},
                "pg_stat_bgwriter": {"checkpoints_timed": 0, "checkpoints_req": 0, "buffers_checkpoint": 0,
                                     "buffers_clean": 0, "buffers_backend": 0, "stats_reset": "r"}}
    if probe:
        rows = [sample(2, 1500, None), sample(3, 1600, 1600), sample(9, 5600, 1600), sample(10, 5600, final)]
        (d / "wal_probe.jsonl").write_text("\n".join(json.dumps(x) for x in rows) + "\n")
    (d / "cdc_slot_status.json").write_text(json.dumps({"observations": [
        {"observed_at": "2026-12-08 14:29:03.5-03", "slot_name": "s", "action": "sync", "pending_bytes": 0},
        {"observed_at": "2026-12-08 14:29:09.5-03", "slot_name": "s", "action": "sync", "pending_bytes": loader}]}))
    cap = {"state": [] if consumed is None else [{"slot_name": "s", "snapshot_lsn": 1600, "last_commit_lsn": consumed}],
           "changes": {"legacy_prv_changes": {"rows": 2, "digest": capture}, **(extra or {})}}
    (d / "cdc_capture.json").write_text(json.dumps(cap))


def write_side(base: Path, name: str, version: str, *, fct="(1, 'a')", ident=None, exact="x", queue=None, slot=None,
               exact_extra=None):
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
    (d / "fingerprint.json").write_text(json.dumps({"digest": "d", "exact": {"upstream dataset.fingerprint": exact,
                                                                         **(exact_extra or {})}}))
    (d / "steps.json").write_text(json.dumps({"steps": [{"step": "scale", "exit": 0}]}))
    (d / "counts.json").write_text(json.dumps({"gold.fct_claims": 1}))
    (d / "reports" / "data" / "dbt_run_results.json").write_text(json.dumps({"results": []}))
    write_slot_evidence(d, **(slot or {}))
    return d


@unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
class ClassifyTest(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(K, "IDENTITY", PAIR_V36_IDENTITY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_classify(self, **kw):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            base = write_side(t, "base", "v3.5.0", **kw.get("base", {}))
            head = write_side(t, "head", "v3.6.0", **kw.get("head", {}))
            ctl = write_side(t, "control", "v3.6.0", **kw.get("control", {}))
            other = write_side(t, "other", "v3.6.0", **kw.get("other", {}))
            return K.classify(base, head, ctl, other, "reference", VERSIONS,
                              loader_tables=kw.get("loader_tables", ["prv"]))

    def test_same_data_same_results_passes(self):
        r = self.run_classify()
        self.assertTrue(r["passed"], json.dumps(r, indent=1, default=str))
        self.assertTrue(all(f["status"] == "reproduced" for f in r["identity_figures"]))
        # identity relations differ between versions by design: expected, not a regression
        self.assertTrue(all(i["verdict"] == "expected" for i in r["items"] if i["class"] == "E"))

    def slot_gate(self, **kw):
        r = self.run_classify(**kw)
        (g,) = [i for i in r["items"] if i["section"] == "slot gate"]
        return r, g

    def test_slot_gate_met_is_a_diagnostic(self):
        r, g = self.slot_gate()
        self.assertEqual(g["verdict"], "diagnostic")
        self.assertNotIn(g["item"], r["pending"])
        x = g["readings"][0]["positions"]
        self.assertEqual((x["slot start"], x["confirmed before"], x["consumed"], x["confirmed after"]),
                         (1600, 1600, 5600, 5600))

    def test_slot_gate_fails_without_evidence(self):
        for slot in ({"consumed": None}, {"probe": False}):
            r, g = self.slot_gate(control={"slot": slot})
            self.assertEqual(g["verdict"], "unexplained", slot)
            self.assertIn(g["item"], r["pending"])
            self.assertFalse(r["passed"])

    def test_slot_gate_confirmation_judged_on_the_consumed_position(self):
        # the server's WAL is at 5600 but sync 2 consumed up to 5500: confirming 5500 passes
        _, g = self.slot_gate(head={"slot": {"consumed": 5500, "final": 5500}})
        self.assertEqual(g["verdict"], "diagnostic")
        # confirmed short of what was consumed, or past it, fails
        for slot in ({"consumed": 5600, "final": 5500}, {"consumed": 5500, "final": 5600}):
            _, g = self.slot_gate(head={"slot": slot})
            self.assertEqual(g["verdict"], "unexplained", slot)

    def test_slot_gate_loader_and_probe_at_the_same_point(self):
        _, g = self.slot_gate(base={"slot": {"loader": 9000}})  # implies 10600, outside the probe's [5600, 5600]
        self.assertEqual(g["verdict"], "unexplained")

    def test_slot_gate_cdc_content_must_be_exact(self):
        _, g = self.slot_gate(control={"slot": {"capture": "c2"}})
        self.assertEqual((g["verdict"], g["cdc_exact"]["passed"]), ("unexplained", False))

    # --- a table the release adds (D-64: mbr_p2p_rvk, v3.7.0 item 9.2) -------------------------

    NEW_CDC: ClassVar[dict] = {"legacy_mbr_p2p_rvk_changes": {"rows": 0, "digest": "e"}}
    NEW_EXACT: ClassVar[dict] = {"legacy after change batch public.mbr_p2p_rvk": {"rows": 0, "digest": "e"}}

    # The declarations of a release that adds a table, as explained.json held them for v3.7.0 (tag
    # v0.6.0); the pinned comparison (v3.10.0 against v3.9.0, D-110) adds none, so the test brings its own.
    DECLARED: ClassVar[dict] = {
        "exact_new_in_head": {"^legacy after change batch public\\.mbr_p2p_rvk$": "a table the release adds"},
        "cdc_new_in_head": {"^legacy_mbr_p2p_rvk_changes$": "its change table"},
    }

    def release_adds_a_table(self, **over):
        head = {"slot": {"extra": self.NEW_CDC}, "exact_extra": self.NEW_EXACT}
        kw = {"head": head, "control": head, "other": head, "loader_tables": ["prv", "mbr_p2p_rvk"]}
        kw.update(over)
        with tempfile.TemporaryDirectory() as t:
            x = json.loads((ROOT / "tools" / "regression" / "explained.json").read_text())
            x.update(self.DECLARED)
            (Path(t) / "explained.json").write_text(json.dumps(x))
            (Path(t) / "published.json").write_text((ROOT / "tools" / "regression" / "published.json").read_text())
            with mock.patch.object(K, "HERE", Path(t)):
                return self.slot_gate(**kw)

    def test_a_table_the_release_adds_is_compared_without_it_on_the_base(self):
        r, g = self.release_adds_a_table()
        self.assertTrue(r["same_data"], r["data_differences"])
        self.assertEqual(g["verdict"], "diagnostic", g["explanation"])
        self.assertEqual(g["cdc_exact"]["new_in_head"], ["legacy_mbr_p2p_rvk_changes"])
        self.assertIn("legacy_mbr_p2p_rvk_changes", g["cdc_exact"]["tables"])

    def test_a_run_of_the_release_missing_a_loader_table_fails(self):
        _, g = self.release_adds_a_table(control={"exact_extra": self.NEW_EXACT})
        self.assertEqual(g["verdict"], "unexplained")
        self.assertIn("not captured", g["cdc_exact"]["detail"])

    def test_the_base_still_compared_exactly_on_the_other_tables(self):
        _, g = self.release_adds_a_table(base={"slot": {"capture": "c2"}})
        self.assertEqual(g["verdict"], "unexplained")
        self.assertIn("differs from head on base", g["cdc_exact"]["detail"])

    def test_an_undeclared_new_table_is_not_excused(self):
        undeclared = {"legacy_other_changes": {"rows": 0, "digest": "e"}}
        head = {"slot": {"extra": undeclared}}
        _, g = self.slot_gate(head=head, control=head, other=head, loader_tables=["prv", "other"])
        self.assertEqual(g["verdict"], "unexplained")
        r, _ = self.release_adds_a_table(head={"slot": {"extra": self.NEW_CDC},
                                               "exact_extra": {"legacy after change batch public.other": {}}})
        self.assertFalse(r["same_data"])

    def test_the_loader_table_list_is_evidence(self):
        with mock.patch.object(K, "cdc_tables", side_effect=OSError("no .upstream")):
            _, g = self.slot_gate(loader_tables=None)
        self.assertEqual(g["verdict"], "unexplained")
        self.assertIn("loader's table list", g["cdc_exact"]["detail"])

    def test_the_pinned_loader_captures_mbr_p2p_rvk(self):
        if not (ROOT / ".upstream" / "ingestion" / "cdc_legacy.py").is_file():
            self.skipTest("upstream not fetched")
        self.assertIn("mbr_p2p_rvk", K.cdc_tables())

    def test_slot_reading_differences_are_not_judged_as_metrics(self):
        _, g = self.slot_gate()
        self.assertIn("A-45", g["explanation"])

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


def eob_side(d: Path, *, eobs, claims, xref, vd=None):
    """gold relations of the EOB identity link: eobs {id: resource}, claims {rx_claim_id: (cardholder,
    linked, ndc)}, xref {cardholder: (member, status)}, vd {eob_id: amount} (default: one row per EOB)."""
    import duckdb
    g = d / "gold"
    g.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()

    def put(name, cols, rows):
        con.execute(f"CREATE OR REPLACE TABLE t ({cols})")
        if rows:
            con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(rows[0]))})", rows)
        con.execute(f"COPY t TO '{g / f'{name}.parquet'}'")

    put("fhir_explanation_of_benefit", "id VARCHAR, resource VARCHAR", list(eobs.items()))
    put("fhir_explanation_of_benefit_basis", "id VARCHAR, resource VARCHAR", list(eobs.items()))
    vd = vd if vd is not None else {k: 1.0 for k in eobs}
    put("vd_legacy__eob_items", "eob_id VARCHAR, net_amount DOUBLE", list(vd.items()))
    put("vd_legacy__eob_summary", "eob_id VARCHAR, paid_amount DOUBLE", list(vd.items()))
    src = ", ".join(f"{c} VARCHAR" for c in K.PBM_SOURCE)
    put("fct_pbm_claims", f"{src}, has_linked_member BOOLEAN, is_within_eligibility BOOLEAN",
        [tuple([k, h, *[n] * (len(K.PBM_SOURCE) - 2)] + [linked, True]) for k, (h, linked, n) in claims.items()])
    put("member_xref", "cardholder_id VARCHAR, member_id VARCHAR, status VARCHAR",
        [(h, m, s) for h, (m, s) in xref.items()])
    return d


@unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
class EobLinkTest(unittest.TestCase):
    CLAIMS: ClassVar[dict] = {"rx1": ("c1", True, "n"), "rx2": ("c2", True, "n"), "rx3": ("c3", False, "n")}

    def run_link(self, base_kw, head_kw):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            return K.eob_links(eob_side(t / "b", **base_kw), eob_side(t / "h", **head_kw))

    def test_identity_change_links_the_eob(self):
        base = {"eobs": {"clm1": "x", "rx1": "a"}, "claims": self.CLAIMS,
                "xref": {"c1": ("m1", "linked"), "c3": (None, "unlinked")}}
        head = {"eobs": {"clm1": "x", "rx1": "a", "rx3": "c"},
                "claims": {**self.CLAIMS, "rx3": ("c3", True, "n")},
                "xref": {"c1": ("m1", "linked"), "c3": ("m3", "linked")}}
        r = self.run_link(base, head)
        self.assertTrue(r["passed"], r)
        self.assertEqual((r["changed_eobs"], r["only_in_head"], r["net"]), (1, 1, 1))
        self.assertEqual(r["keys"][0]["member_xref"]["head"], {"member_id": "m3", "status": "linked"})

    def test_eob_without_identity_change_is_unlinked(self):
        # rx3 appears in head but its cardholder's member_xref row did not change
        base = {"eobs": {"rx1": "a"}, "claims": self.CLAIMS, "xref": {"c3": ("m3", "linked")}}
        head = {"eobs": {"rx1": "a", "rx3": "c"}, "claims": {**self.CLAIMS, "rx3": ("c3", True, "n")},
                "xref": {"c3": ("m3", "linked")}}
        r = self.run_link(base, head)
        self.assertFalse(r["passed"])
        self.assertEqual(r["unlinked"], ["rx3"])

    def test_source_column_change_is_unlinked(self):
        base = {"eobs": {"rx1": "a"}, "claims": self.CLAIMS, "xref": {"c1": ("m1", "linked")}}
        head = {"eobs": {"rx1": "b"}, "claims": {**self.CLAIMS, "rx1": ("c1", True, "other ndc")},
                "xref": {"c1": ("m9", "linked")}}
        r = self.run_link(base, head)
        self.assertEqual(r["unlinked"], ["rx1"])
        self.assertFalse(r["keys"][0]["pbm_source_unchanged"])

    def test_row_of_an_unchanged_eob_must_be_identical(self):
        common = {"eobs": {"clm1": "x"}, "claims": self.CLAIMS, "xref": {}}
        r = self.run_link(common, dict(common, vd={"clm1": 2.0}))
        self.assertFalse(r["passed"])
        self.assertEqual(r["unconfined_rows"]["vd_legacy__eob_items"], 2)  # one row each way


@unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
class QualityItemsTest(unittest.TestCase):
    def metrics(self, d: Path, rows):
        import duckdb
        (d / "gold").mkdir(parents=True, exist_ok=True)
        con = duckdb.connect()
        con.execute("CREATE TABLE q (area VARCHAR, metric VARCHAR, dimension VARCHAR, value DOUBLE)")
        if rows:
            con.executemany("INSERT INTO q VALUES (?, ?, ?, ?)", rows)
        con.execute(f"COPY q TO '{d / 'gold' / 'quality_history.parquet'}'")
        return d

    def items(self, base, head, control, explained):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            return K.quality_items(self.metrics(t / "b", base), self.metrics(t / "h", head),
                                   self.metrics(t / "c", control), explained, {"passed": True, "net": 2})

    X: ClassVar[dict] = {"quality_metrics": [
        {"area": "^scale$", "metric": "^step_seconds$", "kind": "measurement", "cause": "wall time"},
        {"area": "^volume$", "metric": "^eobs$", "kind": "eob_net", "cause": "identity EOBs"},
        {"area": "^linkage$", "metric": "^eval_[a-z0-9_]+$", "kind": "new", "cause": "8.4"}]}

    def test_measurement_needs_variation_in_the_control(self):
        base, head = [("scale", "step_seconds", "a", 1.0)], [("scale", "step_seconds", "a", 2.0)]
        varied = self.items(base, head, [("scale", "step_seconds", "a", 2.5)], self.X)
        self.assertEqual(varied[0]["verdict"], "run-to-run variation")
        steady = self.items(base, head, head, self.X)
        self.assertEqual(steady[0]["verdict"], "unexplained")

    def test_clock_columns_accept_a_control_that_differs_from_base(self):
        e = {"kind": "measurement", "cause": "clock", "family": lambda k: k, "control_differs_from": "base or head"}
        ctx = {"control_families": set(), "control_families_base": {"run_at"}}
        self.assertEqual(K.judge_entry(e, "run_at", ("b", "h"), ctx)[0], "run-to-run variation")
        self.assertEqual(K.judge_entry(e, "run_at", ("b", "h"), dict(ctx, control_families_base=set()))[0],
                         "unexplained")
        plain = {k: v for k, v in e.items() if k != "control_differs_from"}  # other measurements: head only
        self.assertEqual(K.judge_entry(plain, "run_at", ("b", "h"), ctx)[0], "unexplained")

    def test_eob_net_must_match_the_linked_eobs(self):
        ok = self.items([("volume", "eobs", "", 10.0)], [("volume", "eobs", "", 12.0)], [("volume", "eobs", "", 12.0)], self.X)
        self.assertEqual(ok[0]["verdict"], "expected")
        bad = self.items([("volume", "eobs", "", 10.0)], [("volume", "eobs", "", 13.0)], [("volume", "eobs", "", 13.0)], self.X)
        self.assertEqual(bad[0]["verdict"], "regression")

    def test_new_metric_only_in_head_and_unknown_is_pending(self):
        r = self.items([], [("linkage", "eval_f1", "splink", 0.9), ("misc", "x", "", 1.0)],
                       [("linkage", "eval_f1", "splink", 0.9), ("misc", "x", "", 1.0)], self.X)
        v = {i["item"]: i["verdict"] for i in r}
        self.assertEqual(v["linkage / eval_f1 / splink"], "explained")
        self.assertEqual(v["misc / x / "], "unexplained")

    def test_open_item_stays_pending_even_when_runs_agree(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            rows = [("cdc", "slot_max_pending_mb", "s", 0.21)]
            runs = {n: self.metrics(t / n, rows) for n in ("base", "head")}
            (runs["head"] / "cdc_slot_status.json").write_text(json.dumps(
                {"observations": [{"action": "sync", "pending_bytes": 1}, {"action": "sync", "pending_bytes": 999999}]}))
            x = {"open": [{"name": "slot", "area": "^cdc$", "metric": "^slot_max_pending_mb$", "raw": "cdc_slot_status.json",
                           "cause": "varies"}]}
            (o,) = K.open_items(runs, {"base": "adapted", "head": "adapted"}, {"base": "v3.5.0", "head": "v3.6.0"}, x)
            self.assertEqual(o["verdict"], "unexplained")
            self.assertEqual(o["distinct_readings"], [0.21])
            self.assertEqual(len(o["readings"][1]["raw"]), 2)  # every observation kept, the outlier too
            self.assertEqual(o["readings"][0]["raw_error"], "not exported")

    def test_check_totals_move_by_the_checks_added(self):
        bc = {"g | a": "1", "(summary) total": 1, "(summary) passed": 1, "(group) g total": 1, "(group) g passed": 1}
        hc = {"g | a": "1", "g | b": "1", "(summary) total": 2, "(summary) passed": 2, "(group) g total": 2, "(group) g passed": 2}
        self.assertEqual(K.summary_verdict("(summary) total", bc, hc, {"g | b"}, set())[0], "explained")
        self.assertEqual(K.summary_verdict("(summary) total", bc, dict(hc, **{"(summary) passed": 1}), {"g | b"}, set())[0],
                         "regression")  # a failing check


W = load("reg_wal_report", ROOT / "tools" / "regression" / "wal_report.py")


class WalReportTest(unittest.TestCase):
    def sample(self, t, lsn, confirmed=None, fpi=0, timed=0, reset="r"):
        return {"local_time": f"2026-12-08T17:29:{t:06.3f}+00:00", "wal_lsn": "x", "wal_lsn_bytes": lsn,
                "slots": [] if confirmed is None else [{"slot_name": "s", "confirmed_flush_bytes": confirmed}],
                "pg_stat_wal": {"wal_records": lsn // 100, "wal_fpi": fpi, "wal_bytes": lsn, "stats_reset": reset},
                "pg_stat_bgwriter": {"checkpoints_timed": timed, "checkpoints_req": 0, "buffers_checkpoint": 0,
                                     "buffers_clean": 0, "buffers_backend": 0, "stats_reset": reset}}

    def test_backlog_is_wal_position_minus_slot_start(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            probe = [self.sample(1, 1000), {"local_time": "2026-12-08T17:29:01.500+00:00", "error": "down"},
                     self.sample(2, 1500),                       # S0: no slot yet
                     self.sample(3, 1600, 1600),                 # S: sync 1 creates the slot
                     self.sample(9, 5600, 1600, fpi=7, timed=1),  # C: before sync 2 (observed at :09.5)
                     self.sample(10, 5700, 5700, fpi=7, timed=1)]
            (d / "wal_probe.jsonl").write_text("\n".join(json.dumps(x) for x in probe) + "\n")
            (d / "cdc_slot_status.json").write_text(json.dumps({"observations": [
                {"observed_at": "2026-12-08 14:29:03.5-03", "slot_name": "s", "action": "sync", "pending_bytes": 0},
                {"observed_at": "2026-12-08 14:29:09.5-03", "slot_name": "s", "action": "sync", "pending_bytes": 4000}]}))
            r = W.run_points(d)
        x = r["decomposition"]
        self.assertEqual((x["first_lsn"], x["lsn_before_slot"], x["slot_start"], x["lsn_at_C"]), (1000, 1500, 1600, 5600))
        self.assertEqual((x["backlog_probe"], x["backlog_loader"]), (4000, 4000))
        self.assertEqual((x["wal_fpi_delta_S_to_C"], x["checkpoints_timed_delta_S_to_C"], x["seconds_S_to_C"]), (7, 1, 6.0))
        self.assertEqual(r["samples_failed"], 1)  # kept and counted, never dropped
        self.assertIsNone(r["autovacuum_events"])  # an older probe without the counters

    def test_autovacuum_runs_placed_against_the_slot(self):
        def av(n):
            return {"public.clm_hdr": {"autovacuum_count": 0, "autoanalyze_count": n, "last_autoanalyze": "t"}}
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            probe = [dict(self.sample(2, 1500), autovacuum=av(0)), dict(self.sample(3, 1600, 1600), autovacuum=av(0)),
                     dict(self.sample(5, 3600, 1600), autovacuum=av(1)),   # autoanalyze after the slot exists
                     dict(self.sample(9, 5600, 1600), autovacuum=av(1))]
            (d / "wal_probe.jsonl").write_text("\n".join(json.dumps(x) for x in probe) + "\n")
            (d / "cdc_slot_status.json").write_text(json.dumps({"observations": [
                {"observed_at": "2026-12-08 14:29:03.5-03", "slot_name": "s", "action": "sync", "pending_bytes": 0},
                {"observed_at": "2026-12-08 14:29:09.5-03", "slot_name": "s", "action": "sync", "pending_bytes": 4000}]}))
            (e,) = W.run_points(d)["autovacuum_events"]
        self.assertEqual((e["table"], e["counter"], e["when"]), ("public.clm_hdr", "autoanalyze_count",
                                                                   "between slot creation and sync 2"))
        self.assertEqual(e["wal_bytes_since_previous_sample"], 2000)

    def test_missing_files_reported(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertIn("missing", W.run_points(Path(t))["error"])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
class NewSourceTest(unittest.TestCase):
    """explained.json new_source (D-64): a load source the release adds, verified on the runs."""
    SPEC: ClassVar[dict] = {"relation": "gold.load_reliability", "log": "bronze._load_log", "column": "source",
                            "runs_column": "runs", "pattern": "^new\\.src$", "cause": "c"}

    def runs(self, t: Path, base_rows, head_rows, control_rows):
        import duckdb
        out = []
        for name, rows in (("base", base_rows), ("head", head_rows), ("control", control_rows)):
            d = t / name / "gold"
            d.mkdir(parents=True)
            values = ", ".join(f"('{s}', {r}, {sec})" for s, r, sec in rows)
            duckdb.sql(f"COPY (SELECT * FROM (VALUES {values}) t(source, runs, avg_seconds)) "
                       f"TO '{d / 'load_reliability.parquet'}'")
            out.append(t / name)
        return out

    def test_verified_when_only_the_new_source_differs(self):
        with tempfile.TemporaryDirectory() as t:
            b, h, c = self.runs(Path(t), [("a", 2, 0.1)], [("a", 2, 0.2), ("new.src", 1, 0.1)],
                                [("a", 2, 0.3), ("new.src", 1, 0.2)])
            r = K.new_source(b, h, c, self.SPEC)
        self.assertTrue(r["passed"], r)
        self.assertEqual((r["new_rows"], r["new_runs"], r["varying_in_control"]), (1, 1, ["avg_seconds"]))

    def test_fails_when_another_source_changes_or_the_base_has_it(self):
        with tempfile.TemporaryDirectory() as t:
            b, h, c = self.runs(Path(t), [("a", 2, 0.1)], [("a", 3, 0.1), ("new.src", 1, 0.1)],
                                [("a", 3, 0.1), ("new.src", 1, 0.1)])
            self.assertFalse(K.new_source(b, h, c, self.SPEC)["passed"])
        with tempfile.TemporaryDirectory() as t:
            b, h, c = self.runs(Path(t), [("a", 2, 0.1), ("new.src", 1, 0.1)], [("a", 2, 0.1), ("new.src", 1, 0.1)],
                                [("a", 2, 0.1), ("new.src", 1, 0.1)])
            self.assertFalse(K.new_source(b, h, c, self.SPEC)["passed"])
        self.assertFalse(K.new_source(Path("/none"), Path("/none"), Path("/none"), None)["passed"])

    def test_source_runs_and_release_tag_rules(self):
        e = {"kind": "source_runs", "cause": "c"}
        ok = {"source": {"passed": True, "new_runs": 1}}
        self.assertEqual(K.judge_entry(e, ("load", "load_runs", ""), (45.0, 46.0), ok)[0], "explained")
        self.assertEqual(K.judge_entry(e, ("load", "load_runs", ""), (45.0, 47.0), ok)[0], "regression")
        self.assertEqual(K.judge_entry(e, ("load", "load_runs", ""), (45.0, 46.0), {"source": {"passed": False}})[0],
                         "regression")
        e = {"kind": "release_tag", "cause": "c"}
        ctx = {"versions": {"base": "v3.6.0", "head": "v3.7.0"}}
        self.assertEqual(K.judge_entry(e, "release", (["v3.6.0"], ["v3.7.0"]), ctx)[0], "explained")
        self.assertEqual(K.judge_entry(e, "release", (["v3.6.0"], ["v3.6.0"]), ctx)[0], "regression")

    def test_exact_values_accept_only_the_two_values_computed_beforehand(self):
        e = {"kind": "exact_values", "cause": "c", "base": "a", "head": "b"}
        self.assertEqual(K.judge_entry(e, "rules_version", (["a"], ["b"]), {})[0], "explained")
        for base, head in ((["a"], ["c"]), (["c"], ["b"]), (["a"], ["a"]), (["a"], ["b", "c"]), (["a"], None)):
            self.assertEqual(K.judge_entry(e, "rules_version", (base, head), {})[0], "regression", (base, head))
