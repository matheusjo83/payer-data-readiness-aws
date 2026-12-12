"""Emergency cleanup workflow template (0.8-04, document 19, D-76 to D-78): never runnable where it
is; manual only, from main, in the cleanup environment its role trusts; inputs through env; plan
under a read-only session policy, verify under reads plus the registry and lease writes only;
verify always runs with its own budget; only
sanitized, identifier-free artifacts leave a job. Structure checks need PyYAML (the `adapters` CI
job); the rest is standard library."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "checks"))
sys.path.insert(0, str(ROOT / "tools" / "lifecycle"))
import check_repo
import outputs

TEMPLATE = ROOT / "infra/github/templates/cleanup.yml"
try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


def trusted(name: str) -> dict[str, str]:
    text = (ROOT / "infra/terraform/modules/iam-guardrails/variables.tf").read_text()
    block = text[text.index(f'variable "{name}"'):]
    block = block[block.index("default = {"):block.index("}", block.index("default = {"))]
    return dict(re.findall(r'(\w+)\s*=\s*"([^"]+)"', block))


class TemplateGuardTest(unittest.TestCase):
    def setUp(self):
        self.text = TEMPLATE.read_text()

    def test_not_in_a_workflow_directory(self):
        """The source stays a template. Since its activation (O-1, D-89) the only workflow copy is
        .github/workflows/cleanup.yml, byte for byte, accepted by check_repo's B4 exception."""
        self.assertNotIn(".github", TEMPLATE.parts)
        copies = sorted(p.name for p in (ROOT / ".github/workflows").glob("cleanup*"))
        self.assertIn(copies, ([], ["cleanup.yml"]))
        if copies:
            self.assertEqual((ROOT / ".github/workflows/cleanup.yml").read_bytes(), TEMPLATE.read_bytes())
            self.assertEqual(check_repo.activation_exception(".github/workflows/cleanup.yml"), "")

    def test_repository_check_would_refuse_it_in_place(self):
        found = check_repo.workflow_findings(".github/workflows/cleanup.yml", self.text)
        self.assertEqual({f.rsplit(": ", 1)[1] for f in found}, {"OIDC token permission", "AWS credentials action"})

    def test_named_as_the_cleanup_role_trusts(self):
        self.assertEqual(trusted("github_workflows")["cleanup"], TEMPLATE.name)

    def test_no_literal_role_or_account(self):
        self.assertNotRegex(self.text, r"arn:aws:(iam|sts)")
        self.assertEqual(check_repo.sensitive_findings("t", self.text), [])
        self.assertNotIn("vars.", self.text)
        for m in re.finditer(r"role-to-assume:\s*(.+)", self.text):
            self.assertEqual(m.group(1).strip(), "${{ secrets.PDR_CLEANUP_ROLE_ARN }}")
        self.assertEqual(self.text.count("mask-aws-account-id: true"), self.text.count("role-to-assume:"))

    def test_actions_pinned_by_commit(self):
        for ref in re.findall(r"uses:\s*(\S+)", self.text):
            self.assertRegex(ref, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")

    def test_inputs_never_inline_in_a_script(self):
        for m in re.finditer(r"run:\s*(\|[^\n]*\n(?:\s{10,}.*\n)+|.*)", self.text):
            self.assertNotIn("${{ inputs.", m.group(1), "inputs reach scripts only through env")
            self.assertNotIn("${{ github.event", m.group(1))

    def test_job_outputs_carry_no_identifier(self):
        with self.subTest("verdict and count only"):
            import tempfile
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "execute.json").write_text(json.dumps(
                    {"verdict": "residual", "failures": {"rds:db-instance:pdr-x": "err"}, "actions": [{"id": "x"}]}))
                self.assertEqual(outputs.outputs(Path(d)), {"verdict": "residual", "failures": "1"})
                (Path(d) / "execute.json").write_text(json.dumps({"verdict": "arn:aws:iam::x"}))
                self.assertEqual(outputs.outputs(Path(d))["verdict"], "incomplete")


@unittest.skipIf(yaml is None, "PyYAML not installed")
class TemplateStructureTest(unittest.TestCase):
    def setUp(self):
        self.wf = yaml.safe_load(TEMPLATE.read_text())
        self.jobs = self.wf["jobs"]

    def on(self):
        return self.wf.get("on", self.wf.get(True))

    def test_f13_every_role_job_installs_the_hash_pinned_sdk_before_credentials(self):
        """F-13 (0.8-20) also applied here: cleanup.py imports boto3, which setup-python does not ship."""
        install = ("python -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: --no-deps "
                   "-r tools/requirements-aws.txt")
        jobs = self.wf["jobs"]
        for j, d in jobs.items():
            steps = d["steps"]
            cred = [i for i, s in enumerate(steps) if "configure-aws-credentials" in s.get("uses", "")]
            inst = [i for i, s in enumerate(steps) if install in s.get("run", "")]
            self.assertEqual(len(cred), 1, j)
            self.assertTrue(inst and inst[0] < cred[0], f"{j}: the hash-pinned install must come before the credentials")
            for s in steps:
                for line in s.get("run", "").splitlines():
                    if "pip install" in line:
                        self.assertEqual(line.strip(), install, f"{j}: unpinned install")

    def test_manual_only_with_plan_as_default(self):
        self.assertEqual(set(self.on()), {"workflow_dispatch"})
        inputs = self.on()["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["mode"]["default"], "plan")
        self.assertEqual(inputs["evidence"]["default"], "keep")
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertEqual(self.wf["concurrency"], {"group": "cleanup-${{ inputs.deployment_id }}",
                                                  "cancel-in-progress": False})

    def test_every_job_in_the_trusted_environment_from_main(self):
        env = trusted("github_environments")["cleanup"]
        self.assertEqual(set(self.jobs), {"plan", "execute", "verify"})
        for name, job in self.jobs.items():
            with self.subTest(job=name):
                self.assertEqual(job["environment"], env)
                self.assertIn("github.ref == 'refs/heads/main'", job["if"])
                # verify calls no GitHub API (same-run artifacts need no token scope): no actions: read
                extra = {} if name == "verify" else {"actions": "read"}
                self.assertEqual(job["permissions"], {"contents": "read", "id-token": "write", **extra})
                self.assertLessEqual(job["timeout-minutes"], 45)

    def test_order_and_always_verify(self):
        self.assertEqual(self.jobs["execute"]["needs"], "plan")
        self.assertIn("inputs.mode == 'execute'", self.jobs["execute"]["if"])
        self.assertEqual(set(self.jobs["verify"]["needs"]), {"plan", "execute"})
        self.assertTrue(self.jobs["verify"]["if"].startswith("always()"))
        self.assertIn("inputs.mode == 'execute'", self.jobs["verify"]["if"])
        self.assertEqual((self.jobs["plan"]["timeout-minutes"], self.jobs["execute"]["timeout-minutes"],
                          self.jobs["verify"]["timeout-minutes"]), (15, 45, 20))

    def session_policy(self, job):
        steps = [s for s in self.jobs[job]["steps"] if "configure-aws-credentials" in s.get("uses", "")]
        self.assertEqual(len(steps), 1)
        text = steps[0]["with"].get("inline-session-policy")
        return text, json.loads(text) if text else None

    def test_plan_and_verify_read_only_execute_full_role(self):
        text, plan = self.session_policy("plan")
        self.assertLessEqual(len(re.sub(r"\s", "", text)), 2048)
        actions = [a for st in plan["Statement"] for a in st["Action"]]
        self.assertFalse([a for a in actions if not re.match(r"^[a-z0-9-]+:(Describe|List|Get)", a)], actions)
        text, ver = self.session_policy("verify")
        self.assertLessEqual(len(re.sub(r"\s", "", text)), 2048)
        writes = [st for st in ver["Statement"] if any(not re.match(r"^[a-z0-9-]+:(Describe|List|Get)", a)
                                                       for a in st["Action"])]
        self.assertEqual([st["Action"] for st in writes], [["s3:PutObject"]])
        self.assertEqual(sorted(r.split("/", 1)[1] for r in writes[0]["Resource"]),
                         ["leases/*", "registry/deployments.json"])
        self.assertIsNone(self.session_policy("execute")[1])

    def test_only_sanitized_artifacts_and_no_full_plan(self):
        for name, job in self.jobs.items():
            steps = job["steps"]
            uploads = [i for i, s in enumerate(steps) if "upload-artifact" in s.get("uses", "")]
            with self.subTest(job=name):
                self.assertEqual(len(uploads), 1)
                up = steps[uploads[0]]
                self.assertEqual(up["with"]["path"], "publish/")
                self.assertEqual(up["with"]["retention-days"], 90)
                self.assertTrue(up["with"]["name"].startswith(f"cleanup-{name}-${{{{ inputs.deployment_id }}}}-"))
                before = steps[uploads[0] - 1]
                self.assertIn("tools/security/sanitize.py publish", before["run"])
                self.assertEqual(before["if"], "always()")
        publish = next(s for s in self.jobs["plan"]["steps"] if s.get("name", "").startswith("Publish"))["run"]
        self.assertNotIn("plan.json", publish.replace("plan-report.json", ""), "the full plan stays on the runner")

    def test_plan_key_is_a_job_output_only(self):
        self.assertEqual(self.jobs["plan"]["outputs"], {"salt": "${{ steps.salt.outputs.salt }}"})
        text = TEMPLATE.read_text()
        self.assertEqual(text.count("outputs.salt"), 3)  # declared, read by plan, read by execute
        self.assertNotIn("salt", self.jobs["verify"].__repr__())
