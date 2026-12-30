"""Unit tests of tools/checks/check_repo.py: each check must fire on a planted example."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_repo", ROOT / "tools" / "checks" / "check_repo.py")
check_repo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_repo)


class LinkTest(unittest.TestCase):
    def test_existing_and_external_links_pass(self):
        text = ("[a](05-approvals.md) [b](adr/README.md#section) [c](https://example.org/x) "
                "[d](#local) [e](mailto:x@example.org) [f](adr/)")
        self.assertEqual(check_repo.broken_links("docs/status.md", text), [])

    def test_broken_link_found(self):
        errs = check_repo.broken_links("docs/status.md", "line\nsee [x](no-such-file.md#a)")
        self.assertEqual(len(errs), 1)
        self.assertIn("docs/status.md:2", errs[0])

    def test_code_blocks_ignored(self):
        self.assertEqual(check_repo.broken_links("README.md", "```\n[x](missing.md)\n```"), [])


class SensitiveTest(unittest.TestCase):
    def test_planted_values_found(self):
        planted = {
            "account": "account " + "1234" * 3,
            "arn": "arn:" + "aws:iam::" + "123456789" + "012:role/x",
            "arn-literal": "arn:" + "aws:ecs:us-east-1:" + "acct:cluster/x",
            "key": "AKIA" + "ABCDEFGHIJKLMNOP",
            "secret": "aws_secret_access_key" + " = x",
            "rds": "db1.abc123." + "us-east-1.rds.amazonaws.com",
            "api": "abcd.execute-api." + "us-east-1.amazonaws.com",
        }
        for name, line in planted.items():
            with self.subTest(name=name):
                found = check_repo.sensitive_findings("f.md", line)
                if name.startswith("arn"):
                    self.assertTrue(any("ARN" in f for f in found), line)
                else:
                    self.assertEqual(len(found), 1, line)

    def test_arn_templates_pass(self):
        for line in ('"arn:aws:s3:::pdr-*"', '"arn:aws:iam::${var.account_id}:policy/pdr/x"',
                     '"arn:aws:iam::' + "1" * 12 + ':role/pdr/x"', '"arn:${local.p}:ecs:us-east-1:x:y"'):
            with self.subTest(line=line):
                self.assertEqual(check_repo.sensitive_findings("f.tf", line), [])

    def test_ordinary_text_passes(self):
        text = ("Price 0.04048 per vCPU-hour; SKU 8VCNEHQMSCQS4P39; 1234567890123 is 13 digits; "
                "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json; "
                "commit fb4d00535af4422fb8297bc9f24aa3a24bcc0dd8")
        self.assertEqual(check_repo.sensitive_findings("f.md", text), [])


class PlaceholderTest(unittest.TestCase):
    def test_documented_placeholders_allowed(self):
        for v in ("1" * 12, "2" * 12):
            self.assertEqual(check_repo.sensitive_findings("t.tftest.hcl", f'account_id = "{v}"'), [])

    def test_other_repeated_digits_still_found(self):
        for v in ("3" * 12, "1" * 11 + "2", "2" * 11 + "1"):
            self.assertEqual(len(check_repo.sensitive_findings("t.tf", f'"{v}"')), 1, v)


class GuardTest(unittest.TestCase):
    def test_forbidden_workflow_lines(self):
        for line in ("run: terraform apply -auto-approve", "run: terraform -chdir=x plan -out p",
                     "  id-token: write", "uses: aws-actions/configure-aws-credentials@abc"):
            with self.subTest(line=line):
                self.assertEqual(len(check_repo.workflow_findings("w.yml", line)), 1)

    def test_allowed_workflow_lines(self):
        text = "run: terraform test\nrun: tools/terraform/check.sh\n# terraform apply is never run here\nid-token: none"
        self.assertEqual(check_repo.workflow_findings("w.yml", text), [])

    def test_backend_identifiers_refused(self):
        bad = 'terraform {\n  backend "s3" {\n    bucket = "x"\n    use_lockfile = true\n  }\n}'
        self.assertEqual(len(check_repo.backend_findings("v.tf", bad)), 1)
        good = 'terraform {\n  backend "s3" {\n    use_lockfile = true\n    encrypt      = true\n  }\n}'
        self.assertEqual(check_repo.backend_findings("v.tf", good), [])


class AslTest(unittest.TestCase):
    @staticmethod
    def doc(**over):
        base = {"StartAt": "A", "TimeoutSeconds": 600, "States": {
            "A": {"Type": "Task", "Resource": "arn:aws:states:::ecs:runTask.sync", "TimeoutSeconds": 60,
                  "Retry": [{"ErrorEquals": ["States.ALL"], "MaxAttempts": 2}], "Next": "B"},
            "B": {"Type": "Succeed"}}}
        base.update(over)
        return json.dumps(base)

    def test_valid_definition(self):
        self.assertEqual(check_repo.asl_findings("m.asl.json", self.doc()), [])

    def test_fixture_is_valid(self):
        fixture = ROOT / "infra/terraform/modules/step-functions/tests/fixtures/example.asl.json"
        self.assertEqual(check_repo.asl_findings("fixture", fixture.read_text()), [])

    def test_missing_global_timeout(self):
        d = json.loads(self.doc()); del d["TimeoutSeconds"]
        self.assertEqual(len(check_repo.asl_findings("m", json.dumps(d))), 1)

    def test_nested_task_without_timeout(self):
        nested = {"Type": "Parallel", "End": True, "Branches": [{"StartAt": "X", "States": {
            "X": {"Type": "Task", "Resource": "arn:aws:states:::lambda:invoke", "End": True}}}]}
        d = json.loads(self.doc()); d["States"]["B"] = nested
        found = check_repo.asl_findings("m", json.dumps(d))
        self.assertEqual(len(found), 1)
        self.assertIn("branch0/X", found[0])

    def test_default_retry_attempts_are_three(self):
        d = json.loads(self.doc()); d["States"]["A"]["Retry"] = [{"ErrorEquals": ["States.ALL"]}]
        self.assertEqual(len(check_repo.asl_findings("m", json.dumps(d))), 1)

    def test_unknown_transition(self):
        d = json.loads(self.doc()); d["States"]["A"]["Next"] = "Nowhere"
        self.assertEqual(len(check_repo.asl_findings("m", json.dumps(d))), 1)


class TreeTest(unittest.TestCase):
    def test_repository_is_clean(self):
        files = check_repo.tracked_files()
        self.assertGreater(len(files), 0)
        self.assertEqual(check_repo.check_json(files) + check_repo.check_links(files)
                         + check_repo.check_sensitive(files) + check_repo.check_guards(files), [])



class DeadTestsTest(unittest.TestCase):
    def test_no_test_is_written_inside_the_main_block(self):
        """Two suites had tests indented under `if __name__ == "__main__"`: they never ran (found in D-125)."""
        import ast
        for path in sorted((ROOT / "tests").rglob("test_*.py")):
            for node in ast.parse(path.read_text()).body:
                if isinstance(node, ast.If) and "__main__" in ast.dump(node.test):
                    inside = [n.name for n in ast.walk(node) if isinstance(n, ast.FunctionDef)]
                    self.assertEqual(inside, [], path.name)


if __name__ == "__main__":
    unittest.main()
