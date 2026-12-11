"""The D-73 exception to the deployment guards (D-25), proposed: .github/workflows/aws-oidc-check.yml
may authenticate to AWS through OIDC, and only while it stays an authentication check. Each
negative test plants one widening of its scope and expects the repository check to refuse it."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from typing import ClassVar

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_repo", ROOT / "tools" / "checks" / "check_repo.py")
check_repo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_repo)

WORKFLOW = ROOT / check_repo.OIDC_CHECK_WORKFLOW
TEXT = WORKFLOW.read_text()


def guards(text: str, path: str = check_repo.OIDC_CHECK_WORKFLOW) -> list[str]:
    """check_guards for one file whose content is `text` (the repository file is not changed)."""
    findings = [e for e in check_repo.workflow_findings(path, text)
                if path != check_repo.OIDC_CHECK_WORKFLOW or e.rsplit(": ", 1)[1] not in check_repo.OIDC_CHECK_EXEMPT]
    if path == check_repo.OIDC_CHECK_WORKFLOW:
        findings += check_repo.oidc_check_findings(path, text)
    return findings


def replaced(old: str, new: str) -> str:
    assert old in TEXT, old
    return TEXT.replace(old, new, 1)


class ExceptionHoldsTest(unittest.TestCase):
    def test_the_committed_workflow_passes(self):
        self.assertEqual(guards(TEXT), [])

    def test_check_guards_applies_the_exception_to_the_exact_file(self):
        self.assertEqual(check_repo.check_guards([check_repo.OIDC_CHECK_WORKFLOW]), [])

    def test_same_content_under_another_name_is_refused(self):
        labels = {e.rsplit(": ", 1)[1] for e in guards(TEXT, ".github/workflows/other.yml")}
        self.assertEqual(labels, {"OIDC token permission", "AWS credentials action"})

    def test_action_pinned_to_the_campaign_template_commit(self):
        template = (ROOT / "infra/github/templates/campaign.yml").read_text()
        self.assertIn(check_repo.OIDC_CHECK_ACTION, template)
        self.assertIn(check_repo.OIDC_CHECK_ACTION, TEXT)

    def test_no_literal_role_or_account(self):
        self.assertNotRegex(TEXT, r"arn:aws")
        self.assertEqual(check_repo.sensitive_findings("w", TEXT), [])


class ScopeWideningRefusedTest(unittest.TestCase):
    MUTATIONS: ClassVar[dict[str, tuple[str, str]]] = {
        "push trigger": ("  workflow_dispatch:\n", "  workflow_dispatch:\n  push:\n    branches: [main]\n"),
        "dispatch inputs": ("  workflow_dispatch:\n", "  workflow_dispatch:\n    inputs:\n      x:\n        type: string\n"),
        "schedule": ("  workflow_dispatch:\n", "  workflow_dispatch:\n  schedule:\n    - cron: '0 * * * *'\n"),
        "workflow_call": ("  workflow_dispatch:\n", "  workflow_dispatch:\n  workflow_call:\n"),
        "checkout": ("    steps:\n", "    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n"),
        "unpinned action": ("configure-aws-credentials@dc15517bef6b1d2dbba9c6871a971c61ecfbc08e", "configure-aws-credentials@v6"),
        "another action": ("    steps:\n", "    steps:\n      - uses: some/action@0123456789012345678901234567890123456789\n"),
        "longer credentials": ("role-duration-seconds: 900", "role-duration-seconds: 3600"),
        "no duration": ("          role-duration-seconds: 900\n", ""),
        "another environment": ("environment: aws-campaign", "environment: aws-campaign-run"),
        "no environment": ("    environment: aws-campaign\n", ""),
        "any branch": ("    if: github.ref == 'refs/heads/main'\n", ""),
        "another branch": ("refs/heads/main", "refs/heads/v0.8.0-c1-smoke"),
        "account unmasked": ("mask-aws-account-id: true", "mask-aws-account-id: false"),
        "role from a variable": ("secrets.PDR_OIDC_CHECK_ROLE_ARN", "vars.AWS_ROLE_ARN"),
        "another secret": ("        env:\n", "        env:\n          X: ${{ secrets.OTHER }}\n"),
        "other region": ("aws-region: us-east-1", "aws-region: us-west-2"),
        "retries": ("          retry-max-attempts: 1\n", "          retry-max-attempts: 12\n"),
        "long timeout": ("timeout-minutes: 5", "timeout-minutes: 30"),
        "second AWS call": ("          case \"$arn\" in\n", "          aws s3 ls\n          case \"$arn\" in\n"),
        "provisioning call": ("          case \"$arn\" in\n", "          aws ecr create-repository --repository-name x\n          case \"$arn\" in\n"),
        "terraform": ("          case \"$arn\" in\n", "          terraform version\n          case \"$arn\" in\n"),
        "interpreter": ("          case \"$arn\" in\n", "          python3 -c 'import boto3'\n          case \"$arn\" in\n"),
        "shell -c": ("          case \"$arn\" in\n", "          bash -c 'true'\n          case \"$arn\" in\n"),
        "curl": ("          case \"$arn\" in\n", "          curl -s https://example.org\n          case \"$arn\" in\n"),
        "identity printed": ("          case \"$arn\" in\n", "          echo \"$arn\"\n          case \"$arn\" in\n"),
        "identity to the summary": ("          case \"$arn\" in\n", "          printf 'ok' >> \"$GITHUB_STEP_SUMMARY\"\n          case \"$arn\" in\n"),
        "workflow command": ("          case \"$arn\" in\n", "          echo \"::debug::x\"\n          case \"$arn\" in\n"),
        "tracing": ("        run: |\n", "        run: |\n          set -x\n"),
        "credentials as outputs": ("          retry-max-attempts: 1\n", "          retry-max-attempts: 1\n          output-credentials: true\n"),
        "role chaining": ("          retry-max-attempts: 1\n", "          retry-max-attempts: 1\n          role-chaining: true\n"),
        "artifact": ("              exit 1\n              ;;\n          esac\n",
                     "              exit 1\n              ;;\n          esac\n      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9\n"),
        "write permission": ("      id-token: write", "      id-token: write\n      contents: write"),
        "top-level permissions": ("permissions: {}", "permissions:\n  contents: read"),
        "second job": ("jobs:\n", "jobs:\n  other:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: echo hi\n"),
        "terraform apply": ("          case \"$arn\" in\n", "          terraform apply -auto-approve\n          case \"$arn\" in\n"),
    }

    def test_each_widening_is_refused(self):
        for name, (old, new) in self.MUTATIONS.items():
            with self.subTest(mutation=name):
                self.assertNotEqual(guards(replaced(old, new)), [], name)

    def test_comments_cannot_satisfy_a_rule(self):
        text = replaced("          role-duration-seconds: 900\n", "          # role-duration-seconds: 900\n")
        self.assertTrue(any("900-second" in f for f in guards(text)))


if __name__ == "__main__":
    unittest.main()


class EnvironmentConfinementTest(unittest.TestCase):
    """Each AWS environment is used only by the workflows its role trusts (D-73, V-1 fallback)."""

    def test_committed_workflows_respect_the_map(self):
        files = [str(p.relative_to(ROOT)) for p in (ROOT / ".github/workflows").glob("*.yml")]
        self.assertEqual([e for e in check_repo.check_guards(files) if "environment" in e], [])

    def test_campaign_template_respects_the_map_in_place(self):
        text = (ROOT / "infra/github/templates/campaign.yml").read_text()
        self.assertEqual(check_repo.environment_findings(".github/workflows/campaign.yml", text), [])

    def test_reserved_environment_in_another_workflow_is_refused(self):
        for env in check_repo.AWS_ENVIRONMENTS:
            with self.subTest(env=env):
                for text in (f"    environment: {env}\n", f"    environment:\n      name: {env}\n"):
                    self.assertEqual(len(check_repo.environment_findings(".github/workflows/ci.yml", text)), 1)

    def test_unknown_aws_environment_is_refused(self):
        self.assertEqual(len(check_repo.environment_findings(".github/workflows/campaign.yml", "    environment: aws-prod\n")), 1)

    def test_the_check_cannot_use_another_aws_environment(self):
        self.assertEqual(len(check_repo.environment_findings(check_repo.OIDC_CHECK_WORKFLOW, "    environment: aws-campaign-run\n")), 1)
