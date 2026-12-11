# Guardrails plan for G1, G2, A-70 and A-71 (0.8-12, D-78)

Recorded 2026-12-11. **Plan only.** No apply, import, `state rm`, `force-unlock` or destroy
was run, and no backend was created, migrated or reconfigured.

The raw plan, its JSON and the logs are kept outside the repository, with owner-only
permissions. The sanitized copies there have the account, every ARN and the state bucket name
replaced. No account ID, ARN, endpoint, VPC ID or credential appears below.

**A successful plan is not evidence that the permissions work.** IAM evaluates them only when a
role uses them (R9; see the [validation matrix](../../20-iam-validation-matrix.md)).

## 1. Before the plan (measured)

| Check | Result |
|---|---|
| Identity | the owner's local named profile, an assumed role. Its account equals the account recorded in the applied state's account guard (compared locally, not printed) |
| Working directory | the one approved for the first apply, outside the repository. Only the seven files changed since `46197cc` were replaced (originals kept beside it). The other files matched `main` at `7587d51` |
| Backend | unchanged: S3, key `guardrails/terraform.tfstate`, us-east-1, encryption on, S3 lock file. `.terraform` was not reinitialized |
| Toolchain | Terraform 1.17.3, `hashicorp/aws` 6.75.0, `hashicorp/archive` 2.8.1. The dependency lock file is identical to the repository's |
| State integrity | one object version (written by the migration at 03:18:53Z), no lock file present, 25 resources |
| State correspondence | the same resource addresses, IDs, attributes and outputs as the local pre-migration copy (all 25 compared) |

**Finding.** The remote state's lineage and serial (1) differ from the local pre-migration copy
(serial 31), although the content is identical. This is consistent with the backend migration
writing a new state object. A future comparison must use the remote object, not the local copy.

## 2. Plan result (measured)

Two plans were run:
- `main` at `7587d51`: `Plan: 6 to add, 6 to change, 0 to destroy`.
- `main` plus this pull request's fix (section 5): the same counts. Only the cleanup role's
  inline policy differs between the two plans.

| Action | Resources |
|---|---|
| Add (6) | the managed policy `pdr-github-guardrails` (path `/pdr/`); its attachment to deploy, cleanup, run, audit and publish |
| Change in place (6) | the inline policies of the five GitHub roles; the watchdog's inline policy (the lease statement) |
| Replace | none |
| Destroy | none |
| Unchanged (24) | the account guard; the GitHub OIDC provider; the boundary policy; the six roles themselves (trust policies unchanged); the budget; the alert topic and its policy; the watchdog function, log group and schedule; the scheduler role and policy; the state bucket and its six configuration resources |

**Drift (13 entries, all benign, checked one by one).** The plan reports objects "changed
outside Terraform". These are values the refresh read for the first time:
- each role's computed `inline_policy`, equal to the inline policy resource that manages it;
- the bucket's computed versioning, lifecycle and policy, equal to their own resources;
- the topic's computed policy;
- `null` becoming `{}` or `[]` (tags, metrics, layers).

No managed setting differs from the configuration.

## 3. IAM differences (measured from the plan JSON)

### 3.1 Moved, not removed

The eight shared denies leave each GitHub role's inline policy and appear in the managed policy
**unchanged**:
- `DenyIdentityOutsideCampaignRoles`;
- `DenyIdentityEscalation`;
- `DenyWatchdogChanges`;
- `DenyCostAndAuditControls`;
- `DenyAlertTopicChanges`;
- `DenyStateBucketChanges`;
- `DenyOtherRegions`;
- `DenyRegistryDeletion`, now with `leases/*` added. This is the only difference, and it
  strengthens the deny.

Role-specific denies stay inline and identical: `DenyStateAndRegistryWrites`,
`DenyPassingKeyRoles` and `DenyRegistrySettings`.

### 3.2 New denies (managed policy, every GitHub role)

- `DenyTagRemoval`;
- `DenyControlTagRewrite`;
- `DenyPermanentRemoval`;
- `DenyDefaultVpc` and `DenyDefaultVpcContents`: **one** default VPC was found in us-east-1 and
  is denied by ARN and by `ec2:Vpc`.

Inline `DenyTagWrites` is added to cleanup, run, audit and publish. The managed policy has
4,806 of 6,144 characters.

### 3.3 Narrowed

| Role | Change |
|---|---|
| deploy | untag actions removed (`ec2:DeleteTags`, `ecr`, `ecs`, `iam`, `lambda`, `logs`, `rds`, `states`); the 13 EC2 removals now need the project tag, a deployment ID and the region; `ec2:CreateTags` only inside the 10 creating calls |
| cleanup | `ec2:DeleteTags` and `rds:RemoveTagsFromResource` removed; every removal is tag-conditioned (EC2, RDS, ECS, Logs, Step Functions, Lambda, ECR, key secrets, IAM) except the documented name-scoped gaps (schedules, `rds!*` secrets, buckets) |

The inline policy sizes go from deploy 9,865 to 7,904, cleanup 7,093 to 5,560, run 5,421 to
3,220, audit 3,647 to 1,484 and publish 3,486 to 1,285.

### 3.4 Widened (each one intended)

| Role | Grant | Reason |
|---|---|---|
| deploy, cleanup | `s3:GetObject`, `s3:PutObject` on `pdr-tfstate-*/leases/*` | A-71 lease |
| audit | `s3:GetObject` on `leases/*` | the audit reads leases |
| watchdog | `s3:PutObject` on `leases/*` (with `GetObject`) | A-71: one protocol for every actor |
| deploy, cleanup | `ecs:DeregisterTaskDefinition` on `"*"` in us-east-1 | F1: the action has no resource type, so the former scope never matched. The ownership check moves to code (cleanup F1 checks) |
| cleanup | removals in one `RemoveTagged` statement over the union of the resource patterns | each action applies only to its own resource type, and every one now needs the tags |
| cleanup | `scheduler:DeleteSchedule` and `secretsmanager:DeleteSecret` (`rds!*`) in one statement | as before: by name only (gaps G-a, G-b) |

No action is added to any role beyond these.

## 4. Preserved

- **OIDC provider:** no-op. No client ID, thumbprint or tag change.
- **Permanent resources:** the state bucket and its configuration, the budget, the alert topic,
  the watchdog (still dry-run and its schedule disabled, unchanged) and the boundary are all
  no-op. Trust policies are unchanged.

## 5. Finding in the merged change, and its fix

The plan review found a **regression of PR #9**: the cleanup role lost
`s3:GetAccelerateConfiguration`, `s3:GetReplicationConfiguration` and
`secretsmanager:GetResourcePolicy`.

The AWS provider calls these when a destroy refreshes `aws_s3_bucket` and
`aws_secretsmanager_secret`, so a cleanup destroy would have been refused before deleting
anything. That fails closed, but the cleanup would have been unusable.

The fix restores them: the two S3 reads in `Buckets`, and the secret read in a new `SecretReads`
statement scoped to the key secrets and `rds!*`. It also adds a guard that every read the deploy
role holds is also held by the cleanup role, plus mutation 17. **The apply must use a revision
that includes the fix.**

## 6. Effective order and partial-apply risks

Terraform order, from the configuration:
1. Create the managed policy.
2. Attach it to the five roles. The attachments reference the policy ARN.
3. Update the five inline policies. `depends_on` covers all five attachments, so no inline
   policy shrinks before every attachment exists.

The watchdog update has no dependency on the attachments.

| Failure point | State left | Effect |
|---|---|---|
| Policy creation fails | nothing changed | none |
| Some attachments fail | managed denies on some roles; no inline policy changed | stricter (the denies are duplicated) |
| Some inline updates fail | each `PutRolePolicy` is atomic per role, so every role has either its old or its new inline policy, plus the managed denies | never looser than before |
| **IAM propagation** | the attachment is eventually consistent. For a few seconds after step 3 a role may run without the old inline denies and before the managed denies are visible everywhere | **residual risk** |

Mitigation: apply when no workflow holds a role session. No campaign exists, so a session needs
a manual run, and the deploy environment has a reviewer. The permissions boundary keeps its own
denies (state objects and the watchdog) through the window. A two-step apply (attachments first,
then a pause) would close the window but needs `-target`, which is not proposed without owner
approval.

## 7. Cost

- USD 0.00 measured for the plan session: STS, IAM and S3 reads have no list price.
- Estimated cost of the change: USD 0.00 a month. Managed policies and attachments have no
  price. A lease write costs about USD 0.000005 at the S3 PUT list price (estimate).

## 8. Not shown

- That any permission works. Only a role's real use proves that (the validation matrix).
- That the IAM propagation window is harmless. That is a reasoned estimate, not measured.
- That the apply succeeds. **Apply is not authorized.**
