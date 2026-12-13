"""The validation-only workflow (D-85): it can run A1b and nothing else, and the structural check
(tools/checks/a1b_workflow.py) catches each way of making it do more. Mutation tests: each mutation
is a plausible edit that would reintroduce an operational path; the check must report it. Needs
PyYAML (the `adapters` CI job)."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "checks"))
try:
    import a1b_workflow as W
    import yaml
except ImportError:  # pragma: no cover
    W = None

WORKFLOW = ROOT / "infra/github/validation/campaign.yml"
TEMPLATE = ROOT / "infra/github/templates/campaign.yml"
STEP_RUN = "        run: python tools/validation/a1b_roles.py role --role run --plan out/a1b/plan.json --out raw/a1b-run.json"

MUTATIONS = {
    "a mode input": ('      confirm:\n', ('      mode:\n        type: choice\n        options: [a1b-validation, campaign]\n'
                                       '        default: a1b-validation\n      confirm:\n')),
    "a deploy job": ("  a1b-deploy:\n", ("  deploy:\n    runs-on: ubuntu-24.04\n    if: github.ref == 'refs/heads/main'\n"
                                       "    steps:\n      - run: python tools/lifecycle/campaign.py deploy\n  a1b-deploy:\n")),
    "terraform apply": (STEP_RUN, STEP_RUN + "\n      - run: tf=terraform; $tf apply -auto-approve"),
    "terraform destroy in a run block": ("          mkdir -p publish\n", "          mkdir -p publish\n          terraform destroy\n", 1),
    "the campaign controller": (STEP_RUN, STEP_RUN.replace("tools/validation/a1b_roles.py role --role run --plan out/a1b/plan.json --out raw/a1b-run.json",
                                                         "tools/lifecycle/campaign.py smoke --campaign C1")),
    "operational cleanup": (STEP_RUN, STEP_RUN + "\n      - run: python tools/lifecycle/cleanup.py --apply"),
    "image publication": (STEP_RUN, STEP_RUN + "\n      - run: docker push example/pdr-api"),
    "watchdog activation": (STEP_RUN, STEP_RUN + "\n      - run: aws events enable-rule --name pdr-watchdog"),
    "an arbitrary command (allow list)": (STEP_RUN, STEP_RUN + "\n      - run: bash scripts/anything.sh"),
    "a generic AWS CLI call": (STEP_RUN, STEP_RUN + "\n      - run: aws s3 rm --recursive s3://x"),
    "an unlisted action": ("      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1\n",
                           "      - uses: someone/deploy-action@3d3c42e5aac5ba805825da76410c181273ba90b1\n", 1),
    "an action pinned by tag": ("actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9", "actions/upload-artifact@v7", 1),
    "a push trigger": ("on:\n  workflow_dispatch:\n", "on:\n  push:\n    branches: [main]\n  workflow_dispatch:\n"),
    "a schedule": ("on:\n  workflow_dispatch:\n", "on:\n  schedule:\n    - cron: '0 3 * * *'\n  workflow_dispatch:\n"),
    "a default for confirm": ("        required: true\n", "        required: true\n        default: A1b\n"),
    "any branch (if removed)": ("    needs: [plan, a1b-deploy, a1b-cleanup]\n    if: github.ref == 'refs/heads/main'\n",
                                "    needs: [plan, a1b-deploy, a1b-cleanup]\n"),
    "if: always()": ("  a1b-run:\n    name: a1b-run\n    needs: [plan, a1b-deploy, a1b-cleanup]\n    if: github.ref == 'refs/heads/main'\n",
                     "  a1b-run:\n    name: a1b-run\n    needs: [plan, a1b-deploy, a1b-cleanup]\n    if: always()\n"),
    "run role in the deploy environment": ("    environment: aws-campaign-run\n", "    environment: aws-campaign\n"),
    "run job with the deploy secret": ("role-to-assume: ${{ secrets.PDR_RUN_ROLE_ARN }}", "role-to-assume: ${{ secrets.PDR_DEPLOY_ROLE_ARN }}"),
    "run job acting as deploy": ("--role run --plan", "--role deploy --plan"),
    "a 1-hour session": ("role-duration-seconds: 900", "role-duration-seconds: 3600", 2),
    "an unmasked account": ("          mask-aws-account-id: true\n", "          mask-aws-account-id: false\n", 1),
    "an OIDC token in the plan job": ("    timeout-minutes: 5\n    permissions:\n      contents: read\n",
                                      "    timeout-minutes: 5\n    permissions:\n      contents: read\n      id-token: write\n"),
    "write permissions": ("permissions:\n  contents: read\n\nconcurrency", "permissions:\n  contents: write\n\nconcurrency"),
    "a job output": ("    environment: aws-campaign\n", "    environment: aws-campaign\n    outputs:\n      x: ${{ steps.a.outputs.x }}\n"),
    "the account secret": ("          PDR_ROLE_ARN: ${{ secrets.PDR_AUDIT_ROLE_ARN }}\n",
                           "          PDR_ROLE_ARN: ${{ secrets.PDR_AUDIT_ROLE_ARN }}\n          ACCOUNT: ${{ secrets.PDR_ACCOUNT_ID }}\n"),
    "the state bucket outside the run job": ("          PDR_ROLE_ARN: ${{ secrets.PDR_AUDIT_ROLE_ARN }}\n",
                                             "          PDR_ROLE_ARN: ${{ secrets.PDR_AUDIT_ROLE_ARN }}\n          STATE_BUCKET: ${{ secrets.PDR_STATE_BUCKET }}\n"),
    "jobs in parallel": ("    needs: [plan, a1b-deploy, a1b-cleanup, a1b-run]\n", "    needs: [plan]\n"),
    "the raw report uploaded": ("          path: publish/\n", "          path: raw/\n", 1),
    "unpinned dependencies": ("--require-hashes --only-binary=:all: --no-deps -r tools/requirements-aws.txt", "boto3", 2),
    "the publish role": ("role-to-assume: ${{ secrets.PDR_AUDIT_ROLE_ARN }}", "role-to-assume: ${{ secrets.PDR_PUBLISH_ROLE_ARN }}"),
}

# D-87 (2026-12-12): one token request and one assume-role attempt per job. Kept apart from the 31
# mutations of D-85 so that both sets are reported individually.
RETRY_MUTATIONS = {
    "disable-retry removed from the run job": ("          disable-retry: true  # one AssumeRoleWithWebIdentity attempt (the action retries 12 times by default)\n", "", 2),
    "disable-retry false in the deploy job": ("disable-retry: true", "disable-retry: false", 0),
    "disable-retry as a string": ("disable-retry: true", "disable-retry: 'yes'", 3),
    "retry-max-attempts added": ("          disable-retry: true", "          retry-max-attempts: 12\n          disable-retry: true", 1),
    "special-characters-workaround (re-enables retries)": ("          disable-retry: true", "          special-characters-workaround: true\n          disable-retry: true", 1),
    "existing credentials reused": ("          disable-retry: true", "          use-existing-credentials: true\n          disable-retry: true", 0),
    "another STS endpoint": ("          disable-retry: true", "          sts-endpoint: https://example.invalid\n          disable-retry: true", 3),
}


def mutate(text: str, old: str, new: str, nth: int | None = None) -> str:
    if nth is None:
        assert text.count(old) == 1, old
        return text.replace(old, new)
    idx = -1
    for _ in range(nth + 1):
        idx = text.index(old, idx + 1)
    return text[:idx] + new + text[idx + len(old):]


@unittest.skipIf(W is None, "PyYAML not installed")
class ValidationOnlyWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()

    def test_the_file_is_clean(self):
        self.assertEqual(W.findings(self.text), [])

    def test_every_mutation_is_caught(self):
        for name, (old, new, *nth) in MUTATIONS.items():
            with self.subTest(name):
                mutated = mutate(self.text, old, new, nth[0] if nth else None)
                self.assertTrue(mutated != self.text, f"{name}: the mutation changed nothing")
                self.assertTrue(W.findings(mutated), name)

    def test_every_retry_mutation_is_caught(self):
        for name, (old, new, *nth) in RETRY_MUTATIONS.items():
            with self.subTest(name):
                mutated = mutate(self.text, old, new, nth[0] if nth else None)
                self.assertTrue(mutated != self.text, f"{name}: the mutation changed nothing")
                self.assertTrue(W.findings(mutated), name)
        stripped = self.text.replace("          disable-retry: true  # one AssumeRoleWithWebIdentity attempt "
                                     "(the action retries 12 times by default)\n", "")
        self.assertEqual(len([f for f in W.findings(stripped) if "disable-retry: true (one token" in f]), 4,
                         "each of the four jobs")

    def test_disable_retry_in_each_credentials_step(self):
        doc = yaml.safe_load(self.text)
        steps = [s for j in W.JOBS for s in doc["jobs"][j]["steps"] if "configure-aws-credentials" in s.get("uses", "")]
        self.assertEqual(len(steps), 4)
        for s in steps:
            self.assertIs(s["with"]["disable-retry"], True)
            self.assertEqual(set(s["with"]), W.CRED_INPUTS)

    def test_no_operational_mode_can_be_selected(self):
        doc = yaml.safe_load(self.text)
        on = doc.get("on", doc.get(True))
        self.assertEqual(set(on), {"workflow_dispatch"})
        self.assertEqual(set(on["workflow_dispatch"]["inputs"]), {"confirm"})
        self.assertNotIn("options", on["workflow_dispatch"]["inputs"]["confirm"])
        self.assertNotRegex(self.text, r"\bmode\b")

    def test_environments_and_roles(self):
        doc = yaml.safe_load(self.text)
        envs = W.trusted_environments()
        got = {j: (doc["jobs"][j]["environment"], re.search(r"secrets\.(PDR_\w+_ROLE_ARN)",
                                                              yaml.safe_dump(doc["jobs"][j])).group(1))
               for j in W.JOBS}
        self.assertEqual(got, {"a1b-deploy": (envs["deploy"], "PDR_DEPLOY_ROLE_ARN"),
                               "a1b-cleanup": (envs["cleanup"], "PDR_CLEANUP_ROLE_ARN"),
                               "a1b-run": (envs["run"], "PDR_RUN_ROLE_ARN"),
                               "a1b-audit": (envs["audit"], "PDR_AUDIT_ROLE_ARN")})

    def test_approved_hash_is_recorded(self):
        rec = json.loads((ROOT / "infra/github/validation/approved.json").read_text())
        self.assertEqual(rec["file"], "infra/github/validation/campaign.yml")
        self.assertEqual(rec["activate_as"], ".github/workflows/campaign.yml")
        self.assertEqual(rec["sha256"], hashlib.sha256(WORKFLOW.read_bytes()).hexdigest(),
                         "the validation workflow changed: review it and record its new hash")

    def test_the_operational_template_stays_a_template(self):
        """D-86: the active campaign.yml, when present, is the validation-only file; the template
        only after O-3, as its byte-for-byte copy accepted by the activation exception (ADR 0011)."""
        import check_repo
        active = ROOT / ".github/workflows/campaign.yml"
        if active.exists() and active.read_bytes() == TEMPLATE.read_bytes():
            self.assertEqual(check_repo.activation_exception(".github/workflows/campaign.yml"), "")
        elif active.exists():
            self.assertEqual(active.read_bytes(), WORKFLOW.read_bytes())
        self.assertNotIn("a1b", TEMPLATE.read_text())

    def test_inactive_today_check_repo_refuses_it_in_place(self):
        """Without the D-86 exception (path, hash, copy, structure) the general rules refuse it."""
        import check_repo
        found = check_repo.workflow_findings(".github/workflows/campaign.yml", self.text)
        self.assertTrue(any("OIDC token permission" in f for f in found))
        self.assertTrue(any("AWS credentials action" in f for f in found))
        self.assertFalse(list((ROOT / ".github/workflows").glob("*a1b*")))

    def test_a80_stays_deferred(self):
        """The run role's policy grants nothing on leases/ (A-80 deferred), so run cannot write a lease."""
        text = (ROOT / "infra/terraform/modules/iam-guardrails/main.tf").read_text()
        start = text.index("  run_policy = {")
        end = text.index("\n  }\n", start)
        self.assertNotIn("leases", text[start:end])
        self.assertIn("RegistryRead", text[start:end])


if __name__ == "__main__":
    unittest.main()
