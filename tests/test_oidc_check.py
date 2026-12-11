"""The D-73 authentication check (`.github/workflows/aws-oidc-check.yml`) was the only exception to
the deployment guards (D-25). It did its job (V-1, run 48700735970,
docs/evidence/v0.8.0/v1-oidc-check.md) and was retired with the temporary role (backlog 0.8-03,
document 17, section 11.6). These tests keep the exception from coming back, and keep each AWS
environment confined to the workflows its role trusts."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_repo", ROOT / "tools" / "checks" / "check_repo.py")
check_repo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_repo)

RETIRED = ".github/workflows/aws-oidc-check.yml"
AUTHENTICATING = (
    "permissions:\n"
    "  id-token: write\n"
    "jobs:\n"
    "  authenticate:\n"
    "    steps:\n"
    "      - uses: aws-actions/configure-aws-credentials@dc15517bef6b1d2dbba9c6871a971c61ecfbc08e\n"
)


class ExceptionRetiredTest(unittest.TestCase):
    def test_the_workflow_is_gone(self):
        self.assertFalse((ROOT / RETIRED).exists())

    def test_the_exception_is_gone_from_the_check(self):
        for name in ("OIDC_CHECK_WORKFLOW", "OIDC_CHECK_EXEMPT", "oidc_check_findings"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(check_repo, name))

    def test_authentication_under_the_retired_name_is_refused(self):
        labels = {e.rsplit(": ", 1)[1] for e in check_repo.workflow_findings(RETIRED, AUTHENTICATING)}
        self.assertEqual(labels, {"OIDC token permission", "AWS credentials action"})

    def test_the_retired_name_has_no_aws_environment(self):
        for env in check_repo.AWS_ENVIRONMENTS:
            with self.subTest(env=env):
                self.assertEqual(len(check_repo.environment_findings(RETIRED, f"    environment: {env}\n")), 1)

    def test_aws_campaign_is_reserved_for_the_campaign(self):
        self.assertEqual(check_repo.AWS_ENVIRONMENTS["aws-campaign"], {"campaign.yml"})


class EnvironmentConfinementTest(unittest.TestCase):
    """Each AWS environment is used only by the workflows its role trusts (D-73, V-1 fallback)."""

    def test_committed_workflows_respect_the_map(self):
        files = [str(p.relative_to(ROOT)) for p in (ROOT / ".github/workflows").glob("*.yml")]
        self.assertEqual([e for e in check_repo.check_guards(files) if "environment" in e], [])

    def test_no_committed_workflow_authenticates_to_aws(self):
        files = [str(p.relative_to(ROOT)) for p in (ROOT / ".github/workflows").glob("*.y*ml")]
        self.assertEqual(check_repo.check_guards(files), [])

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


if __name__ == "__main__":
    unittest.main()
