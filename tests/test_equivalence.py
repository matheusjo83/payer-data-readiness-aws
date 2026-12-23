"""compare.py of the equivalence run (0.3-09) on small synthetic snapshots."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("eq_compare", ROOT / "tools" / "equivalence" / "compare.py")
C = importlib.util.module_from_spec(spec)
sys.modules["eq_compare"] = C
spec.loader.exec_module(C)

try:
    import duckdb  # noqa: F401
    HAVE_DUCKDB = True
except ImportError:
    HAVE_DUCKDB = False


def side(base: Path, name: str, *, digest="d1", exits=None, dbt=None, report=None, gold=None):
    d = base / name
    (d / "reports" / "data").mkdir(parents=True)
    (d / "gold").mkdir()
    (d / "fingerprint.json").write_text(json.dumps({"digest": digest}))
    (d / "steps.json").write_text(json.dumps({"steps": [{"step": s, "exit": e} for s, e in (exits or {"seed": 0}).items()]}))
    (d / "counts.json").write_text(json.dumps({"gold.t": 2}))
    (d / "reports" / "data" / "dbt_run_results.json").write_text(json.dumps(
        {"results": [{"unique_id": "model.a", "status": "success", "failures": 0, "execution_time": 1.0},
                     *(dbt or [])]}))
    (d / "reports" / "data" / "fhir_api.json").write_text(json.dumps(report or {"passed": 5, "seconds": 3.0}))
    if gold is not None and HAVE_DUCKDB:
        import duckdb
        duckdb.connect().execute(f"COPY (SELECT * FROM (VALUES {gold}) t(id, v)) TO '{d / 'gold' / 't.parquet'}' (FORMAT parquet)")
    return d


class CompareTest(unittest.TestCase):
    def run_compare(self, ref, ada):
        out = ref.parent / "out"
        code = C.main(["--reference", str(ref), "--adapted", str(ada), "--out", str(out)])
        return code, json.loads((out / "equivalence.json").read_text())

    def test_matched_cdc_rejects_missing_or_different_inputs_before_outputs(self):
        for variant in ("missing", "before", "after", "batch", "pbm"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as t:
                root = Path(t)
                ref, ada, ctl = (side(root, name) for name in ("ref", "ada", "ctl"))
                for path in (ref, ada, ctl):
                    (path / "steps.json").write_text(json.dumps({"suite": "ci-matched"}))
                    truth = "different" if path == ada and variant == "pbm" else "same"
                    (path / "fingerprint.json").write_text(json.dumps({"files": {"data/pbm/_truth.txt": truth}}))
                    data = {"before": {"public.claims": "before"}, "after": {"public.claims": "after"},
                            "batch": {"as-of": "2026-09-28", "seed": 42}}
                    if path == ada and variant == "missing":
                        continue
                    if path == ada and variant in ("before", "after"):
                        data[variant]["public.claims"] = "different"
                    if path == ada and variant == "batch":
                        data["batch"]["seed"] = 43
                    (path / "matched-cdc.json").write_text(json.dumps(data))
                out = root / "out"
                rc = C.main(["--matched-cdc", "--reference", str(ref), "--adapted", str(ada),
                             "--control", str(ctl), "--out", str(out)])
                report = json.loads((out / "equivalence.json").read_text())
                self.assertEqual(rc, 1)
                self.assertEqual(len(report["verdict"]["matched_cdc_errors"]), 1)
                self.assertNotIn("gold", report)

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_unseeded_functional_gate_keeps_data_reports_and_blocks_fhir_failure(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            ref = side(root, "ref", gold="(1, 'same')")
            ada = side(root, "ada", gold="(1, 'changed')")
            ctl = side(root, "ctl", gold="(1, 'same')")
            out = root / "out"
            args = ["--functional", "--reference", str(ref), "--adapted", str(ada),
                    "--control", str(ctl), "--out", str(out)]
            for path in (ref, ada, ctl):
                (path / "steps.json").write_text(json.dumps({
                    "suite": "ci", "steps": [{"step": "fhir-publish-check", "exit": 0}],
                }))
            self.assertEqual(C.main(args), 0)
            report = json.loads((out / "equivalence.json").read_text())
            self.assertTrue(report["functional_passed"])
            self.assertFalse(report["equivalent"])
            (ada / "steps.json").write_text(json.dumps({
                "suite": "ci", "steps": [{"step": "fhir-publish-check", "exit": 1}],
            }))
            self.assertEqual(C.main(args), 1)

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_matched_cdc_does_not_accept_control_variation_in_gold_business_data(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            ref = side(root, "ref", gold="(1, 'same')")
            ada = side(root, "ada", gold="(1, 'same')")
            ctl = side(root, "ctl", gold="(1, 'same')")
            for path in (ref, ada, ctl):
                (path / "steps.json").write_text(json.dumps({
                    "suite": "ci-matched", "steps": [{"step": "cdc-check", "exit": 0}],
                }))
                (path / "fingerprint.json").write_text(json.dumps({"files": {"data/pbm/_truth.txt": "same"}}))
                (path / "matched-cdc.json").write_text(json.dumps({
                    "before": {"public.claims": "before"}, "after": {"public.claims": "after"},
                    "batch": {"as-of": "2026-09-28", "seed": 42},
                }))
            out = root / "out"
            args = ["--matched-cdc", "--reference", str(ref), "--adapted", str(ada),
                    "--control", str(ctl), "--out", str(out)]
            self.assertEqual(C.main(args), 0)
            import duckdb
            with duckdb.connect() as con:
                for path in (ada, ctl):
                    con.execute(f"COPY (SELECT 1 as id, 'changed' as v) TO '{path / 'gold' / 't.parquet'}'")
            self.assertEqual(C.main(args), 1)
            report = json.loads((out / "equivalence.json").read_text())
            self.assertEqual(report["verdict"]["gold"]["unexplained"], ["t"])

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_equal_runs_with_different_timings(self):
        with tempfile.TemporaryDirectory() as t:
            ref = side(Path(t), "r", gold="(1, 'a'), (2, 'b')")
            ada = side(Path(t), "a", gold="(2, 'b'), (1, 'a')", report={"passed": 5, "seconds": 9.0})
            code, rep = self.run_compare(ref, ada)
            self.assertEqual(code, 0, json.dumps(rep, indent=1))
            self.assertTrue(rep["equivalent"])

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_gold_difference_names_the_column(self):
        with tempfile.TemporaryDirectory() as t:
            ref = side(Path(t), "r", gold="(1, 'a'), (2, 'b')")
            ada = side(Path(t), "a", gold="(1, 'a'), (2, 'x')")
            code, rep = self.run_compare(ref, ada)
            self.assertEqual(code, 1)
            self.assertEqual(rep["gold"]["tables"]["t"]["differing_columns"], ["v"])
            self.assertEqual((rep["gold"]["tables"]["t"]["only_in_reference"], rep["gold"]["tables"]["t"]["only_in_adapted"]), (1, 1))

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_different_dataset_is_reported_and_not_equivalent(self):
        with tempfile.TemporaryDirectory() as t:
            code, rep = self.run_compare(side(Path(t), "r", gold="(1, 'a')"), side(Path(t), "a", digest="d2", gold="(1, 'a')"))
            self.assertEqual(code, 1)
            self.assertIn("gold", rep)  # the comparison continues
            self.assertFalse(rep["equivalent"])

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_difference_that_also_varies_between_upstream_runs_is_accepted(self):
        with tempfile.TemporaryDirectory() as t:
            ref = side(Path(t), "r", gold="(1, 'a'), (2, 'b')", report={"passed": 5, "run": "R1"})
            ada = side(Path(t), "a", gold="(1, 'a'), (2, 'x')", report={"passed": 5, "run": "R2"})
            ctl = side(Path(t), "c", gold="(1, 'a'), (2, 'y')", report={"passed": 5, "run": "R3"})
            out = Path(t) / "out"
            code = C.main(["--reference", str(ref), "--adapted", str(ada), "--control", str(ctl), "--out", str(out)])
            rep = json.loads((out / "equivalence.json").read_text())
            self.assertEqual(code, 0, json.dumps(rep["verdict"]))
            self.assertEqual(rep["verdict"]["gold"]["also_between_upstream_runs"], 1)
            stable = side(Path(t), "c2", gold="(1, 'a'), (2, 'b')", report={"passed": 5, "run": "R3"})
            code = C.main(["--reference", str(ref), "--adapted", str(ada), "--control", str(stable), "--out", str(out)])
            rep = json.loads((out / "equivalence.json").read_text())
            self.assertEqual(code, 1)
            self.assertEqual(rep["verdict"]["gold"]["unexplained"], ["t"])

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_failed_step_dbt_and_report_differences(self):
        with tempfile.TemporaryDirectory() as t:
            ref = side(Path(t), "r")
            ada = side(Path(t), "a", exits={"seed": 2}, dbt=[{"unique_id": "test.x", "status": "fail", "failures": 3}],
                       report={"passed": 4, "seconds": 3.0})
            code, rep = self.run_compare(ref, ada)
            self.assertEqual(code, 1)
            self.assertEqual(rep["steps"]["failed"], ["seed (adapted)"])
            self.assertFalse(rep["equivalent"])
            self.assertEqual(rep["dbt"]["difference_count"], 1)
            self.assertEqual(rep["reports"]["reports"]["fhir_api.json"]["differences"][0]["path"], "passed")

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_variation_recorded_in_an_earlier_run_is_accepted_and_named(self):
        with tempfile.TemporaryDirectory() as t:
            saved = C.CATALOGUE
            C.CATALOGUE = Path(t) / "catalogue.json"
            try:
                ref = side(Path(t), "r", gold="(1, 'a')")
                ctl_varies = side(Path(t), "c1", gold="(1, 'z')")
                out = Path(t) / "out"
                C.main(["--reference", str(ref), "--adapted", str(ref), "--control", str(ctl_varies),
                        "--record-variation", "run-1", "--out", str(out)])
                ada = side(Path(t), "a", gold="(1, 'x')")
                ctl_same = side(Path(t), "c2", gold="(1, 'a')")
                code = C.main(["--reference", str(ref), "--adapted", str(ada), "--control", str(ctl_same), "--out", str(out)])
                rep = json.loads((out / "equivalence.json").read_text())
                self.assertEqual(code, 0)
                self.assertEqual(rep["verdict"]["gold"]["accepted_from_earlier_runs"], {"t": ["run-1"]})
                self.assertIn("run-1", (out / "equivalence.md").read_text())
            finally:
                C.CATALOGUE = saved

    def test_failure_on_both_sides_needs_a_listed_reason(self):
        ref = {"steps": [{"step": "seed", "exit": 0}, {"step": "dq-check", "exit": 2}]}
        r = C.compare_steps(ref, ref, {"dq-check": "history needs upstream's repository"})
        self.assertTrue(r["equal"])
        self.assertIn("dq-check", r["failed_on_both_sides_known"])
        r = C.compare_steps(ref, ref, {})
        self.assertFalse(r["equal"])
        self.assertEqual(r["failed_on_both_sides_unexplained"], ["dq-check"])

    @unittest.skipUnless(HAVE_DUCKDB, "duckdb not installed")
    def test_declared_row_exclusion_is_exact(self):
        import duckdb
        with tempfile.TemporaryDirectory() as t:
            r, a = Path(t) / "r", Path(t) / "a"
            r.mkdir()
            a.mkdir()
            con = duckdb.connect()
            con.execute(f"COPY (SELECT * FROM (VALUES ('x', 1), ('stats', 2), ('stats', 3)) t(metric, v)) TO '{r / 'h.parquet'}'")
            con.execute(f"COPY (SELECT * FROM (VALUES ('x', 1)) t(metric, v)) TO '{a / 'h.parquet'}'")
            rows = {"h": {"where": "metric = 'stats'", "counts": ["gold.h"]}}
            g = C.compare_gold(r, a, {}, rows)
            self.assertTrue(g["equal"])
            self.assertEqual(g["tables"]["h"]["excluded_rows"], {"reference": 2, "adapted": 0})
            explained = {"gold.h": 2}
            self.assertTrue(C.compare_counts({"gold.h": 3}, {"gold.h": 1}, [], explained)["equal"])
            # a count difference of any other size is still a difference
            self.assertFalse(C.compare_counts({"gold.h": 4}, {"gold.h": 1}, [], explained)["equal"])
            # rows outside the declared predicate are still compared
            con.execute(f"COPY (SELECT * FROM (VALUES ('y', 1)) t(metric, v)) TO '{a / 'h.parquet'}'")
            self.assertFalse(C.compare_gold(r, a, {}, rows)["equal"])

    @staticmethod
    def pair(fp_differing=()):
        return {"steps": {"equal": True}, "dbt": {"equal": True},
                "fingerprint": {"differing": list(fp_differing)},
                "gold": {"relations": 1, "tables": {}}, "counts": {"differences": []},
                "reports": {"reports": {}}}

    def test_exact_data_differences_are_never_variation(self):
        item = "exact legacy after change batch public.clm_hdr"
        # the control differs on the same item: still not accepted (D-48)
        v = C.judge(self.pair([item]), self.pair([item]))
        self.assertFalse(v["equivalent"])
        self.assertEqual(v["fingerprint"]["unexplained"], [item])
        # a control that differs on exact data breaks the basis even if the adapted side does not
        v = C.judge(self.pair(), self.pair([item]))
        self.assertFalse(v["equivalent"])
        self.assertEqual(v["exact_data"]["controls"], [item])
        # an ordinary fingerprint item that varies between upstream runs is still accepted
        v = C.judge(self.pair(["file data/pbm/x.csv"]), self.pair(["file data/pbm/x.csv"]))
        self.assertTrue(v["equivalent"])

    def test_exact_section_is_flattened(self):
        d = C.fingerprint_diff({"digest": "1", "exact": {"upstream dataset.fingerprint": "sha256:a"}},
                               {"digest": "2", "exact": {"upstream dataset.fingerprint": "sha256:b"}})
        self.assertEqual(d["differing"], ["exact upstream dataset.fingerprint"])

    def test_catalogue_is_per_pinned_upstream_version(self):
        pinned = json.loads((ROOT / "upstream.lock").read_text())["pinned"]["version"]
        self.assertEqual(C.CATALOGUE.name, f"{pinned}.json")
        self.assertEqual(C.CATALOGUE.parent.name, "upstream_variation")

    def test_run_ids_are_normalized_for_the_catalogue(self):
        self.assertEqual(C.normalized("scale/check.json checks[21].actual.ci-47996891019-1x"),
                         "scale/check.json checks[21].actual.ci-<run>-1x")
        self.assertEqual(C.normalized("summary.json [0].sizes"), "summary.json [0].sizes")

    def test_volatile_keys(self):
        for key in ("steps[0].seconds", "run_started_at", "results[3].execution_time", "generated_at", "summary.peak_mb"):
            self.assertTrue(C.volatile(key), key)
        for key in ("passed", "checks[2].status", "resources.Patient.count", "slot.wal_status"):
            self.assertFalse(C.volatile(key), key)


if __name__ == "__main__":
    unittest.main()


class ExportURLExclusionTest(unittest.TestCase):
    """volatile.json: only the restart check's per-URL values (random job ID) are excluded."""

    def test_pattern(self):
        import re
        pats = json.loads((ROOT / "tools" / "equivalence" / "volatile.json").read_text())["report_values"]
        pat = next(p for p in pats if "export-file" in p)
        url = "http://localhost:8092/fhir/$export-file/5354c52562d140ddb26e6c1d636bfd6f/Patient.ndjson"
        for key in (f"fhir_provider_api.json checks[156].actual.{url}[1]", f"fhir_provider_api.json checks[7].expected.{url}[0]"):
            self.assertTrue(re.search(pat, key), key)
        for key in ("fhir_provider_api.json checks[156].passed", "fhir_provider_api.json export_expiry.restart.state_at_kill",
                    f"fhir_provider_api.json checks[156].actual.{url.replace('5354c525', 'zz')}[1]"):
            self.assertFalse(re.search(pat, key), key)


class ExportJobsDiagnosticTest(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("psycopg"), "psycopg not installed")
    def test_unreachable_database_is_recorded_not_raised(self):
        import os
        spec = importlib.util.spec_from_file_location("eq_snapshot", ROOT / "tools" / "equivalence" / "snapshot.py")
        S = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(S)
        with mock.patch.dict(os.environ, {"LEGACY_PG_DSN": "host=127.0.0.1 port=1 dbname=x user=x connect_timeout=1"}):
            self.assertIn("error", S.export_jobs())


class DiagnosticsTest(unittest.TestCase):
    """0.8-99: why a step failed is kept beside the snapshot and never compared."""

    def test_logs_are_kept_and_do_not_change_the_comparison(self):
        spec = importlib.util.spec_from_file_location("eq_snapshot_diag", ROOT / "tools" / "equivalence" / "snapshot.py")
        snap = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(snap)

        def docker(cmd, **kw):
            found = cmd[-1] == "payer-fhir-gateway"
            return mock.Mock(returncode=int(not found), stdout="Could not discard\n" if found else "", stderr="")

        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            log = base / "up/data/fhir_validation_carin-bb/validator.log"
            log.parent.mkdir(parents=True)
            log.write_text("java.net.ConnectException\nauthorization: Bearer " + "a1" * 20 + "\n")
            ref, ada = side(base, "ref"), side(base, "ada")
            before = C.compare_reports(ref / "reports", ada / "reports")
            with mock.patch.object(snap.subprocess, "run", docker):
                kept = snap.keep_diagnostics(base / "up", ada)
            self.assertEqual(kept, ["fhir_validation_carin-bb.validator.log", "payer-fhir-gateway.log"])
            self.assertIn("ConnectException", (ada / "diagnostics" / kept[0]).read_text())
            self.assertEqual(before, C.compare_reports(ref / "reports", ada / "reports"))
            self.assertFalse(list((ada / "reports").rglob("*.log")))
            self.assertNotIn("a1a1", "".join(x.read_text() for x in (ada / "diagnostics").iterdir()))
            with mock.patch.object(snap.subprocess, "run", side_effect=FileNotFoundError):
                self.assertEqual(snap.keep_diagnostics(base / "none", ref), [])


    def test_credentials_go_and_the_cause_of_a_failure_stays(self):
        spec = importlib.util.spec_from_file_location("eq_snapshot_clean", ROOT / "tools" / "equivalence" / "snapshot.py")
        snap = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(snap)
        v = "Zq7-" + "x_9T" * 6
        for line in (f"postgresql://gateway:{v}@db/payer", f"host=db password={v} dbname=x", f"spring.datasource.password: {v}",
                     f"SPRING_DATASOURCE_PASSWORD={v}", f'{{"client_secret": "{v}"}}', f'{{\\"password\\": \\"{v}\\"}}',
                     f"POST /token?client_assertion={v}&access_token={v}", f"Authorization: Basic {v}", f"Authorization: Bearer {v}"):
            with self.subTest(line):
                self.assertNotIn(v, snap.sanitized(line, snap.Sanitizer()))
        for line in ("java.net.ConnectException: Connection refused at tx.fhir.org:443", "java.lang.OutOfMemoryError: Java heap space",
                     'FATAL: password authentication failed for user "hapi"',
                     "Could not discard http://fhir-outage-proxy:8080/fhir/$export-poll-status?_jobId=8087868d-4899-4b59: timed out",
                     "Could not delete the upstream export file http://fhir-server-provider:8080/fhir/Binary/abc123XYZ: HTTP 500"):
            with self.subTest(line):
                self.assertEqual(snap.sanitized(line, snap.Sanitizer()), line)


class FhirUpDirectoriesTest(unittest.TestCase):
    """The adapted fhir-up creates the directories upstream's fhir-up creates before `docker compose
    up`: a bind-mount source Docker creates is root's (run 48367463786: fhir-clients could not write
    data/fhir_auth/gateway on the adapted side)."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("eq_run", ROOT / "tools" / "equivalence" / "run.py")
        self.R = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.R)

    def test_message_validators_run_only_after_the_api_fixtures(self):
        ci = self.R.SEQUENCE
        matched = self.R.MATCHED_SEQUENCE
        for producer in ("fhir-provider-api-check", "fhir-prior-auth-check"):
            self.assertLess(ci.index(producer), ci.index("fhir-validate-all"))
            self.assertNotIn(producer, matched)
        self.assertNotIn("fhir-validate-all", matched)
        self.assertLess(matched.index("cdc-check"), matched.index("fhir-publish-check"))
        self.assertEqual(matched[-4:], ["fhir-validate-carin", "fhir-validate-pdex", "fhir-validate-provider",
                                        "fhir-reference-profiles"])

    def test_each_publication_is_audited_into_its_own_directory(self):
        for suite in (self.R.SEQUENCE, self.R.MATCHED_SEQUENCE):
            self.assertEqual(suite.count("fhir-reference-audit"), 2)
            self.assertEqual(suite[suite.index("fhir-publish") + 1], "fhir-reference-audit")
            self.assertEqual(suite[suite.index("fhir-publish-check") + 1], "fhir-reference-audit")
        for mode in ("reference", "adapted"):
            dirs = [self.R.command(mode, "fhir-reference-audit", Path("/up"), n)[-1] for n in (1, 2)]
            self.assertEqual(dirs, ["FHIR_AUDIT_DIR=data/fhir_reference_audit/initial",
                                    "FHIR_AUDIT_DIR=data/fhir_reference_audit/incremental"])

    @unittest.skipUnless((ROOT / ".upstream" / ".github" / "workflows" / "ci.yml").is_file(), "needs the pinned upstream")
    def test_ci_suite_runs_upstreams_ci_targets_in_its_order(self):
        import re

        text = (ROOT / ".upstream" / ".github" / "workflows" / "ci.yml").read_text()
        lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
        targets = [t for ln in lines for m in re.findall(r"\bmake ([^#\"'|&;]+)", ln) for t in m.split() if re.fullmatch(r"[a-z][a-z-]*", t)]
        ours = [s for s in self.R.SEQUENCE]
        self.assertEqual([t for t in targets if t.startswith("fhir-reference")],
                         [s for s in ours if s.startswith("fhir-reference")])
        known = [t for t in targets if t in set(ours)]
        self.assertEqual([s for s in ours if s in set(known)], known)

    def test_directories_created(self):
        with tempfile.TemporaryDirectory() as t:
            self.R.command("adapted", "fhir-up", Path(t))
            for d in self.R.FHIR_UP_DIRS:
                self.assertTrue((Path(t) / d).is_dir(), d)

    @unittest.skipUnless((ROOT / ".build" / "upstream" / "Makefile").is_file(), "needs the prepared upstream")
    def test_same_directories_as_upstream(self):
        import re

        mk = (ROOT / ".build" / "upstream" / "Makefile").read_text()
        recipe = mk.split("\nfhir-up:", 1)[1].split("\n\n", 1)[0]
        made = {d for line in recipe.splitlines() if "mkdir -p" in line for d in re.findall(r"data/\S+", line)}
        self.assertEqual(made, set(self.R.FHIR_UP_DIRS))


class DeclaredValuesTest(unittest.TestCase):
    """volatile.json report_values with {"values", "reason"}: declared only if both values match."""

    def run_reports(self, ref: str, ada: str):
        with tempfile.TemporaryDirectory() as t:
            for side, label in (("r", ref), ("a", ada)):
                (Path(t) / side).mkdir()
                (Path(t) / side / "fhir_security.json").write_text(json.dumps(
                    {"checks": [{"group": "logs", "check": label, "passed": True}]}))
            pats = json.loads((ROOT / "tools" / "equivalence" / "volatile.json").read_text())["report_values"]
            return C.compare_reports(Path(t) / "r", Path(t) / "a", pats)["reports"]["fhir_security.json"]

    def test_only_the_number_may_differ(self):
        r = self.run_reports("no token in the logs of the 9 running containers", "no token in the logs of the 6 running containers")
        self.assertTrue(r["equal"], r)
        self.assertEqual(len(r["declared_differences"]), 1)
        r = self.run_reports("no token in the logs of the 9 running containers", "a token in the logs of the 6 running containers")
        self.assertFalse(r["equal"])
        r = self.run_reports("other check of 9", "other check of 6")
        self.assertFalse(r["equal"])
