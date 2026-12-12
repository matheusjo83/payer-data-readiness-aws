"""OIDC deploy workflow template (0.4-02, 0.4-07; D-38): never runnable where it is, and when
it is moved into place at v0.8.0 each OIDC job runs in the environment its role trusts (D-73
proposed: deploy, run, cleanup and audit), after preflight and the release gate check, with the
role ARN from a secret; export, destroy and audit run whatever happened. Structure checks need PyYAML (the `adapters` CI job); the rest is standard library."""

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
    # D-85 (option B): A1b, the GitHub roles on the state bucket, no deployment.
    "a1b-deploy": ("deploy", "PDR_DEPLOY_ROLE_ARN"),
    "a1b-cleanup": ("cleanup", "PDR_CLEANUP_ROLE_ARN"),
    "a1b-run": ("run", "PDR_RUN_ROLE_ARN"),
    "a1b-audit": ("audit", "PDR_AUDIT_ROLE_ARN"),
}
CAMPAIGN_JOBS = ("deploy", "smoke", "benchmark", "export", "destroy", "audit", "reconcile", "report")
A1B_JOBS = ("a1b-deploy", "a1b-cleanup", "a1b-run", "a1b-audit")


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
        # The deploy environment (with the owner as required reviewer) is used by the deploy job and,
        # in mode a1b-validation only, by A1b's deploy-role job (the same reviewer approves it).
        self.assertEqual([j for j in oidc if self.jobs[j]["environment"] == envs["deploy"]], ["deploy", "a1b-deploy"])
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertNotIn("id-token", self.jobs["preflight"].get("permissions") or {})
        # The preflight reads the account ID from its own environment, which no role trusts.
        self.assertEqual(self.jobs["preflight"].get("environment"), "aws-preflight")
        self.assertNotIn("aws-preflight", trusted_environments().values())
        steps = " ".join(s.get("run", "") for s in self.jobs["preflight"]["steps"])
        self.assertIn("tools/release/gate.py", steps)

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

    def test_d85_modes_never_mix(self):
        inputs = self.wf[True]["workflow_dispatch"]["inputs"] if True in self.wf else self.wf["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["mode"]["options"], ["campaign", "a1b-validation"])
        self.assertEqual(inputs["mode"]["default"], "campaign")
        self.assertEqual(set(self.jobs), {"preflight", *CAMPAIGN_JOBS, *A1B_JOBS})
        # Every campaign job is gated on mode campaign (defense in depth: they also need deploy).
        for j in CAMPAIGN_JOBS:
            self.assertIn("inputs.mode == 'campaign'", self.jobs[j]["if"], j)
        # Every A1b job is gated on its mode and on main, and never touches the campaign machinery.
        for j in A1B_JOBS:
            d = self.jobs[j]
            self.assertIn("inputs.mode == 'a1b-validation'", d["if"], j)
            self.assertIn("github.ref == 'refs/heads/main'", d["if"], j)
            self.assertNotIn("deploy", self.needs(j) - set(A1B_JOBS) - {"preflight"}, j)
            runs = " ".join(st.get("run", "") for st in d["steps"])
            self.assertNotIn("campaign.py", runs, j)
            self.assertNotIn("terraform", runs, j)
            self.assertIn(f"a1b_roles.py role --role {j[4:]} ", runs, j)
            names = [st.get("name", st.get("uses", "")) for st in d["steps"]]
            creds = next(i for i, st in enumerate(d["steps"]) if "configure-aws-credentials" in st.get("uses", ""))
            pip = next(i for i, n in enumerate(names) if n.startswith("boto3"))
            self.assertLess(pip, creds, f"{j}: dependencies are installed before any credential")
            up = next(st for st in d["steps"] if "upload-artifact" in st.get("uses", ""))
            self.assertEqual(up["with"]["path"], "publish/", j)
            self.assertIn("tools/security/sanitize.py publish", runs, j)
            self.assertEqual(d["timeout-minutes"], 15, j)
        # Serial: deploy, cleanup (takes deploy's released lease), run, audit (reads it).
        self.assertIn("a1b-deploy", self.needs("a1b-cleanup"))
        self.assertIn("a1b-cleanup", self.needs("a1b-run"))
        self.assertIn("a1b-run", self.needs("a1b-audit"))

    def test_d85_preflight_in_a1b_mode(self):
        pre = self.jobs["preflight"]
        self.assertEqual(pre["steps"][2]["name"], "Mode guard (before anything else)")
        self.assertIn('[ "$CAMPAIGN" = "A1b" ]', pre["steps"][2]["run"])
        for st in pre["steps"]:
            run = st.get("run", "")
            if "gate.py" in run or "campaign.py preflight" in run:
                self.assertIn("inputs.mode == 'campaign'", st["if"])
        plan = next(st for st in pre["steps"] if "a1b_roles.py plan" in st.get("run", ""))
        self.assertEqual(plan["if"], "inputs.mode == 'a1b-validation'")
        # The account hash is a job output (a 12-digit number's hash can be enumerated), never an artifact.
        self.assertEqual(pre["outputs"]["account_sha256"], "${{ steps.a1b-plan.outputs.account_sha256 }}")
        for j in A1B_JOBS:
            step = next(st for st in self.jobs[j]["steps"] if "a1b_roles.py role" in st.get("run", ""))
            self.assertEqual(step["env"]["ACCOUNT_SHA256"], "${{ needs.preflight.outputs.account_sha256 }}", j)
            self.assertNotIn("${{", step["run"], j)  # values reach the script through the environment only
        # run checks its PDR_STATE_BUCKET against the bucket deploy found, by HMAC with a per-run salt.
        dep = self.jobs["a1b-deploy"]
        self.assertEqual(set(dep["outputs"]), {"salt", "bucket_hmac"})
        run = next(st for st in self.jobs["a1b-run"]["steps"] if "a1b_roles.py role" in st.get("run", ""))
        self.assertEqual(run["env"]["STATE_BUCKET"], "${{ secrets.PDR_STATE_BUCKET }}")
        self.assertEqual(run["env"]["BUCKET_HMAC"], "${{ needs.a1b-deploy.outputs.bucket_hmac }}")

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
