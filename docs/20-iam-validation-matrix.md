# 20. IAM validation matrix (D-78)

Status: plan for future validation. Nothing in this document was run against AWS except the
guardrails plan of 2026-12-11 ([evidence](evidence/v0.8.0/guardrails-plan-g1g2.md)). Each later
level needs its own authorization.

Policy documents are tested offline. Whether IAM grants or refuses a real call can only be shown
by evaluating that call. This matrix places every permission the campaign depends on at the
lowest level that can prove it.

## 1. Levels

| Level | What it shows | What it cannot show | Cost and authorization |
|---|---|---|---|
| **S: static** | the policy document has the intended statements: `terraform test` with mocks (20 IAM runs), the mutation runs (17), Checkov, sizes | that IAM interprets the document as intended; that a service calls the actions assumed | offline; done |
| **P: plan** | the documents and resources AWS would receive, the dependency order, the absence of destroys and replacements | any evaluation | AWS reads; done once (D-78) |
| **M: IAM simulation** | `iam:SimulateCustomPolicy` and `iam:SimulatePrincipalPolicy` evaluate an action, a resource ARN and context keys against the identity policies, the boundary (custom simulation accepts it) and explicit denies | session policies; service-side calls (forward access, service-linked roles); values the caller must supply by hand, such as `aws:ResourceTag/*` and `ec2:CreateAction`, so a wrong context gives a wrong answer; resource policies of other accounts | read-only API, no charge; **needs authorization**; results are hypotheses about real calls |
| **A: real call outside a campaign** | the real decision for a call that creates nothing chargeable, such as a `DryRun` EC2 call or a call on a missing resource that fails on authorization or on absence | calls that need a live resource | needs authorization; may need a session of the role (a workflow) |
| **C: C1 only** | the provider's real call sequence (refresh, create, tag, delete) and service-side behaviour | — | the C1 campaign (D-72, USD 3) |

## 2. Matrix

The **Level** column gives the lowest level that can confirm each row. Rows marked "C" stay
hypotheses until C1, whatever passed before.

| # | Permission or protection | S (done) | Next level | Why that level |
|---|---|---|---|---|
| 1 | **ECS:** `ecs:DeregisterTaskDefinition` allowed on `"*"` in us-east-1 (F1) | yes | M then C | the action has no resource type in the reference. Simulation shows that `"*"` matches; only the destroy shows Terraform's call succeeds. The code-side ownership check of the cleanup (document 19, F1) is tested offline |
| 2 | **ECS:** `DeleteCluster`, `DeleteTaskDefinitions` under the tag conditions | yes | M then C | the condition needs real resource tags. Simulation takes them as context. C1 shows that the tags set at creation are the ones the delete sees |
| 3 | **ECS:** `StopTask` on `task/pdr-*/*` (summary-only reference row) | yes | M | resource pattern |
| 4 | **RDS:** `DeleteDBInstance` with the tags; dependent actions not needed when the final snapshot is skipped (hypothesis) | yes | C | dependent actions are evaluated only during a real delete |
| 5 | **RDS:** `DeleteDBSubnetGroup`, `DeleteDBParameterGroup` with the tags (summary-only reference rows) | yes | M then C | first confirm that the condition key is supported. If it is not, the delete is refused (fails closed) and the gap is documented |
| 6 | **RDS-managed secret** (`rds!*`): RDS deletes it with the instance; `DeleteSecret` by name is kept for a leftover secret | yes | C | the secret is created and deleted by RDS on the caller's behalf. Whether the caller needs `secretsmanager:DeleteSecret` is shown only by C1 |
| 7 | **S3:** bucket deletes by name only (gap G-c), `DenyStateBucketChanges` and `DenyRegistryDeletion` | yes | M | the explicit denies on the state bucket and its keys are pure document logic, so simulation is a meaningful proof |
| 8 | **S3:** `PutBucketTagging` and `aws:TagKeys` (control-tag rewrite on buckets) | yes (documented gap) | reference review, then M | the reference must first state which condition keys the action supports. The cleanup never relies on bucket tags alone (document 19) |
| 9 | **S3:** destroy refresh reads (`GetAccelerateConfiguration`, `GetReplicationConfiguration`, `secretsmanager:GetResourcePolicy`) | yes (guard added after the plan review) | C | the provider's refresh sequence |
| 10 | **Schedules:** `scheduler:DeleteSchedule` by name (schedules cannot be tagged, gap G-a) | yes | M | name pattern |
| 11 | **Security groups:** `DeleteSecurityGroup`, revokes under the tags; the VPC's default group locked without tags (A-70) | yes | M (removals), C (A-70) | simulation for the conditions. Only the real `aws_default_security_group` create shows that provider 6.75.0 makes no `CreateTags` call (source-read, not run) |
| 12 | **EC2 tagging:** `ec2:CreateTags` only with `ec2:CreateAction` (TagOnCreate) | yes | M then C | simulation with and without the context key. C1 shows every create sends its tags |
| 13 | **Tag protection:** `DenyTagRemoval`; the deploy role's `DenyControlTagRewrite<Key>` (ADR 0015: the resource tag is compared with the request tag, so tagging at creation is allowed) | yes | M, then S (read-only simulation, 34 scenarios) | C1 rc.2 cycle 1 measured that six services put the request's tags in `aws:ResourceTag` at creation; the simulator cannot show which keys a service sends, so the next C1 deploy is the proof |
| 14 | **Default VPC:** `DenyDefaultVpc` (ARN), `DenyDefaultVpcContents` (`ec2:Vpc`) | yes; plan found 1 VPC | M | simulation with the real ARN, run in a session that does not print it. **Not effective for `DeleteNatGateway` and `DeleteVpcEndpoints`** (no `ec2:Vpc` key; M-pre W12): see row 14a |
| 14a | **F-12 (D-82):** `pdr-github-network-guardrails` and the watchdog's six tag denies for NAT gateways and VPC endpoints; code checks of the deployment's VPC and name | offline: `terraform test`, offline policy evaluation, 12 IAM and 7 code mutations | M (new M-pre), then A (dry-run proposal) | IAM sees tags only; the default VPC and another deployment are kept by the code. Static, simulated, application and AWS-validated levels are listed in the [record](evidence/v0.8.0/f12-nat-endpoint-protection.md), section 4 |
| 15 | **Permanent resources:** `DenyPermanentRemoval` | yes | M | document logic |
| 16 | **Leases** (A-71): Get and Put on `leases/*`; delete denied; conditional writes (`If-None-Match`, `If-Match`) | yes | M (IAM), A (conditional writes) | the 412 and 409 behaviour of conditional writes is S3 behaviour. Offline tests use a fake that follows the documented behaviour. A real conditional write on the state bucket is an A-level test |
| 17 | **Session policy** of the cleanup plan job (read-only intersection) | design | A | session policies are outside simulation. The plan job must show `AccessDenied` on a write |
| 18 | **Shared managed policy** attached before the inline policies shrink | yes (plan order) | apply, then M | the attachment exists only after an apply |
| 19 | **Boundary** on roles the deploy role creates | yes | M then C | `iam:PermissionsBoundary` condition |
| 20 | **OIDC trust** per environment and `job_workflow_ref` | V-1 (real) | done for deploy; A for the other environments | each role's trust is exercised only when its workflow first runs |

## 3. Proposed order (each step needs its own authorization)

0. **A new guardrails plan from `main`** (section 5): the D-78 plans are stale for the watchdog
   package. Optionally, level M-pre on the planned policy documents before the apply.
1. Apply of the guardrails with the cleanup-read fix, from that new plan.
2. Simulation (M) of rows 1–3, 5, 7, 10–16 and 19, from a local session. Results are recorded
   sanitized. Cost USD 0.00.
3. Level A: a conditional-write test of a lease on the state bucket (row 16), and the session
   policy of the cleanup plan job (row 17).
4. C1: rows 4, 6, 9, 11 (A-70) and 12, together with the CloudTrail review that narrows
   the roles afterwards.

A refusal at any level fails closed: the campaign or cleanup stops and the evidence is kept. No
permission is widened without a recorded decision.

## 4. Protocols by level (prepared 2026-12-11; none run)

Nothing below has been run. Each level needs the owner's specific authorization, given for that
level and that session. Identifiers (account, ARNs) are used inside the session and never printed;
evidence passes `tools/security/sanitize.py` before it is kept.

### 4.1 Level S: static (done, repeatable offline)

| Field | Content |
|---|---|
| Objective | the policy documents contain what the design says, and nothing more |
| Tools | `tools/terraform/check.sh` (`terraform test` with mocks, TFLint, Checkov), `tools/checks/iam_mutations.py` (17), `tools/checks/lease_mutations.py` (28), `tests/test_cleanup_template.py`, the session-policy fit test in `tests/test_cleanup.py` |
| Permissions, AWS calls, resources | none |
| State change, cost | none; USD 0.00 |
| Evidence | CI logs of the `terraform`, `checks` and `adapters` jobs |
| Acceptance | every test and mutation passes |
| Limits | proves the text, never IAM's decision or a service's behaviour |

### 4.2 Level M: IAM policy simulation

| Field | Content |
|---|---|
| Objective | IAM's evaluation of rows 1–3, 5, 7, 10–16 and 19 for chosen actions, resources and context keys, including the expected **denials** |
| Tools | `aws iam simulate-principal-policy` (applied roles) and `aws iam simulate-custom-policy` (policy documents, before or after the apply: **M-pre** uses the planned JSON from the plan file, so it can run before any apply) |
| Permissions needed (the owner's local session) | `iam:SimulatePrincipalPolicy`, `iam:SimulateCustomPolicy`, `iam:GetRole`, `iam:GetRolePolicy`, `iam:ListRolePolicies`, `iam:ListAttachedRolePolicies`, `iam:GetPolicy`, `iam:GetPolicyVersion`; `sts:GetCallerIdentity` |
| AWS calls | IAM read and simulation APIs only, plus one STS identity call |
| Resources involved | the six roles under `/pdr/`, `pdr-boundary`, `pdr-github-guardrails`; resource ARNs passed as simulation input (built in the session from the account ID, never printed) |
| State change | **none**: simulation evaluates, it does not call the simulated action |
| Cost | IAM has no charge for these calls (AWS IAM pricing page; to be re-read at the time) — USD 0.00 (estimate) |
| Evidence | a sanitized JSON per row: action, resource pattern with the account masked, context entries, `EvalDecision` (`allowed`, `explicitDeny`, `implicitDeny`), matched statement IDs; the command list; tool versions |
| Acceptance | every expected decision matches, **both ways**: allowed with the right tags, region and names; denied with a foreign or missing `pdr:project`, another `pdr:deployment-id`, another region, the default VPC's ARN, `pdr:lifecycle = permanent`, the state bucket, a lease delete, a tag removal, `ec2:CreateTags` without `ec2:CreateAction`, a role without `pdr-boundary` |
| Limits | session policies are not evaluated as an intersection (row 17 needs level A); service-side calls (RDS deleting its secret, forward access sessions) are not simulated; context keys are what the operator supplies, so a wrong context gives a wrong answer; S3 bucket ABAC behaviour is not simulated |
| Dependencies | authorization of the session; for the applied roles, the apply (step 1); for M-pre, only a current plan file |

### 4.3 Level A: real calls outside a campaign

| Field | Content |
|---|---|
| Objective | (A1) S3 conditional-write behaviour on the real state bucket for the lease (row 16); (A2) the cleanup plan job's session policy refuses a write (row 17); (A3) each environment's OIDC trust on first use (row 20) |
| Tools | A1: the lease library through a small script (`lifecycle/pdr_lifecycle/lease.py`, `S3Store`) from the owner's local session; A2 and A3: a workflow run of `cleanup.yml` in `plan` mode, which requires moving the template into `.github/workflows/` (separate authorization, D-25 rule) |
| Permissions needed | A1: `s3:GetObject`, `s3:PutObject` on one test key under `leases/` (the owner's identity, not a project role: this tests S3, not the roles' IAM); A2: the cleanup role through OIDC; plus `ec2:Describe*` with `DryRun` |
| AWS calls | A1: about 6 `GetObject` and 6 conditional `PutObject` on `leases/validation-<UTC>.json` (create, conflicting create expecting 412, update with a stale ETag expecting 412, update with the current ETag, release); A2: the plan stage's reads, then one write attempt that must be refused (an EC2 delete call with `DryRun=true`, expecting `UnauthorizedOperation`, not `DryRunOperation`) |
| Resources involved | A1: one new lease object, no other key; A2: none created; the call targets an identifier that does not exist |
| State change | A1: **yes, one small object** that no project role may delete (`DenyRegistryDeletion`); it stays as a released lease, removable only by the owner's break-glass; versions expire after 30 days. A2: none (`DryRun`) |
| Cost | A1: about 12 requests, under USD 0.0001 (estimate); A2: runner minutes free for a public repository, API calls free |
| Evidence | sanitized transcript of status codes (200, 412, 409 if any), the object's final JSON without identifiers; for A2 the job log after `sanitize.py` and the error code |
| Acceptance | A1: exactly the documented codes, the final object `released`, generation as expected; A2: the write is refused by the session policy, the plan stage completes |
| Limits | A1 runs as the owner, so it shows S3 semantics, not the roles' IAM; A2 shows one refused action, not every one; neither shows a real deletion |
| Dependencies | the apply; A2 and A3 need the template in place, which needs its own authorization |

### 4.4 Level C: the C1 campaign

| Field | Content |
|---|---|
| Objective | rows 4, 6, 9, 11 (A-70) and 12: the provider's real call sequence (create with tags, refresh, destroy), RDS deleting its managed secret and backups, the default security group without `CreateTags`, every create sending its tags |
| Tools | the campaign workflow (`campaign.yml` with `campaign.py`, not written), Terraform, the residual audit, CloudTrail event history (free, 90 days, management events) |
| Permissions needed | the deploy, run, cleanup and audit roles as applied |
| AWS calls | the whole C1 lifecycle |
| Resources involved | the C1 smoke profile's resources, all tagged and registered |
| State change | **yes**: creation and removal of the campaign deployment |
| Cost | estimate USD 2.16 to 2.26 against the USD 3 allocation (D-72) |
| Evidence | sanitized Terraform logs, the residual audit, the registry status `audited-clean`, a CloudTrail review (principal, action, error code for every call by the project roles), the billed cost when available |
| Acceptance | deploy and destroy succeed; no `AccessDenied` other than expected denials; the audit is clean; CloudTrail shows only the project roles acting on project resources; spend within USD 3 |
| Limits | one profile, one run: a permission used only by other profiles (benchmark, HA) stays unproven |
| Dependencies | every gate of document 19, section 8, including the campaign side of the lease |

## 5. State of the D-78 guardrails plan (review, 2026-12-11)

- **Run:** yes, twice, on 2026-12-11 (UTC):
  - 13:52:44Z, `main` at `7587d51`;
  - 13:56:33Z, with the D-78 fix `ab90077`.
- **Tools:** Terraform 1.17.3, `hashicorp/aws` 6.75.0, `hashicorp/archive` 2.8.1. The lock file
  was identical to the repository's.
- **Result** (sanitized, [evidence](evidence/v0.8.0/guardrails-plan-g1g2.md)):
  - 6 to add (the managed policy and five attachments), 6 to change (five GitHub inline policies
    and the watchdog's lease statement), 0 to replace or destroy;
  - 24 unchanged, among them the OIDC provider and every permanent resource (state bucket and
    its configuration, budget, alert topic, watchdog function, schedule and log group).
- **Coverage:** the second plan includes G1, G2, A-70 (IAM part), A-71 (lease paths) and the
  D-78 read fix.
- **Since then:** `infra/terraform/` has not changed (`ab90077` to `6334336`). The watchdog
  package (`archive_file`, source `lifecycle/`) has: PRs #11 and #12 changed `inventory.py` and
  added `lease.py` and `cleanup.py`. The plans were made with the `lifecycle/` of `46197cc`.
  - **A plan from `main` would also show an in-place update of `aws_lambda_function.watchdog`**
    (new package hash). The deployed handler's behaviour changes only through `inventory.py`:
    VPC attributes are added, and the schedule stays disabled and the mode dry-run.
  - **The saved plan files are therefore stale with respect to `main`.** Applying them would
    deploy policies matching `main` but a watchdog package older than `main`.
- **Needed before any apply:** a new plan from `main`, under its own authorization. Expected, as a
  hypothesis: the same 6 to add, and 7 to change (the watchdog function added), 0 to destroy. Any
  other difference blocks the apply.
- **Done (D-80, 2026-12-11 15:40Z):** the plan from `6334336` gave exactly 6 to add, 7 to change
  and 0 to destroy. The twelve IAM changes are identical to the D-78 plan. The Lambda change is
  its code hash only, and the watchdog stays in dry-run with its schedule disabled. M-pre: 74
  scenarios, 70 as expected, 4 differing with no weaker protection; findings for the watchdog's
  own policy ([evidence](evidence/v0.8.0/guardrails-plan-main-6334336.md)). This plan becomes
  stale when the watchdog integration is merged.
- **Done (2026-12-12 02:23Z), replacing `6334336`:** the plan from `0b7ca07`, after every PR of
  the consolidation merged, gives 8 to add, 8 to change and 0 to destroy: the twelve IAM changes
  with A-81 and W4 statements added, W1 and W2 in the watchdog's policy, the W4 bucket policy, the
  watchdog code hash (dry-run, schedule disabled) and the `pdr-images/pipeline` repository.
  M-pre: 95 scenarios, 94 as expected; finding F-12: `ec2:Vpc` does not apply to
  `DeleteNatGateway` or `DeleteVpcEndpoints` in the simulator, so the default-VPC deny may not
  protect them ([evidence](evidence/v0.8.0/guardrails-plan-main-0b7ca07.md)). No apply.
- **F-12 decided (D-82, 2026-12-12):** option 2, implemented offline
  ([record](evidence/v0.8.0/f12-nat-endpoint-protection.md)). The `0b7ca07` plan does not include
  it; a new plan and a new M-pre (the 95 scenarios plus the F-12 ones) follow the merge.
- **Plan and M-pre from `e5183ae` (2026-12-12):** 170 scenarios; the 95 earlier ones as
  expected; F-12: 71 of 75, the four others (V72 to V75) the default-VPC limitation, which the
  simulator does not cover for these two actions
  ([evidence](evidence/v0.8.0/guardrails-plan-main-e5183ae.md)).
- **Applied 2026-12-12 (D-83)** ([evidence](evidence/v0.8.0/guardrails-apply-e5183ae.md)).
  Level "applied" reached for rows 1 to 14a; none is AWS-validated yet. Next: plan without
  changes, level M against the real roles, A1 (W4), A2, the F-12 dry run, each under its own
  authorization. V72 to V75 accepted for the apply only.
- **After the apply (2026-12-12):** plan without changes (exit code 0); **level M reached** for
  rows 1 to 14a on the deployed roles and the live bucket policy: the 170 M-pre scenarios give the
  same decisions, V72 to V75 still differ (the limitation, now confirmed on deployed policies),
  16 supplementary W4 scenarios per role match. Next: A1 (protocol prepared), A2, the F-12 dry run
  ([evidence](evidence/v0.8.0/guardrails-post-apply-validation.md)).
- **A1a (2026-12-12), complete with limitations.** Run on the real bucket with the operator's
  session. The first run stopped at step 6; it was resumed from step 7 under D-84.
  - **Shown:** conditional create and renewal, with 412 for an existing key and for a stale ETag;
    one winner in each of ten contests; the lease code's acquire, renew, adopt and release.
  - **W4 shown on a real request:** the unconditional write was refused (403). Both deletions were
    refused (403), with S3 naming a resource-based policy deny.
  - **Refused by S3 itself (501), so W4 not shown:** `If-Match: *` and `If-None-Match` other than
    `*`. These two stay simulator-only (B5, B3).
  - **Plain HTTP:** simulator only (B8), by decision; to review before C1.
  - **Not in A1a:** the GitHub roles (A1b) and the session policies (A2).
  - Evidence: [first run](evidence/v0.8.0/a1a-lease-validation.md),
    [resumption](evidence/v0.8.0/a1a-resumption.md).
- **A1b (the GitHub roles): prepared offline (D-85, option B), not run.**
  - The roles' trusts accept only their workflow files on `main`, so A1b runs from a
    validation-only `campaign.yml` that can do nothing else. It is not active.
  - Each role has expected outcomes from level M (hypotheses).
  - Rehearsed against moto: 16 scenarios. A-80 stays deferred: the run role has no lease access.
  - **Level A for the four campaign roles: done (D-88).**
    - Run 49024253617 passed 29/29: deploy 10, cleanup 12, run 4, audit 3.
    - CloudTrail shows one assume-role per job.
    - The results agree with the expectations of [the activation record](evidence/v0.8.0/a1b-activation.md),
      section 9 ([results](evidence/v0.8.0/a1b-results.md)).
    - Not covered: the publish role, the trusts' negative cases, and session policies (A2). The expected results per role
    distinguish OIDC authentication, assumed identity, positive and negative permissions, W4,
    the `PDR_STATE_BUCKET` check, isolation and logical release
    ([record](evidence/v0.8.0/a1b-activation.md), section 9).
  - [Design](evidence/v0.8.0/a1b-option-b.md).

