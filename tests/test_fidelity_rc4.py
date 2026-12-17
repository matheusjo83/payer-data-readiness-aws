"""Fidelity to the AWS conditions that the C1 rc.4 cycle 1 found (backlog 0.8-75 phase 2, item 7).

Each defect has a contract test, expected to fail until its fix (rc.5: a fix turns it into an
unexpected success, which fails the run until the decorator is removed), and a reproduction test
that pins today's defective state (it fails when the fix lands, and goes with it).

- 0.8-76: the pipeline image writes results under /opt/upstream/results, but the ECS task runs
  with a read-only root filesystem and only /scratch writable (run 49917263176, `Seed`, exit 1).
- 0.8-77: the destroy's evidence verification reads objects by VersionId, which needs
  s3:GetObjectVersion; the cleanup role does not have it (run 49917263176, AccessDenied).
"""

import ast
import json
import re
import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "images/pipeline/Dockerfile").read_text()
ECS = (ROOT / "infra/terraform/modules/ecs/main.tf").read_text()
ECS_VARS = (ROOT / "infra/terraform/modules/ecs/variables.tf").read_text()
CAMPAIGN_TF = "\n".join(p.read_text() for p in (ROOT / "infra/terraform/roots/campaign").glob("*.tf"))


def image_env(name: str) -> str | None:
    m = re.search(rf"\b{name}=(\S+)", DOCKERFILE)
    return m.group(1) if m else None


def writable_mounts() -> list[str]:
    """Container paths mounted writable in the workload container (the ECS module's first
    container definition; the sidecars' own mounts, such as the outage proxy's, do not count)."""
    workload = ECS[ECS.index("container_definitions = jsonencode(concat([{"):]
    workload = workload[:workload.index("logConfiguration")]
    return re.findall(r'containerPath = "([^"$]+)", readOnly = false', workload)


def results_dir_in_task() -> str:
    """PDR_RESULTS_DIR as the task sees it: the task environment wins over the image's ENV."""
    m = re.search(r'PDR_RESULTS_DIR\s*=\s*"([^"]+)"', CAMPAIGN_TF + ECS)
    return m.group(1) if m else image_env("PDR_RESULTS_DIR")


class ReadOnlyRootTest(unittest.TestCase):
    """0.8-76."""

    def test_the_task_runs_read_only_with_scratch_writable(self):
        self.assertIn("read_only_root   = optional(bool, true)", ECS_VARS)
        self.assertIn("readonlyRootFilesystem = each.value.read_only_root", ECS)
        self.assertEqual(writable_mounts(), ["/scratch"])

    @unittest.expectedFailure
    def test_contract_results_are_written_under_a_writable_mount(self):
        rd = results_dir_in_task()
        self.assertTrue(any(rd == w or rd.startswith(w + "/") for w in writable_mounts()), rd)

    def test_reproduction_results_dir_is_on_the_read_only_root(self):
        self.assertEqual(results_dir_in_task(), "/opt/upstream/results")


def versioned_get_object_calls() -> list[str]:
    """s3 get_object calls that pass VersionId, in the lifecycle code (cleanup and campaign)."""
    found = []
    for base in ("lifecycle", "tools/lifecycle"):
        for f in sorted((ROOT / base).rglob("*.py")):
            tree = ast.parse(f.read_text())
            for n in ast.walk(tree):
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get_object"
                        and any(k.arg == "VersionId" for k in n.keywords)):
                    found.append(f"{f.relative_to(ROOT)}:{n.lineno}")
    return found


class VersionedReadTest(unittest.TestCase):
    """0.8-77."""

    m = runpy.run_path(str(ROOT / "tools/checks/iam_matrix.py"), run_name="iam_matrix")
    rendered = json.loads((ROOT / "infra/terraform/modules/iam-guardrails/rendered-policies.json").read_text())

    def decision(self, role: str, action: str) -> str:
        ev = self.m["iam_eval"]
        ctx = {"aws:PrincipalArn": self.m["ROLE_ARN"].format(role=role), **self.m["ctx_plain"]()}
        return ev.evaluate(ev.role_policies(self.rendered, role), action, self.m["ARN"]["ev_objects"], ctx).result

    def test_the_cleanup_path_reads_by_version(self):
        self.assertTrue(any(c.startswith("lifecycle/pdr_lifecycle/cleanup.py:") for c in versioned_get_object_calls()))

    def test_the_cleanup_role_reads_the_current_version(self):
        self.assertEqual(self.decision("cleanup", "s3:GetObject"), "allow")
        self.assertEqual(self.decision("cleanup", "s3:ListBucketVersions"), "allow")

    @unittest.expectedFailure
    def test_contract_a_versioned_read_is_allowed_to_the_cleanup_role(self):
        self.assertEqual(self.decision("cleanup", "s3:GetObjectVersion"), "allow")

    def test_reproduction_the_cleanup_role_lacks_get_object_version(self):
        self.assertNotEqual(self.decision("cleanup", "s3:GetObjectVersion"), "allow")


if __name__ == "__main__":
    unittest.main()
