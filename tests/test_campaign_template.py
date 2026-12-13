"""OIDC deploy workflow template (0.4-02, 0.4-07; D-38): never runnable where it is, and when
it is moved into place at v0.8.0 each OIDC job runs in the environment its role trusts (D-73
proposed: deploy, run, cleanup and audit), after preflight and the release gate check, with the
role ARN from a secret; export, destroy and audit run whatever happened. Structure checks need PyYAML (the `adapters` CI job); the rest is standard library."""

from __future__ import annotations

import json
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


def trusted_environments() -> dict[str, str]:
    """The environment of each responsibility, from the module's default (variables.tf)."""
    text = (ROOT / "infra/terraform/modules/iam-guardrails/variables.tf").read_text()
    block = text[text.index('variable "github_environments"'):]
    block = block[block.index("default = {"):block.index("}", block.index("default = {"))]
    return dict(re.findall(r'(\w+)\s*=\s*"([^"]+)"', block))


# Job -> (responsibility in github_environments, secret holding the role ARN).
JOB_ROLES = {
    "deploy": ("deploy", "PDR_DEPLOY_ROLE_ARN"),
    "smoke": ("run", "PDR_RUN_ROLE_ARN"),
    "benchmark": ("run", "PDR_RUN_ROLE_ARN"),
    "export": ("run", "PDR_RUN_ROLE_ARN"),
    "destroy": ("cleanup", "PDR_CLEANUP_ROLE_ARN"),
    "audit": ("audit", "PDR_AUDIT_ROLE_ARN"),
    "reconcile": ("cleanup", "PDR_CLEANUP_ROLE_ARN"),  # A-78: the audit role is read only
}


class TemplateGuardTest(unittest.TestCase):
    def test_not_in_a_workflow_directory(self):
        """The active campaign.yml, when present, is either the byte-for-byte copy of the A1b
        validation-only workflow (D-86) or, from O-3, the byte-for-byte copy of this template accepted
        by check_repo's activation exception with its manifest (ADR 0011). Nothing else."""
        self.assertNotIn(".github", TEMPLATE.parts)
        active = sorted(p.name for p in (ROOT / ".github/workflows").glob("campaign*"))
        self.assertIn(active, ([], ["campaign.yml"]))
        if active:
            data = (ROOT / ".github/workflows/campaign.yml").read_bytes()
            if data == TEMPLATE.read_bytes():
                self.assertEqual(check_repo.activation_exception(".github/workflows/campaign.yml"), "")
            else:
                self.assertEqual(data, (ROOT / "infra/github/validation/campaign.yml").read_bytes())

    def test_repository_check_would_refuse_it_in_place(self):
        found = check_repo.workflow_findings(".github/workflows/campaign.yml", TEMPLATE.read_text())
        labels = {f.rsplit(": ", 1)[1] for f in found}
        self.assertEqual(labels, {"OIDC token permission", "AWS credentials action"})
        manifest = json.loads((ROOT / "infra/github/validation/approved.json").read_text())
        source = (ROOT / "infra/github/validation/campaign.yml").read_bytes()
        self.assertTrue(check_repo.a1b_activation_refusal(".github/workflows/campaign.yml", TEMPLATE.read_bytes(),
                                                          manifest, source), "the A1b exception never covers it")

    def test_no_literal_role_or_account(self):
        text = TEMPLATE.read_text()
        self.assertNotRegex(text, r"arn:aws")
        self.assertEqual(check_repo.sensitive_findings("t", text), [])
        self.assertNotIn("vars.", text, "a variable prints its value in the log; ARNs and the account ID are secrets")
        for m in re.finditer(r"role-to-assume:\s*(.+)", text):
            self.assertRegex(m.group(1).strip(), r"^\$\{\{ secrets\.PDR_(DEPLOY|CLEANUP|RUN|AUDIT)_ROLE_ARN \}\}$")
        self.assertEqual(text.count("mask-aws-account-id: true"), text.count("role-to-assume:"))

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
        envs = trusted_environments()
        oidc = [j for j, d in self.jobs.items() if (d.get("permissions") or {}).get("id-token") == "write"]
        self.assertEqual(set(oidc), set(JOB_ROLES))
        for j in oidc:
            responsibility, secret = JOB_ROLES[j]
            self.assertEqual(self.jobs[j].get("environment"), envs[responsibility], j)
            self.assertIn("preflight", self.needs(j), j)
            creds = [s for s in self.jobs[j]["steps"] if "configure-aws-credentials" in s.get("uses", "")]
            self.assertEqual(len(creds), 1, j)
            self.assertEqual(creds[0]["with"]["role-to-assume"], f"${{{{ secrets.{secret} }}}}", j)
        # The deploy environment (with the owner as required reviewer) is used by the deploy job alone.
        self.assertEqual([j for j in oidc if self.jobs[j]["environment"] == envs["deploy"]], ["deploy"])
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertNotIn("id-token", self.jobs["preflight"].get("permissions") or {})
        # The preflight reads the account ID from its own environment, which no role trusts.
        self.assertEqual(self.jobs["preflight"].get("environment"), "aws-preflight")
        self.assertNotIn("aws-preflight", trusted_environments().values())
        steps = " ".join(s.get("run", "") for s in self.jobs["preflight"]["steps"])
        self.assertIn("tools/release/gate.py", steps)

    def test_f13_every_role_job_installs_the_hash_pinned_sdk_before_credentials(self):
        """F-13 (0.8-20): campaign.py's `aws` backend imports boto3, which setup-python does not ship."""
        install = ("python -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps "
                   "-r tools/requirements-aws.txt")
        for j, d in self.jobs.items():
            steps = d["steps"]
            cred = [i for i, s in enumerate(steps) if "configure-aws-credentials" in s.get("uses", "")]
            runs_controller = [i for i, s in enumerate(steps) if re.search(r"campaign\.py (?!preflight|report)",
                                                                           s.get("run", ""))]
            inst = [i for i, s in enumerate(steps) if install in s.get("run", "")]
            if cred or runs_controller:
                self.assertTrue(inst, f"{j}: no hash-pinned SDK install")
                self.assertLess(inst[0], min(cred + runs_controller), f"{j}: install after the credentials")
            for s in steps:
                for line in s.get("run", "").splitlines():
                    if "pip install" in line:
                        self.assertEqual(line.strip(), install, f"{j}: unpinned install: {line.strip()}")

    def test_each_job_fits_in_one_role_session(self):
        # Role sessions last at most 3600 s (max_session_duration, modules/iam-guardrails). Each OIDC
        # job assumes its own credentials, so export, destroy and audit never depend on an earlier
        # job's session. Benchmark is the documented exception: its refresh is required before C2 (R4).
        for j, d in self.jobs.items():
            if (d.get("permissions") or {}).get("id-token") != "write":
                continue
            creds = next(s for s in d["steps"] if "configure-aws-credentials" in s.get("uses", ""))
            self.assertEqual(int(creds["with"]["role-duration-seconds"]), 3600, j)
            if j == "benchmark":
                continue
            self.assertLessEqual(d["timeout-minutes"], 55, j)

    def test_cleanup_never_waits_for_the_deploy_reviewer(self):
        envs = trusted_environments()
        for j in ("destroy", "audit", "export"):
            self.assertNotEqual(self.jobs[j]["environment"], envs["deploy"], j)

    def test_export_destroy_audit_always_run_in_order(self):
        for j in ("export", "destroy", "audit"):
            self.assertIn("always()", self.jobs[j]["if"], j)
        self.assertIn("export", self.needs("destroy"))
        self.assertIn("destroy", self.needs("audit"))
        self.assertIn("benchmark", self.needs("export"))

    def test_a77_run_jobs_get_the_lease_window_from_deploy(self):
        self.assertIn("lease_valid_until", self.jobs["deploy"]["outputs"])
        for j in ("smoke", "export"):
            step = next(s for s in self.jobs[j]["steps"] if "campaign.py" in s.get("run", ""))
            self.assertEqual(step["env"]["LEASE_VALID_UNTIL"], "${{ needs.deploy.outputs.lease_valid_until }}", j)
            self.assertIn('--lease-valid-until "$LEASE_VALID_UNTIL"', step["run"], j)

    def test_a78_reconcile_after_an_unconfirmed_audit_then_the_report(self):
        r = self.jobs["reconcile"]
        self.assertIn("audit", self.needs("reconcile"))
        self.assertIn("needs.audit.result != 'success'", r["if"])
        self.assertIn("always()", r["if"])
        step = next(s for s in r["steps"] if "campaign.py reconcile" in s.get("run", ""))
        self.assertEqual(step["env"]["AUDIT_RESULT"], "${{ needs.audit.result }}")
        rep = self.jobs["report"]
        self.assertTrue({"audit", "reconcile"} <= self.needs("report"))
        self.assertIn("always()", rep["if"])
        self.assertNotIn("id-token", rep.get("permissions") or {})
        self.assertFalse([s for s in rep["steps"] if "configure-aws-credentials" in s.get("uses", "")])
        self.assertFalse([s for s in self.jobs["audit"]["steps"] if "campaign.py report" in s.get("run", "")],
                         "the report waits for the reconcile job")

    def test_second_execution_inputs(self):
        inputs = self.wf[True]["workflow_dispatch"]["inputs"] if True in self.wf else self.wf["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["execution"]["options"], ["1", "2"])  # a third is a retry: new authorization
        self.assertEqual(inputs["execution"]["default"], "1")
        pre = self.jobs["preflight"]
        self.assertEqual(pre["permissions"], {"contents": "read", "actions": "read"})
        downloads = [s for s in pre["steps"] if "download-artifact" in s.get("uses", "")]
        self.assertEqual(len(downloads), 2)
        for s in downloads:
            self.assertIn("inputs.execution == '2'", s["if"])
            self.assertEqual(s["with"]["run-id"], "${{ inputs.previous_run_id }}")
        run = next(s for s in pre["steps"] if "campaign.py preflight" in s.get("run", ""))
        self.assertIn('--execution "$EXECUTION"', run["run"])
        self.assertNotIn("${{", run["run"])  # inputs reach the script through the environment only


if __name__ == "__main__":
    unittest.main()
