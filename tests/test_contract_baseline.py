"""The approved C1 baseline (D-116, tools/contract/c1-expected.json): complete, bound to its version and
inputs, free of measurements, and every kind of change to it is refused. And the derived, readable copy
of evidence that an earlier sanitizer damaged (0.8-103). Standard library only."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.test_contract_compare import write_run
from tools.contract import compare_runs as C
from tools.contract import derive_evidence as D

BASELINE = json.loads(C.APPROVED.read_text())
RECORD = ROOT / "docs/evidence/v0.8.0/c1-local-51414317898"
KNOWN_WARNINGS = {"accepted_values_fct_claims_is_within_eligibility__True": 1,
                  "accepted_values_stg_legacy__members_gender__male__female__unknown": 1,
                  "assert_identity_review_decisions_apply": 2,
                  "not_null_stg_legacy__members_birth_date": 44,
                  "relationships_stg_legacy__claims_member_id__member_id__ref_stg_legacy__members_": 242,
                  "relationships_stg_legacy__claim_lines_claim_id__claim_id__ref_stg_legacy__claims_": 312}


def judged(change=None, conditions=None, observed=None) -> dict:
    """Two equal runs with the approved values, both changed the same way, against the approved file."""
    exact = {**copy.deepcopy(BASELINE["exact"]), "conditions": {"image id": "sha256:new", "commit": "new", **BASELINE["bound_conditions"],
                                                                **(conditions or {})}}
    if change:
        change(exact)
    runs = [{"name": f"run-{n}", "passed": True, "started_at": None, "environment": {"network": f"n{n}"},
             "exact": copy.deepcopy(exact), "observed": observed or {}} for n in (1, 2)]
    return C.compare(runs, BASELINE)


class BaselineTest(unittest.TestCase):
    def test_every_value_is_there(self):
        x = BASELINE["exact"]
        self.assertEqual({k: len(v) for k, v in x.items()},
                         {"dbt coverage": 12, "dbt nodes": 402, "dbt totals": 6, "dbt warnings": 6, "fhir types": 26,
                          "generators": 30, "tables": 41, "tasks": 11})
        types = {k: v for k, v in x["fhir types"].items() if not k.startswith("(")}
        self.assertEqual((len(types), sum(types.values())), (24, 609078))
        self.assertEqual((x["fhir types"]["(types)"], x["fhir types"]["(all resources)"]), (24, 609078))
        self.assertEqual(x["dbt warnings"], KNOWN_WARNINGS)
        self.assertEqual(set(x["tasks"].values()), {0})

    def test_models_seeds_and_tests_are_counted_apart(self):
        groups = {"model": "models", "seed file": "seeds", "unit_test": "unit tests", "test": "data tests"}
        counted = {g: Counter() for g in groups.values()}
        for v in BASELINE["exact"]["dbt nodes"].values():
            kind, result = v.rsplit(": ", 1)
            counted[groups["model" if kind.endswith("model") else kind]][result] += 1
        self.assertEqual({g: d["results"] for g, d in BASELINE["dbt"].items()}, {g: dict(c) for g, c in counted.items()})
        self.assertEqual({g: d["total"] for g, d in BASELINE["dbt"].items()},
                         {"models": 73, "seeds": 4, "data tests": 319, "unit tests": 6})
        self.assertEqual(BASELINE["dbt"]["data tests"]["results"], {"PASS": 313, "WARN": 6})
        warned = {k.split(" ", 1)[1] for k, v in BASELINE["exact"]["dbt nodes"].items() if v.endswith(": WARN")}
        self.assertEqual(warned, set(KNOWN_WARNINGS))

    def test_it_is_what_the_kept_evidence_says(self):
        kept = (RECORD / "comparison.json").read_bytes()
        self.assertEqual(hashlib.sha256(kept).hexdigest(), BASELINE["origin"]["evidence"]["comparison.json sha256"])
        exact = json.loads(kept)["exact"]
        conditions = exact.pop("conditions")
        self.assertEqual(exact, BASELINE["exact"])
        self.assertEqual({k: conditions[k] for k in BASELINE["bound_conditions"]}, BASELINE["bound_conditions"])
        self.assertEqual((BASELINE["origin"]["commit"], BASELINE["origin"]["images"]["amd64"]["pdr-pipeline"]),
                         (conditions["commit"], conditions["image id"]))

    def test_it_is_for_the_pinned_upstream_and_inputs(self):
        """A new pin or input needs a new approved baseline: this fails first."""
        pin = json.loads((ROOT / "upstream.lock").read_text())["pinned"]
        inputs = json.loads((ROOT / "tools/inputs/campaign-inputs.lock.json").read_text())
        self.assertEqual(BASELINE["bound_conditions"]["upstream"], f"{pin['tag']} {pin['commit']}")
        for name, digest in BASELINE["bound_conditions"].items():
            if name.startswith("input "):
                self.assertIn(digest, json.dumps(inputs), name)
        for name, digest in BASELINE["origin"]["patches"].items():
            self.assertEqual(hashlib.sha256((ROOT / "patches/upstream" / name).read_bytes()).hexdigest(), digest, name)

    def test_no_measurement_is_held_equal(self):
        self.assertNotIn("observed", BASELINE)
        names = [f"{c} {k}" for c, v in BASELINE["exact"].items() if c != "dbt nodes" for k in v]
        self.assertEqual([n for n in names if re.search(r"second|duration|_mb$|bytes|rss|memory|cpu", n, re.IGNORECASE)], [])
        r = judged(observed={"dbt-build": {"seconds": 9999, "peak_rss_mb": 9999}})
        self.assertEqual((r["passed"], r["approved_baseline"]), (True, "equal"))

    def test_every_single_changed_missing_or_added_value_is_refused(self):
        self.assertTrue(judged()["passed"])
        for category, values in BASELINE["exact"].items():
            for key, value in values.items():  # each of the 534 values, one at a time
                other = f"{value} changed" if isinstance(value, str) else value + 1
                missing = {k: v for k, v in values.items() if k != key}
                for what, now in (("changed", {**values, key: other}), ("missing", missing)):
                    d = C.differences(BASELINE["exact"], {**BASELINE["exact"], category: now})
                    self.assertEqual({c: list(v) for c, v in d.items()}, {category: [key]}, what)

    def test_a_change_in_any_category_fails_the_comparison(self):
        for category, values in BASELINE["exact"].items():
            first = next(iter(values))
            for what, change in (("missing", lambda x: x.pop(first)), ("added", lambda x: x.update({"new": "test: PASS"}))):  # noqa: B023
                with self.subTest(category, what=what):
                    r = judged(lambda x: change(x[category]))  # noqa: B023
                    self.assertEqual((r["identical"], r["passed"], r["approved_baseline"], list(r["differences_from_approved"])),
                                     (True, False, "different", [category]))

    def test_a_known_warning_that_becomes_a_failure_or_a_pass_is_refused(self):
        node = "dbt-build not_null_stg_legacy__members_birth_date"
        for result in ("test: FAIL", "test: PASS", "test: SKIP"):
            r = judged(lambda x, v=result: x["dbt nodes"].update({node: v}))
            self.assertEqual((r["passed"], r["differences_from_approved"]), (False, {"dbt nodes": {node: ["test: WARN", result]}}))

    def test_another_version_or_input_is_refused_and_a_new_image_is_not(self):
        self.assertTrue(judged(conditions={"image id": "sha256:other", "commit": "other"})["passed"])
        for name in BASELINE["bound_conditions"]:
            r = judged(conditions={name: "other"})
            self.assertEqual((r["passed"], list(r["differences_from_approved"])), (False, ["bound conditions"]), name)


class DerivedEvidenceTest(unittest.TestCase):
    """0.8-103: a readable copy, traceable to the kept files, which are never written."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.kept = self.root / "kept"
        for n in (1, 2):
            run = write_run(self.kept / f"run-{n}", n=n)
            (run / "contract.json").write_text('{"v": "{\\"a\\":\\"<arn-1>","b":1}'.replace('","b', '",\\"b\\":\\"<arn-2>"}", "b'))
        good = self.root / "good"
        runs = []
        for n in (1, 2):
            run = write_run(good / f"run-{n}", n=n)
            (run / "contract.json").write_text(json.dumps({"v": '{"a":"<arn-1>","b":"<arn-2>"}', "b": 1}))
            runs.append(C.read_run(run))
        (self.kept / "comparison.json").write_text(json.dumps(C.compare(runs)))
        self.seal()

    def seal(self):
        names = sorted(p.relative_to(self.kept).as_posix() for p in self.kept.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
        (self.kept / "SHA256SUMS").write_text("".join(f"{D.sha256((self.kept / n).read_bytes())}  {n}\n" for n in names))

    def files(self):
        return {p.relative_to(self.kept).as_posix(): p.read_bytes() for p in self.kept.rglob("*") if p.is_file()}

    def test_only_the_lost_backslashes_come_back_and_the_kept_files_stay(self):
        before = self.files()
        self.assertRaises(ValueError, json.loads, before["run-1/contract.json"])
        r = D.derive(self.kept, self.root / "out")
        self.assertEqual(self.files(), before)
        self.assertEqual(r["changed"], ["run-1/contract.json", "run-2/contract.json"])
        for name, f in r["files"].items():
            data = (self.root / "out" / name).read_bytes()
            self.assertEqual((D.sha256(before[name]), D.sha256(data)), (f["kept_sha256"], f["derived_sha256"]))
            self.assertEqual(len(data) - len(before[name]), f["backslashes_added"])
        doc = json.loads((self.root / "out/run-1/contract.json").read_text())
        self.assertEqual(json.loads(doc["v"]), {"a": "<arn-1>", "b": "<arn-2>"})
        self.assertIn("dbt nodes", r["results_equal"])
        for line in (self.root / "out/SHA256SUMS").read_text().splitlines():
            digest, name = line.split("  ")
            self.assertEqual(D.sha256((self.root / "out" / name).read_bytes()), digest)

    def test_changed_files_other_results_and_values_left_are_refused(self):
        log = self.kept / "run-1/task-02-load-fhir.log"
        original = log.read_text()
        log.write_text(original.replace("556", "557"))
        with self.assertRaisesRegex(SystemExit, "SHA256SUMS"):
            D.derive(self.kept, self.root / "a")
        self.seal()
        with self.assertRaisesRegex(SystemExit, "other results"):
            D.derive(self.kept, self.root / "b")
        log.write_text(original + "id " + "4444" + "55556666" + "\n")
        self.seal()
        with self.assertRaisesRegex(SystemExit, "holds a value"):
            D.derive(self.kept, self.root / "c")
        log.write_text(original)
        (self.kept / "run-1/contract.json").write_text("{broken")
        self.seal()
        with self.assertRaisesRegex(SystemExit, "not JSON after the repair"):
            D.derive(self.kept, self.root / "d")

    def test_the_committed_record_matches_the_proposal(self):
        record = json.loads((RECORD / "derivation.json").read_text())
        self.assertEqual(record["of"], BASELINE["origin"]["evidence"]["SHA256SUMS of the kept files"])
        self.assertEqual(record["files"]["comparison.json"]["kept_sha256"], BASELINE["origin"]["evidence"]["comparison.json sha256"])
        self.assertEqual(set(record["results_equal"]), set(BASELINE["exact"]))
        self.assertEqual(record["changed"], ["run-1/contract.json", "run-2/contract.json"])


if __name__ == "__main__":
    unittest.main()
