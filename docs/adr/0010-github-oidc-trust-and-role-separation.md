# ADR 0010 — GitHub OIDC trust boundaries and IAM role separation

Status: **accepted** (D-73, owner, 2026-12-11; V-1 resolved by the authentication check, docs/evidence/v0.8.0/v1-oidc-check.md) · Date: 2026-12-10 · Release: AWS v0.8.0 (C1 prerequisite)

Refines the GitHub OIDC part of [ADR 0007](0007-infrastructure-as-code.md). Design, matrices and
procedures: [17-oidc-iam-roles.md](../17-oidc-iam-roles.md).

## Context

ADR 0007 pins one deploy role to the repository and a protected environment. On 2026-12-10 the
owner created an OIDC provider and a role by hand, trusted by branch `main`, and stored the role ARN
as a repository variable. Several facts came up when reconciling that setup with the repository:

- This repository receives immutable OIDC subjects
  (`repo:OWNER@OWNER-ID/REPO@REPO-ID:...`), which neither the module nor the manual trust used.
- A job that references an environment never receives a branch subject.
- Roles that share one trust policy do not isolate the workflows that use them.
- The module let the deploy role write its own trust policy, pass the watchdog's role, write any
  `pdr-*` bucket (including Terraform state) and change the watchdog's function and schedule.

## Decision

- **One role per responsibility.** The roles are deploy, cleanup (remove only), workload run,
  audit and cost reconciliation, and image publication. The watchdog stays a separate Lambda
  role with no GitHub trust. Each GitHub role trusts the immutable `sub` of its own protected
  environments, and no environment is shared between Terraform-managed roles. With
  `bind_workflow` (the default, fail closed) it also trusts `job_workflow_ref` naming its
  workflow files on `main`. Whether IAM evaluates that key for non-reusable workflows is open
  (V-1). `check_repo.py` confines each `aws-*` environment to its workflow files, so separation
  does not rest on V-1 alone. Exact `StringEquals` only.
- **Environments.**
  - `aws-campaign`: the owner as required reviewer, self-review allowed; deploy and the check.
  - `aws-publish`: reviewer.
  - `aws-campaign-run`, `aws-campaign-cleanup`, `aws-audit`: no reviewer. Their roles create
    nothing, so cleanup never waits on a person.
  - `aws-preflight`: the account ID secret only.

  All environments are restricted to `main`.
- **Secrets, not variables,** for role ARNs and the account ID, so public logs mask them.
- **Shared explicit Deny statements** on every GitHub role:
  - no IAM writes outside campaign roles;
  - no identity escalation;
  - no changes to the watchdog, budget, alert topic, Cost Explorer settings or CloudTrail;
  - no deletion or reconfiguration of the state bucket or its versions;
  - no deletion of the registry;
  - us-east-1 only.

  Only deploy and cleanup write campaign state and the registry. The run role never passes
  key-reading execution roles. The boundary confines bounded roles to campaign data, secrets,
  images and work, and denies passing non-campaign roles and invoking the watchdog.
- **Isolated authentication check.** `.github/workflows/aws-oidc-check.yml` is the only exception
  to D-25. It is validated line by line by `check_repo.py`. It uses the hand-made role, which
  has no permissions, until the Terraform roles replace it. Retired after V-1 (0.8-03,
  2026-12-11): D-25 has no exception again.
- **The hand-made OIDC provider** is imported into the guardrails root (opt-in `import` block),
  never recreated.
- **Cost Explorer** is used only from the audit role, capped per campaign, cached, queried only
  after billing data can settle, and never used as a shutdown mechanism.

## Alternatives considered

- **Keep one deploy role** (ADR 0007 as written). Simplest, but a compromised workload or audit
  step would hold create and delete permissions. Rejected by the owner (separation approved).
- **Customize the repository's OIDC subject to include `job_workflow_ref`.** Puts the workflow
  binding into `sub`, which IAM certainly evaluates, but changes the subject of every workflow in
  the repository and still depends on the claim being present. Kept as V-1 alternative (b).
- **One deploy role for deploy and destroy** (the first offline version). Rejected after review:
  destroy runs without a reviewer, so its credentials must not be able to build or run anything.
- **Required reviewers on every environment.** Gives the most human control, but destroy and
  audit could wait indefinitely for the sole operator. Rejected. The deploy approval gates the run,
  and the watchdog is the backstop.
- **Adopt the hand-made role in Terraform** (option B). Breaks the `pdr-*` naming and `/pdr/`
  path. Rejected by the owner.

## Consequences

- The first real `AssumeRoleWithWebIdentity` (the authentication check) verifies the immutable
  environment subject and the evaluation of `job_workflow_ref`. A failure fails closed, and the
  owner then chooses among the alternatives in document 17, section 5. No trust is relaxed on a
  role that has permissions.
- Every job fits in one role session except the benchmark, whose credential refresh is mandatory
  before C2.
- `campaign.yml` must be moved into place together with the environments and secrets of
  section 11 of document 17.
- Residual risks R1–R8 in section 13 of document 17 stay open. The most significant is trust
  policies on campaign roles, bounded by `pdr-boundary` and audited, not prevented.
