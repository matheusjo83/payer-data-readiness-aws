"""Catalogue of the AWS evidence collectors (ADR 0012). Data only; checked by tests.

They are the AWS Evidence Collector's existing sources (tools/evidence/collector.py), run by the
campaign stages with the permissions those stages already hold
(infra/terraform/modules/iam-guardrails). No permission is added for the EEF.

Cost labels: [E] estimate from list prices (us-east-1); "none" when no AWS API is called. No free
tier or credit is assumed.
"""

from __future__ import annotations

FIELDS = ("id", "title", "api", "permissions", "format", "checkpoints", "limitations", "cost", "sensitivity", "authorization", "fixture")
COMMON_ERRORS = "a collection failure is recorded in the stage's evidence_errors and as a gap; the stage outcome and the cleanup are unchanged"
FIXTURE = "docs/evidence/v0.8.0/evidence-collector/fixture-aws/"

COLLECTORS: list[dict] = [
    {"id": "candidate_identity", "title": "Candidate identity (ADR 0011)", "api": "git (tools/release/candidate.py)",
     "permissions": [], "format": "JSON (code, authorization, workflow, image, execution)", "checkpoints": ["preflight"],
     "limitations": "the execution identity is filled by the campaign run", "cost": "none",
     "sensitivity": "low: commit hashes, workflow ref", "authorization": "none (no AWS call)", "fixture": FIXTURE},
    {"id": "terraform_plan", "title": "Planned infrastructure", "api": "terraform show -json (deploy stage)",
     "permissions": ["deploy role: the plan's own reads"], "format": "JSON (allowlisted fields)",
     "checkpoints": ["provisioning", "effective_configuration"], "limitations": "planned, not observed; only allowlisted fields",
     "cost": "none beyond the deploy", "sensitivity": "medium: resource names (no ARN kept)",
     "authorization": "the authorized campaign's deploy job", "fixture": FIXTURE},
    {"id": "step_functions_history", "title": "Step Functions execution history", "api": "states:GetExecutionHistory",
     "permissions": ["states:GetExecutionHistory (run role, already granted)"], "format": "JSON events",
     "checkpoints": ["execution_start", "execution_sampling", "functional_tests"],
     "limitations": "collected right after each execution; task fields as documented for runTask.sync",
     "cost": "none (history reads are not billed)", "sensitivity": "medium: ARNs in events, removed by allowlist",
     "authorization": "the authorized campaign's smoke job", "fixture": FIXTURE},
    {"id": "task_logs", "title": "Step result lines in the task logs", "api": "logs:FilterLogEvents, logs:DescribeLogGroups",
     "permissions": ["logs:FilterLogEvents, logs:Describe* (run role, already granted)"], "format": "JSON lines from pdr-step; dbt summary line",
     "checkpoints": ["execution_sampling", "functional_tests"],
     "limitations": "window bounded to the execution plus one minute; parsers confirmed only in a real run",
     "cost": "[E] no per-call charge; log ingestion already in the C1 estimate", "sensitivity": "medium: log text, sanitized",
     "authorization": "the authorized campaign's smoke job", "fixture": FIXTURE},
    {"id": "tag_inventory", "title": "Tag inventory before removal", "api": "tag:GetResources and service Describe calls",
     "permissions": ["tag:GetResources, ec2/rds/ecs Describe* (cleanup role, already granted)"], "format": "JSON (kinds and counts)",
     "checkpoints": ["post_provision_inventory", "cleanup", "post_cleanup_audit"],
     "limitations": "tag-based: an untagged resource is found only by the audit's service sweeps",
     "cost": "none", "sensitivity": "medium: resource names (no ARN kept)", "authorization": "the authorized campaign's destroy and audit jobs",
     "fixture": FIXTURE},
    {"id": "evidence_export", "title": "Pre-cleanup export", "api": "s3:PutObject, s3:GetObject on the campaign's evidence bucket",
     "permissions": ["run role, campaign evidence bucket only (already granted)"], "format": "the package (manifest, SHA256SUMS)",
     "checkpoints": ["evidence_export_before_cleanup"], "limitations": "bucket removed with the deployment once the download verified",
     "cost": "[E] about 40 requests, under USD 0.001", "sensitivity": "low: sanitized before upload",
     "authorization": "the authorized campaign's export job", "fixture": FIXTURE},
    {"id": "cost_model", "title": "Cost estimate and cost guard", "api": "cost/estimate.py; cost guard projection",
     "permissions": [], "format": "JSON (USD at list prices)", "checkpoints": ["preflight", "financial_reconciliation"],
     "limitations": "estimates only; billed cost reconciled later (Cost Explorer, USD 0.01 per request, not in the run)",
     "cost": "none", "sensitivity": "low", "authorization": "none (no AWS call)", "fixture": FIXTURE},
    {"id": "image_digests", "title": "Published image record", "api": "images/digests.json (publish.yml evidence)",
     "permissions": [], "format": "JSON (digest, scan, SBOM, provenance)", "checkpoints": ["preflight"],
     "limitations": "recorded at publication, not re-scanned in the run", "cost": "none", "sensitivity": "low",
     "authorization": "none (no AWS call)", "fixture": FIXTURE},
]

NOT_COLLECTED = {
    "database and per-task metrics": "cloudwatch:GetMetricData is not granted to any campaign role; proposal 0.8-38, not applied",
    "billed cost": "Cost Explorer after the billing period (0.8-05); paid per request",
}
