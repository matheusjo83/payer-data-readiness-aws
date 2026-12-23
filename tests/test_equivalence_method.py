"""Method 2 of the equivalence matrix (D-112): shared Synthea files (M1), seeded changes (M2), and its versioning."""

from __future__ import annotations

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from tools.equivalence import cdc_replay as R
from tools.equivalence import compare as C
from tools.equivalence import run as RUN
from tools.equivalence import shared_inputs as M

SETTINGS = {"seed": 42, "population": 500}
FILES = {"AllergyIntolerance.ndjson": [{"id": "a1", "reaction": [{"severity": "mild"}]}, {"id": "a2"}],
         "CarePlan.ndjson": [{"id": "c1"}], "Patient.ndjson": [{"id": "p1", "x": 1}, {"id": "p2", "x": 2}]}
CHANGES = [{"table": "mbr_mstr", "key": "7", "change": "update", "values": {"zip_cd": "75001"}},
           {"table": "clm_hdr", "key": "C1", "change": "delete", "values": {}}]


def generated(root: Path, files: dict, settings=SETTINGS) -> Path:
    d = root / M.DATA
    d.mkdir(parents=True)
    for n, rows in files.items():
        (d / n).write_text("".join(json.dumps(r) + "\n" for r in rows))
    (d / "parameters.json").write_text(json.dumps({"resourceType": "Parameters", "parameter": [{"name": n} for n in files]}))
    (d.parent / "settings.json").write_text(json.dumps(settings))
    return root


class Temporary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)


class SharedInputsTest(Temporary):
    def apply(self, files: dict, settings=SETTINGS) -> dict:
        M.pack(generated(self.t / "gen", FILES), self.t / "shared", "x86_64")
        self.side = generated(self.t / "side", files, settings)
        return M.apply(self.side, self.t / "shared", self.t / "out")

    def changed(self, name: str, edit) -> dict:
        files = copy.deepcopy(FILES)
        edit(files[name])
        return files

    def test_every_side_reads_the_shared_bytes(self):
        reordered = {n: rows[::-1] for n, rows in FILES.items()}
        doc = self.apply(reordered)
        self.assertEqual((doc["problems"], doc["varied"]), ([], {}))  # line order alone is not a difference
        for n in FILES:
            self.assertEqual((self.side / M.DATA / n).read_bytes(), (self.t / "gen" / M.DATA / n).read_bytes())

    def test_the_known_variation_is_recorded_not_refused(self):
        doc = self.apply(self.changed("AllergyIntolerance.ndjson", lambda r: r[0].update(reaction=[{}])))
        self.assertEqual(doc["problems"], [])
        self.assertEqual(doc["varied"]["AllergyIntolerance.ndjson"],
                         {"only_own": 0, "only_shared": 0, "changed": 1, "fields": {"reaction[].severity": 1}})
        self.assertNotEqual(doc["own"], doc["shared"])

    def test_a_real_difference_of_the_generator_is_a_problem(self):
        edits = {"value in another file": ("Patient.ndjson", lambda r: r[0].update(x=9)),
                 "resource missing where values may vary": ("AllergyIntolerance.ndjson", lambda r: r.pop()),
                 "resource missing in another file": ("Patient.ndjson", lambda r: r.pop()),
                 "resource repeated": ("CarePlan.ndjson", lambda r: r.append(dict(r[0])))}
        for name, (f, edit) in edits.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                self.t = Path(t)
                self.assertTrue(self.apply(self.changed(f, edit))["problems"])
        for name, files, settings in (("file missing", {k: v for k, v in FILES.items() if k != "CarePlan.ndjson"}, SETTINGS),
                                      ("another seed", FILES, {**SETTINGS, "seed": 43})):
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                self.t = Path(t)
                self.assertTrue(self.apply(files, settings)["problems"])

    def test_a_damaged_archive_or_manifest_is_refused(self):
        M.pack(generated(self.t / "gen", FILES), self.t / "shared", "x86_64")
        side = generated(self.t / "side", FILES)
        m = self.t / "shared/manifest.json"
        good = json.loads(m.read_text())
        bad = copy.deepcopy(good)
        bad["files"]["Patient.ndjson"]["bytes_sha256"] = "0"
        for doc in ({**good, "archive_sha256": "0"}, bad):
            m.write_text(json.dumps(doc))
            with self.assertRaises(SystemExit):
                M.apply(side, self.t / "shared", self.t / "out")
            self.assertTrue((side / M.DATA / "Patient.ndjson").is_file())
            self.assertFalse((self.t / "out/generation.json").exists())

    def portability(self, files: dict, arch="arm64") -> dict:
        with tempfile.TemporaryDirectory() as t:
            M.pack(generated(Path(t, "a"), FILES), Path(t, "x"), "x86_64")
            M.pack(generated(Path(t, "b"), files), Path(t, "y"), arch)
            return M.portability([Path(t, "x/manifest.json"), Path(t, "y/manifest.json")], Path(t, "o.json"))

    def test_portability_between_architectures(self):
        self.assertTrue(self.portability(FILES)["passed"])
        doc = self.portability(self.changed("Patient.ndjson", lambda r: r[0].update(x=1.0000001)))
        self.assertEqual((doc["passed"], doc["differing_files"]), (True, ["Patient.ndjson"]))
        self.assertFalse(self.portability(self.changed("Patient.ndjson", lambda r: r[0].update(id="other")))["passed"])
        self.assertFalse(self.portability({**FILES, "Claim.ndjson": [{"id": "1"}]})["passed"])
        self.assertFalse(self.portability(FILES, arch="x86_64")["passed"])


class ChangesTest(unittest.TestCase):
    def test_rows_inserted_changed_and_deleted(self):
        before = {"m": {"1": {"id": 1, "zip": "a", "n": 1}, "2": {"id": 2}}}
        after = {"m": {"1": {"id": 1, "zip": "b", "n": 1}, "3": {"id": 3}}}
        self.assertEqual([(c["key"], c["change"], c["values"]) for c in R.changes(before, after)],
                         [("1", "update", {"zip": "b"}), ("2", "delete", {}), ("3", "insert", {"id": 3})])
        self.assertEqual(R.changes(before, before), [])

    def test_a_value_set_to_null_is_a_change(self):
        self.assertEqual(R.changes({"m": {"1": {"v": 1}}}, {"m": {"1": {"v": None}}})[0]["values"], {"v": None})


class MethodTest(Temporary):
    """compare.py on three small sides made with method 2."""

    def side(self, name: str, suite: str, method: int | None = 2) -> Path:
        d = self.t / name
        (d / "reports/data").mkdir(parents=True)
        (d / "gold").mkdir()
        self.put(d / "steps.json", {"suite": suite, **({"method": method} if method else {}), "steps": [{"step": "cdc-check", "exit": 0}]})
        self.put(d / "fingerprint.json", {"digest": "d", "files": {"data/synthea/fhir/P": "1", "data/pbm/x": "1"}})
        self.put(d / "generation.json", {"own": {"P": "1"}, "shared": {"P": "1"}, "problems": [], "varied": {}})
        self.put(d / "seeded-changes.json", {"seed": 7, "days": ["d"], "before": {"m": "1"}, "changes": CHANGES})
        self.put(d / "counts.json", {"gold.t": 1})
        self.put(d / "reports/data/dbt_run_results.json", {"results": [{"unique_id": "m", "status": "success", "failures": 0}]})
        return d

    def put(self, p: Path, doc) -> None:
        p.write_text(json.dumps(doc))

    def judge(self, suite="ci", edit=None, *extra, method: int | None = 2) -> tuple[int, dict]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        sides = {n: self.side(n, suite, method) for n in ("reference", "adapted", "control")}
        if edit:
            edit(sides)
        args = [x for n, d in sides.items() for x in (f"--{n}", str(d))]
        # The gold comparison is not under test here (tests/test_equivalence.py), and it needs duckdb.
        with redirect_stdout(io.StringIO()), mock.patch.object(C, "compare_gold", lambda *a, **k: {"relations": 1, "tables": {}, "equal": True}):
            code = C.main([*args, "--out", str(self.t / "out"), *(["--functional"] if suite == "ci" else []), *extra])
        return code, json.loads((self.t / "out/equivalence.json").read_text())

    def test_three_equal_sides_pass(self):
        code, doc = self.judge()
        self.assertEqual((code, doc["method"], doc["method_errors"]), (0, 2, []))

    def test_every_missed_condition_fails_the_case(self):
        def write(side, name, change):
            def edit(sides):
                p = sides[side] / name
                doc = json.loads(p.read_text())
                change(doc)
                self.put(p, doc)
            return edit

        def without(side, name):
            return lambda sides: (sides[side] / name).unlink()

        cases = {
            "no generation record": without("adapted", "generation.json"),
            "own generation refused": write("adapted", "generation.json", lambda d: d.update(problems=["Patient.ndjson: content differs"])),
            "control's generation refused": write("control", "generation.json", lambda d: d.update(problems=["x"])),
            "files used are not the shared ones": write("adapted", "fingerprint.json", lambda d: d["files"].update({"data/synthea/fhir/P": "2"})),
            "other shared files": lambda s: [write("adapted", "generation.json", lambda d: d.update(shared={"P": "2"}))(s),
                                             write("adapted", "fingerprint.json", lambda d: d["files"].update({"data/synthea/fhir/P": "2"}))(s)],
            "no record of the changes": without("control", "seeded-changes.json"),
            "another seed": write("adapted", "seeded-changes.json", lambda d: d.update(seed=8)),
            "another value": write("adapted", "seeded-changes.json", lambda d: d["changes"][0]["values"].update(zip_cd="75002")),
            "another row": write("adapted", "seeded-changes.json", lambda d: d["changes"][0].update(key="8")),
            "another kind of change": write("adapted", "seeded-changes.json", lambda d: d["changes"][1].update(change="update")),
            "one change missing": write("adapted", "seeded-changes.json", lambda d: d["changes"].pop()),
            "one change more": write("control", "seeded-changes.json", lambda d: d["changes"].append({**CHANGES[0], "key": "9"})),
            "made with method 1": write("adapted", "steps.json", lambda d: d.pop("method")),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                code, doc = self.judge("ci", edit)
                self.assertEqual((code, bool(doc["method_errors"]), doc["equivalent"]), (1, True, False))

    def test_the_other_suites_need_the_shared_files_and_not_the_seed(self):
        self.assertEqual(self.judge("scale", lambda s: [(d / "seeded-changes.json").unlink() for d in s.values()])[1]["method_errors"], [])
        self.assertTrue(self.judge("scale", lambda s: (s["adapted"] / "generation.json").unlink())[1]["method_errors"])

    def test_earlier_evidence_is_judged_by_its_own_method(self):
        def ties(sides):
            for n, order in (("reference", "ab"), ("adapted", "ba"), ("control", "ab")):
                d = sides[n] / "reports/data/fhir_validation_carin-bb"
                d.mkdir()
                self.put(d / "summary.json", {"top_messages": [{"message": m, "count": 5} for m in order]})
                if method is None:
                    (sides[n] / "generation.json").unlink()
                    (sides[n] / "seeded-changes.json").unlink()

        method = None
        _, old = self.judge("ci", ties, method=None)
        self.assertEqual((old["method"], old["method_errors"], len(old["verdict"]["reports"]["unexplained"])), (1, [], 2))
        code, asked = self.judge("ci", ties, "--method", "2", method=None)
        self.assertEqual((code, bool(asked["method_errors"])), (1, True))  # nor can it pass as version 2
        method = 2
        self.assertEqual(self.judge("ci", ties)[1]["verdict"]["reports"]["unexplained"], [])

    def test_the_run_refuses_an_incomplete_method(self):
        base = ["adapted", "--upstream", "u", "--out", str(self.t / "o")]
        for extra in (["--method", "2"], ["--method", "2", "--shared-synthea", "d"], ["--change-seed", "1"], ["--shared-synthea", "d"]):
            with self.subTest(extra), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                RUN.main([*base, *extra])


class WorkflowTest(unittest.TestCase):
    """Once the owner has pushed it: the matrix runs with method 2 on every side, and is judged as method 2."""

    def test_the_matrix_uses_the_whole_method(self):
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/equivalence.yml").read_text()
        if "--method 2" not in text:
            self.skipTest("the workflow change is not pushed yet")
        self.assertIn("method=(--method 2 --shared-synthea .build/shared)", text)
        self.assertIn('if [ "$SUITE" = ci ]; then method+=(--change-seed "$CHANGE_SEED"); fi', text)
        self.assertIn("compare.py --method 2 ", text)
        self.assertIn("shared_inputs.py portability", text)
        self.assertIn("needs: [inputs, synthea]", text)
        self.assertIn("make -C .build/reference synthea", text)  # unmodified upstream generates, not the patched copy


if __name__ == "__main__":
    unittest.main()
