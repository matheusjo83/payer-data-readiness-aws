# ADR 0004 — Experiment networking without a NAT gateway; inputs pre-staged

Status: **accepted** (approved 2026-12-07, D-09 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.1.0 (designed), v0.2.0 (modules)

## Context

The workload needs outbound access at run time: ECR, CloudWatch Logs, Secrets Manager, S3, and
tx.fhir.org and the FHIR package registry for HL7 validation; upstream also downloads Synthea,
the validator, the sql-on-fhir test suite and the CMS and FDA code system files at run time. A
NAT gateway costs USD 0.045 per hour plus USD 0.045 per GB processed; interface endpoints USD 0.01
per hour each per AZ. Permanent NAT gateways are excluded without an ADR.

## Decision (experiment profiles)

- **Tasks in a public subnet with a public IPv4 and no inbound rule** in their security group;
  egress limited to 443 and to 5432 toward the database security group. USD 0.005 per task-hour.
- **Databases in private subnets** with no route to the internet; reachable only from the task
  and Lambda security groups; TLS required (`rds.force_ssl=1`).
- **S3 gateway endpoint** (no charge), so S3 traffic stays on the AWS network.
- **Inputs pre-staged** in a versioned input bucket by a preflight step, each verified by SHA-256,
  so runs do not depend on third-party sites; one NDC directory snapshot per campaign.
  Implemented for C1 by 0.8-24 (2026-12-22): the deploy job stages them, and the NDC snapshot is fixed
  in `tools/inputs/campaign-inputs.lock.json`.
- tx.fhir.org remains a live dependency of validation; its answers are recorded, not assumed stable.

The production-like projections (M1–M4) use private subnets with NAT gateways instead, and say so.

## Alternatives

NAT gateway (USD 1.08 per day plus data, more for two AZs); interface endpoints for every service
(about USD 0.05 per hour per AZ for five, and still no route to tx.fhir.org); no egress at all
(HL7 validation impossible on AWS).

## Consequences

Tasks have public addresses: the security groups (no inbound rule) are the control, and the
residual audit checks them. A security reviewer may prefer private subnets: that is the M-profile
design and an approval item (A-06, approved as D-13).
