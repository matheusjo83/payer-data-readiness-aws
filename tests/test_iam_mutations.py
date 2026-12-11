"""The mutation list of tools/checks/iam_mutations.py stays applicable to the current Terraform.

The mutation runs themselves need Terraform (tools/terraform/install.sh); this check needs only
the standard library, so CI notices when a refactoring leaves a mutation pointing at nothing.
"""

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("iam_mutations", ROOT / "tools" / "checks" / "iam_mutations.py")
iam_mutations = importlib.util.module_from_spec(spec)
sys.modules["iam_mutations"] = iam_mutations  # dataclasses resolve their module by name
spec.loader.exec_module(iam_mutations)


class MutationListTest(unittest.TestCase):
    def test_every_mutation_applies_exactly_once(self):
        self.assertEqual(iam_mutations.check_applicable(), [])

    def test_covers_each_safeguard(self):
        prefixes = {m.name.split("-")[0] for m in iam_mutations.MUTATIONS}
        self.assertTrue({"g1", "g2", "d1", "d2", "a70", "a71"} <= prefixes)

    def test_mutations_weaken_something(self):
        for m in iam_mutations.MUTATIONS:
            self.assertNotEqual(m.old, m.new, m.name)


if __name__ == "__main__":
    unittest.main()
