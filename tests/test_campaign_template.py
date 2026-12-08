"""OIDC deploy workflow template (0.4-02, 0.4-07; D-38): never runnable where it is, and when
it is moved into place at v0.8.0 its OIDC jobs run only in the protected environment the deploy
role trusts, after preflight and the release gate check; export, destroy and audit run whatever
happened. Structure checks need PyYAML (the `adapters` CI job); the rest is standard library."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "checks"))
import check_repo

TEMPLATE = ROOT / "infra/github/templates/campaign.yml"
try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


def trusted_environment() -> str:
    text = (ROOT / "infra/terraform/modules/iam-guardrails/variables.tf").read_text()
    block = text[text.index('variable "github_environment"'):]
    return re.search(r'default\s*=\s*"([^"]+)"', block).group(1)


class TemplateGuardTest(unittest.TestCase):
    def test_not_in_a_workflow_directory(self):
        self.assertNotIn(".github", TEMPLATE.parts)
        self.assertFalse(list((ROOT / ".github/workflows").glob("campaign*")))

    def test_repository_check_would_refuse_it_in_place(self):
        found = check_repo.workflow_findings(".github/workflows/campaign.yml", TEMPLATE.read_text())
        labels = {f.rsplit(": ", 1)[1] for f in found}
        self.assertEqual(labels, {"OIDC token permission", "AWS credentials action"})

    def test_no_literal_role_or_account(self):
        text = TEMPLATE.read_text()
        self.assertNotRegex(text, r"arn:aws")
        self.assertEqual(check_repo.sensitive_findings("t", text), [])
        for m in re.finditer(r"role-to-assume:\s*(.+)", text):
            self.assertEqual(m.group(1).strip(), "${{ vars.PDR_DEPLOY_ROLE_ARN }}")

    def test_actions_pinned_by_commit(self):
        for ref in re.findall(r"uses:\s*(\S+)", TEMPLATE.read_text()):
            self.assertRegex(ref, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")


@unittest.skipIf(yaml is None, "PyYAML not installed")
class TemplateStructureTest(unittest.TestCase):
    def setUp(self):
        self.wf = yaml.safe_load(TEMPLATE.read_text())
        self.jobs = self.wf["jobs"]

    def needs(self, job: str) -> set[str]:
        n = self.jobs[job].get("needs", [])
        direct = {n} if isinstance(n, str) else set(n)
        return direct.union(*(self.needs(d) for d in direct)) if direct else set()

    def test_oidc_jobs_run_in_the_trusted_environment_after_preflight(self):
        env = trusted_environment()
        oidc = [j for j, d in self.jobs.items() if (d.get("permissions") or {}).get("id-token") == "write"]
        self.assertEqual(set(oidc), {"deploy", "smoke", "benchmark", "export", "destroy", "audit"})
        for j in oidc:
            self.assertEqual(self.jobs[j].get("environment"), env, j)
            self.assertIn("preflight", self.needs(j), j)
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertNotIn("id-token", self.jobs["preflight"].get("permissions") or {})
        steps = " ".join(s.get("run", "") for s in self.jobs["preflight"]["steps"])
        self.assertIn("tools/release/gate.py", steps)

    def test_export_destroy_audit_always_run_in_order(self):
        for j in ("export", "destroy", "audit"):
            self.assertIn("always()", self.jobs[j]["if"], j)
        self.assertIn("export", self.needs("destroy"))
        self.assertIn("destroy", self.needs("audit"))
        self.assertIn("benchmark", self.needs("export"))


if __name__ == "__main__":
    unittest.main()
