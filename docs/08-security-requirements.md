# Security requirements

Status: proposed (AWS v0.1.0). This is an experimental reference architecture on **synthetic data
only**. It is not HIPAA compliant, not CMS certified and not production ready, and nothing it
produces is evidence of those. Each requirement has the release where it is implemented and how
it is verified; "AWS" means it can only be verified in an authorized campaign.

| ID | Requirement | Release | Verification |
|---|---|---|---|
| S-01 | Synthetic data only; the generators and Synthea are the only data sources | all | Review; input manifest |
| S-02 | No long-lived AWS credentials anywhere; GitHub Actions through OIDC restricted to this repository and a protected environment (D-73 proposed: per-responsibility roles, environment `sub` plus `job_workflow_ref`, [17](17-oidc-iam-roles.md)) | v0.2.0, v0.4.0, v0.8.0 | Policy tests (`iam-guardrails.tftest.hcl`, `tests/test_oidc_check.py`, `tests/test_campaign_template.py`); AWS (`aws-oidc-check` run 48700735970, since retired; C1) |
| S-03 | Least privilege: one role per task family, Step Functions, each Lambda, the watchdog; destructive actions conditioned on the project tag | v0.2.0 | Policy tests; IAM policy simulator (AWS) |
| S-04 | Encryption at rest: S3 SSE-S3, RDS storage encrypted, ECR encrypted, logs encrypted | v0.2.0 | Plan assertions; AWS |
| S-05 | Encryption in transit: TLS to RDS (`rds.force_ssl=1`), TLS-only bucket policies, HTTPS to AWS APIs | v0.2.0 | Policy tests; AWS |
| S-06 | Private database connectivity: no public RDS endpoint; private subnets without internet route | v0.2.0 | Plan assertions; AWS |
| S-07 | No inbound access from the internet to any experiment resource; APIs reachable only inside the VPC | v0.2.0 | conftest (no `0.0.0.0/0` ingress); AWS audit |
| S-08 | S3 Block Public Access on every bucket | v0.2.0 | Plan assertions |
| S-09 | Secrets in Secrets Manager (RDS-managed master secrets); never in images, task definitions in plain text, logs or evidence | v0.2.0–v0.4.0 | Secret scanning; sanitizer tests |
| S-10 | Upstream SMART authorization, patient data isolation, provider attribution and opt-outs, Payer-to-Payer consent and prior authorization behave as upstream (the upstream security, provider and prior-auth checks pass) | v0.3.0 (local), v0.8.0 | Upstream checks through the adapter |
| S-11 | Retry and backoff, idempotency, recovery as upstream (CDC peek/advance, PAS outbox, publish by PUT); Step Functions retries as the DAGs | v0.3.0 | Local harness; AWS failure drills |
| S-12 | Sanitized logs and evidence: account IDs, ARNs, endpoints, tokens, keys removed and counted | v0.4.0 | Sanitizer tests |
| S-13 | Dependency, container and IaC scanning in CI, with waivers recorded | v0.4.0 | CI |
| S-14 | Images pinned by digest, built from pinned sources, with SBOMs | v0.3.0 | CI |
| S-15 | Cleanup never touches unrelated resources (dedicated account recommended) | v0.4.0 | Simulation; AWS |

## Differences from a regulated production deployment

A regulated deployment would add, at least: a business associate agreement and HIPAA-eligible
service configuration; real identity (an identity provider, MFA, real member authentication) and
the upstream authorization server's gaps closed (persistent keys, revocation, introspection, TLS);
TLS for every client with managed certificates; private subnets with controlled egress; customer
managed keys with rotation; CloudTrail organization trails, GuardDuty, Security Hub and Config;
audit logging of every access to member data with retention requirements; backups, point-in-time
recovery and tested disaster recovery; Multi-AZ; vulnerability management and penetration testing;
independent assessment. None of these is claimed here.
