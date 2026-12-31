"""Publish workflow template (A-81, document 26): never runnable where it is; manual only, from main;
build without credentials; publication only in aws-publish with the publish role; integrity, scan,
SBOM, provenance; idempotent and immutable push; a digest record without account or host; never k6.
Structure checks need PyYAML (the `adapters` CI job); the rest is standard library."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "checks"))
import check_repo

TEMPLATE = ROOT / "infra/github/templates/publish.yml"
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
        """Inactive until O-2; from then on only the byte-for-byte copy accepted by check_repo's
        activation exception (B4, ADR 0011)."""
        self.assertNotIn(".github", TEMPLATE.parts)
        active = sorted(p.name for p in (ROOT / ".github/workflows").glob("publish*"))
        self.assertIn(active, ([], ["publish.yml"]))
        if active:
            self.assertEqual((ROOT / ".github/workflows/publish.yml").read_bytes(), TEMPLATE.read_bytes())
            self.assertEqual(check_repo.activation_exception(".github/workflows/publish.yml"), "")

    def test_repository_check_would_refuse_it_in_place(self):
        found = check_repo.workflow_findings(".github/workflows/publish.yml", self.text)
        self.assertEqual({f.rsplit(": ", 1)[1] for f in found}, {"OIDC token permission", "AWS credentials action"})

    def test_named_and_placed_as_the_publish_role_trusts(self):
        self.assertEqual(trusted("github_workflows")["publish"], TEMPLATE.name)
        self.assertEqual(check_repo.environment_findings(".github/workflows/publish.yml", self.text), [])

    def test_no_literal_role_account_or_host(self):
        self.assertNotRegex(self.text, r"arn:aws:(iam|sts)")
        self.assertEqual(check_repo.sensitive_findings("t", self.text), [])
        self.assertNotIn("vars.", self.text)
        for m in re.finditer(r"role-to-assume:\s*(.+)", self.text):
            self.assertEqual(m.group(1).strip(), "${{ secrets.PDR_PUBLISH_ROLE_ARN }}")
        self.assertEqual(self.text.count("mask-aws-account-id: true"), self.text.count("role-to-assume:"))

    def test_actions_pinned_by_commit(self):
        refs = re.findall(r"uses:\s*(\S+)", self.text)
        self.assertTrue(refs)
        for ref in refs:
            self.assertRegex(ref, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")

    def test_inputs_never_inline_in_a_script(self):
        for m in re.finditer(r"run:\s*(\|[^\n]*\n(?:\s{10,}.*\n)+|.*)", self.text):
            self.assertNotIn("${{ inputs.", m.group(1), "inputs reach scripts only through env")
            self.assertNotIn("${{ github.event", m.group(1))

    def test_no_k6_and_no_latest(self):
        code = "\n".join(line for line in self.text.splitlines() if not line.lstrip().startswith("#"))
        self.assertNotRegex(code, r"\bk6\b(?!\s*\(|: D-65)")
        self.assertNotRegex(code, r":latest\b|imageTag=latest")


@unittest.skipIf(yaml is None, "PyYAML not installed")
class TemplateStructureTest(unittest.TestCase):
    def setUp(self):
        self.wf = yaml.safe_load(TEMPLATE.read_text())
        self.jobs = self.wf["jobs"]

    def on(self):
        return self.wf.get("on", self.wf.get(True))

    def steps(self, job, key="run"):
        return [s for s in self.jobs[job]["steps"] if key in s]

    def test_manual_only_pipeline_by_default(self):
        self.assertEqual(set(self.on()), {"workflow_dispatch"})
        image = self.on()["workflow_dispatch"]["inputs"]["image"]
        self.assertEqual((image["default"], image["options"]), ("pipeline", ["pipeline", "api"]))
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertEqual(self.wf["concurrency"], {"group": "publish", "cancel-in-progress": False})

    def test_both_kinds_of_version_pass_a_gate_before_the_build(self):
        """D-126: a final version used to need only its tag."""
        text = TEMPLATE.read_text()
        guard = text[text.index("- name: Input guard"):text.index("- name: Fetch pinned upstream")]
        self.assertIn('candidate.py "$RELEASE" --publish --from-tag', guard)
        self.assertIn('gate.py "$RELEASE" --commit "$GITHUB_SHA" --publish', guard)
        self.assertIn("set -euo pipefail", guard)

    def test_build_has_no_credentials(self):
        build = self.jobs["build"]
        # ADR 0011: actions: read only, for the candidate check's CI results; no token for the cloud
        self.assertEqual(build["permissions"], {"contents": "read", "actions": "read"})
        self.assertNotIn("id-token", build["permissions"])
        self.assertNotIn("environment", build)
        self.assertFalse([s for s in build["steps"] if "configure-aws-credentials" in s.get("uses", "")])
        self.assertNotIn("secrets.", yaml.safe_dump(build))

    def test_publish_in_the_trusted_environment_with_minimal_permissions(self):
        pub = self.jobs["publish"]
        self.assertEqual(pub["environment"], trusted("github_environments")["publish"])
        self.assertEqual(pub["needs"], "build")
        self.assertEqual(pub["permissions"], {"contents": "read", "id-token": "write", "attestations": "write"})
        for job in self.jobs.values():
            self.assertIn("github.ref == 'refs/heads/main'", job["if"])
        cred = [s for s in pub["steps"] if "configure-aws-credentials" in s.get("uses", "")]
        self.assertEqual(len(cred), 1)
        self.assertLessEqual(int(cred[0]["with"]["role-duration-seconds"]), 1800)

    def test_build_gates(self):
        text = "\n".join(s["run"] for s in self.steps("build"))
        self.assertIn('git tag --points-at HEAD | grep -qx -- "$RELEASE"', text)  # release commit
        self.assertIn("images/smoke.sh", text)
        self.assertIn('[[ "$first" == "$second" ]]', text)  # reproducibility
        self.assertIn("scan.py images --kev out/kev.json --arch amd64", text)  # the gate of document 29
        self.assertIn('scan.py artifact --name "$IMAGE-files"', text)  # and of the files themselves
        self.assertIn('exit "$failed"', text)
        self.assertIn('["architectures"]', text)  # D-125
        syft = next(s for s in self.steps("build") if "SYFT" in s.get("env", {}))
        self.assertRegex(syft["env"]["SYFT"], r"@sha256:[0-9a-f]{64}$")

    def test_integrity_before_credentials(self):
        names = [s.get("name") or s.get("uses") for s in self.jobs["publish"]["steps"]]
        integrity = names.index("Integrity (archive hash and image ID, before any credential)")
        cred = next(i for i, n in enumerate(names) if "configure-aws-credentials" in n)
        self.assertLess(integrity, cred)
        run = self.jobs["publish"]["steps"][integrity]["run"]
        self.assertIn("sha256sum --check --strict", run)

    def test_push_is_idempotent_immutable_and_scanned(self):
        run = next(s["run"] for s in self.steps("publish") if s.get("id") == "push")
        self.assertIn('digest="$(digest_of "$RELEASE")"', run)  # an existing release is never pushed again
        self.assertIn("state=already-published", run)
        self.assertIn('candidate="c-', run)  # the push never uses the release tag
        self.assertNotIn(':$RELEASE"', run.split("put-image")[0])
        self.assertNotIn("put-image", run)  # the release tag comes later, after the provenance
        self.assertIn('echo "${digest#sha256:}  out/manifest.json" | sha256sum --check --strict', run)
        self.assertIn('[[ "$critical" == 0 ]]', run)
        self.assertIn('[[ "$config" == "$WANT_ID" || "$digest" == "$WANT_ID" ]]', run)
        self.assertNotIn("batch-delete-image", run)

    def test_the_release_tag_comes_after_a_verified_provenance(self):
        """0.8-110: scan, attestation, verification and only then the tag; a failed step stops the job there."""
        steps = self.jobs["publish"]["steps"]
        at = lambda text: next(i for i, s in enumerate(steps) if text in s.get("run", "") + s.get("uses", ""))
        order = [at("ecr_scan_wait.py"), at("attest-build-provenance"), at("tools/release/attestation.py"), at("aws ecr put-image")]
        self.assertEqual(order, sorted(set(order)))
        self.assertEqual(sum("put-image" in s.get("run", "") for s in steps), 1)
        for i in order:
            self.assertNotIn("continue-on-error", steps[i])
            self.assertNotIn("always()", str(steps[i].get("if", "")))
        verify = steps[order[2]]["run"]
        self.assertIn('--revision "$GITHUB_SHA"', verify)
        self.assertIn('--run-id "$GITHUB_RUN_ID"', verify)
        self.assertNotIn("outcome", yaml.safe_dump(steps))  # a step's success is not the record of a provenance

    def test_provenance_without_host(self):
        attest = next(s for s in self.jobs["publish"]["steps"] if "attest-build-provenance" in s.get("uses", ""))
        self.assertEqual(attest["with"]["subject-name"], "pdr-images/${{ inputs.image }}")
        self.assertIs(attest["with"]["push-to-registry"], False)
        self.assertIs(attest["with"]["create-storage-record"], False)

    def test_evidence_is_sanitized_and_validated(self):
        ev = next(s for s in self.steps("publish") if s.get("name", "").startswith("Evidence"))
        self.assertLess(ev["run"].index("sanitize.py"), ev["run"].index("D.validate"))
        upload = self.jobs["publish"]["steps"][-1]
        self.assertEqual(upload["with"]["path"], "publish/")


if __name__ == "__main__":
    unittest.main()
