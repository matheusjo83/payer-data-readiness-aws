"""Study for 0.8-100 (D-111): the canonical form drops the order of equal counts and nothing else."""

from __future__ import annotations

import copy
import json
import random
import tempfile
import unittest
from pathlib import Path

from tools.targeted import canonical as K

ROOT = Path(__file__).resolve().parents[1]
REL = "fhir_validation_carin-bb/summary.json"
DOC = {"validator_version": "6.9.4", "by_resource": {"Coverage": {"validated": 20, "resources_with_errors": 0}},
       "packages_loaded": ["a", "b"],
       "top_messages": [{"resource": r, "severity": s, "message": m, "count": n} for r, s, m, n in (
           ("EOB", "warning", "first", 9), ("EOB", "warning", "m1", 5), ("Coverage", "error", "m2", 5),
           ("EOB", "error", "m1", 5), ("Patient", "information", "last", 1))]}


def leaves(v, path=()):
    if isinstance(v, (dict, list)):
        for k, x in v.items() if isinstance(v, dict) else enumerate(v):
            yield from leaves(x, (*path, k))
    else:
        yield path, v


class CanonicalTest(unittest.TestCase):
    def found(self, other, ref=DOC, rel=REL, canon=True) -> list[str]:
        """The official comparison of two reports, on canonical copies."""
        with tempfile.TemporaryDirectory() as t:
            for side, doc in (("a", ref), ("b", other)):
                p = Path(t, side, rel)
                p.parent.mkdir(parents=True)
                p.write_text(json.dumps(doc))
            return K.differences(Path(t, "a"), Path(t, "b"), {}, canon=canon)

    def changed(self, edit) -> dict:
        doc = copy.deepcopy(DOC)
        edit(doc["top_messages"])
        return doc

    # Positive: the same content.

    def test_ties_in_any_order_are_the_same_result(self):
        rng = random.Random(1)
        for _ in range(20):
            ties = DOC["top_messages"][1:4]
            rng.shuffle(ties)
            other = {**DOC, "top_messages": [DOC["top_messages"][0], *ties, DOC["top_messages"][4]]}
            self.assertEqual(self.found(other), [])
        swapped = self.changed(lambda m: m.insert(1, m.pop(3)))
        self.assertTrue(self.found(swapped, canon=False))  # what the matrix reports today
        self.assertEqual(self.found(swapped), [])

    # Negative: real differences.

    def test_every_single_changed_value_is_found(self):
        paths = list(leaves(DOC))
        self.assertEqual(len(paths), 25)
        for path, value in paths:
            with self.subTest(path):
                doc = copy.deepcopy(DOC)
                node = doc
                for k in path[:-1]:
                    node = node[k]
                node[path[-1]] = value + 1 if isinstance(value, int) else value + "x"
                self.assertTrue(self.found(doc))

    def test_messages_missing_added_repeated_or_replaced_are_found(self):
        edits = {"missing in a tie": lambda m: m.pop(2), "missing at the end": lambda m: m.pop(),
                 "added to a tie": lambda m: m.insert(2, {**m[1], "message": "new"}), "repeated": lambda m: m.insert(1, dict(m[1])),
                 "one repeated in place of another": lambda m: m.__setitem__(2, dict(m[1])),
                 "a count moved between messages": lambda m: (m[1].update(count=6), m[2].update(count=4)),
                 "severities exchanged in a tie": lambda m: (m[1].update(severity="error"), m[3].update(severity="warning"), m[2].update(severity="warning"))}
        for name, edit in edits.items():
            with self.subTest(name):
                self.assertTrue(self.found(self.changed(edit)))

    def test_an_order_with_a_meaning_still_counts(self):
        self.assertTrue(self.found(self.changed(lambda m: m.insert(0, m.pop()))))  # not by descending count
        self.assertTrue(self.found({**DOC, "packages_loaded": ["b", "a"]}))  # another list
        self.assertTrue(self.found(self.changed(lambda m: m.insert(1, m.pop(3))), rel="other/summary.json"))  # another report

    def test_a_tie_cut_by_the_list_limit_is_a_difference(self):
        """Upstream keeps the first 60: which messages of the last tie are listed may differ. That is not hidden."""
        self.assertTrue(self.found(self.changed(lambda m: m.__setitem__(4, {**m[4], "message": "another with count 1"}))))

    def test_the_official_comparison_does_not_use_it(self):
        for p in (ROOT / "tools/equivalence").glob("*.py"):
            self.assertNotIn("targeted", p.read_text())


if __name__ == "__main__":
    unittest.main()
