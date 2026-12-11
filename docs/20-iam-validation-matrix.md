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
| 13 | **Tag protection:** `DenyTagRemoval`, `DenyControlTagRewrite` | yes | M | explicit denies: document logic |
| 14 | **Default VPC:** `DenyDefaultVpc` (ARN), `DenyDefaultVpcContents` (`ec2:Vpc`) | yes; plan found 1 VPC | M | simulation with the real ARN, run in a session that does not print it |
| 15 | **Permanent resources:** `DenyPermanentRemoval` | yes | M | document logic |
| 16 | **Leases** (A-71): Get and Put on `leases/*`; delete denied; conditional writes (`If-None-Match`, `If-Match`) | yes | M (IAM), A (conditional writes) | the 412 and 409 behaviour of conditional writes is S3 behaviour. Offline tests use a fake that follows the documented behaviour. A real conditional write on the state bucket is an A-level test |
| 17 | **Session policy** of the cleanup plan job (read-only intersection) | design | A | session policies are outside simulation. The plan job must show `AccessDenied` on a write |
| 18 | **Shared managed policy** attached before the inline policies shrink | yes (plan order) | apply, then M | the attachment exists only after an apply |
| 19 | **Boundary** on roles the deploy role creates | yes | M then C | `iam:PermissionsBoundary` condition |
| 20 | **OIDC trust** per environment and `job_workflow_ref` | V-1 (real) | done for deploy; A for the other environments | each role's trust is exercised only when its workflow first runs |

## 3. Proposed order (each step needs its own authorization)

1. Apply of the guardrails with the cleanup-read fix (D-78 plan).
2. Simulation (M) of rows 1–3, 5, 7, 10–16 and 19, from a local session. Results are recorded
   sanitized. Cost USD 0.00.
3. Level A: a conditional-write test of a lease on the state bucket (row 16), and the session
   policy of the cleanup plan job (row 17).
4. C1: rows 4, 6, 9, 11 (A-70) and 12, together with the CloudTrail review that narrows
   the roles afterwards.

A refusal at any level fails closed: the campaign or cleanup stops and the evidence is kept. No
permission is widened without a recorded decision.
