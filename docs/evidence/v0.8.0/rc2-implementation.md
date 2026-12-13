# rc.2 implementation (ADR 0014, D-95): offline record

Recorded 2026-12-13. Offline work only: nothing was applied, tagged, published or dispatched,
and no AWS write was made. Two read-only AWS calls were made from the owner's profile (section 4).
No account ID, ARN, endpoint or credential appears below; policy excerpts use the documented
placeholder account.

**Start here:** sections 2 (D1–D5), 3 (matrix), 9 (what the owner does next).

## 1. Scope

[ADR 0014](../../adr/0014-rc2-c1-corrections.md), accepted with the owner's conditions
(D-95, amendments in the ADR). One pull request carries D1 to D5, the compatibility matrices, the
IAM changes in Terraform, tests, mutation entries and these records. It changes no application
feature and adds no service.

## 2. Results by defect

| ID | Change | Proof (offline) |
|---|---|---|
| D1 | `tools/release/versions.json` holds the stable, candidate and combined patterns; `versions.py` reads it (`fullmatch`, strings only). `gate.py`, `candidate.py` (form only; identity unchanged), `preflight.py`, `campaign.py` and `image_digests.py` use it. Terraform `modules/context` and `schemas/reconciliation.schema.json` carry literal copies | `tests/test_versions.py` (9): Python cases, including the `$`-before-newline trap; the Terraform literal, the schema, the `campaign.yml`, `publish.yml` and `release.yml` patterns equal the contract; the bash ERE engine run against Python on every case. Terraform: 7 new `context` runs (rc.0, `-beta`, no `v`, newline, leading zero refused; rc.2 and rc.12 accepted) and a campaign-root plan with `v0.8.0-rc.2`. `preflight.py` no longer admits `rc.0` |
| D2a | Inventory: the watchdog is identified by its exact name and execution role, and its tags are never read; any other `pdr-watchdog*` function raises. Logs use `ListTagsForResource` on the log group ARN. KMS and SQS stay in the inventory | `tests/test_inventory_d2.py` (10), the matrix (section 3) |
| D2b | S3: only `NoSuchTagSet` means untagged; `AccessDenied` and every other error raise. The project name space (`pdr-*` without the permanent `pdr-tfstate-` and `pdr-guardrails-` buckets) is read; other buckets are counted, not read. An untagged `<prefix>-*` bucket is a resource of the deployment (partial apply). The audit role reads tags and versions of campaign buckets | `tests/test_inventory_d2.py`; `tests/test_cleanup.py` (35) now creates both a foreign-named and a project-named bucket with campaign tags and no state: both survive |
| D2c | Deploy: `AlertTopicCreate` (create and tag only with the project tags in the request) and `AlertTopicChange` (attributes, tag changes, delete only on a tagged topic). Cleanup: `sns:DeleteTopic` under the G1 tag condition. `sns:DeleteTopic` added to `DenyPermanentRemoval` | Terraform run `adr0014_alert_topic`; matrix rows for create, read, update and delete, and negative rows (untagged create, untagged change, other names, control-tag rewrite, the guardrails topic) |
| D3 | `tools/release/ecr_scan_wait.py` replaces `aws ecr wait image-scan-complete` in the `publish.yml` template. Backoff 5, 10, 20, 30 s then 30 s; transient: `ScanNotFoundException`, `ThrottlingException`, `PENDING`, `IN_PROGRESS`; everything else fails at once; deadline 300 s; it never pushes, tags or rescans. The Critical gate after it is unchanged. The active copy `.github/workflows/publish.yml` and `approved-publish.json` are removed (B4); the rc.2 authorization pull request re-activates them | `tests/test_ecr_scan_wait.py` (10), including the O-2 race replay |
| D4 | `tools/release/prepin.py`: before the pin, at X2: the candidate form; requirements and candidate defined at X2, proposed and unpinned; the cumulative cap; every required job passed on X2 or an ancestor within 200 commits (the same `gate.GitHub` as `candidate.py`); the four lifecycle scenarios passed on X2 itself | `tests/test_prepin.py` (6) |
| D5 | The deploy records its phase and `apply_started`, written to `deployment.json` before `terraform apply` is called. `deploy_state()` returns applied, failed before apply, apply interrupted, partial provisioning possible or unknown. Export ends with `skipped: nothing deployed` only for an agreeing pre-apply record set, packages the stage records locally and uploads nothing; every other state refuses as before. No change to destroy, audit, lease or registry | `tests/test_campaign.py` (56): `DeployStateTest` (12 tampered or missing record sets are all `unknown`) and three moto runs: plan failure (export skipped, destroy without state inventories, lease released only by the residual check, audit consistent); a leftover after a pre-apply failure is found and removed, and the registry stays `destroyed`; apply failed or interrupted still refuses the export |

**Also changed:** the cumulative allocation is enforced. A candidate's cap plus the spend
recorded by earlier candidates of the same campaign stays within the allocation (`candidate.py`;
`CumulativeCapTest`). rc.1 is set to `retired` with USD 0.01 recorded (section 6), and rc.2 is
defined `proposed`, unpinned, cap USD 2.99, the same nine required tests. rc.1's tag, image,
digest record, attestation and evidence are unchanged.

## 3. AWS calls against permissions (offline matrix)

`tools/checks/iam_matrix.py` relates every AWS call to the role that makes it. The calls come
from the inventory, probe, sweep, run and collector code (extracted from the AST; a call without
a table entry fails the test) and from a table of each campaign resource type's provider calls.
Each row is evaluated against the role's rendered policies: its inline policy plus
`pdr-github-guardrails` and `pdr-github-network-guardrails`. The evaluator is
`tools/checks/iam_eval.py` (explicit deny over allow; conditions, `IfExists`, set operators).
The rendering, `rendered-policies.json`, is checked against the module by
`tools/checks/iam_render.py --check` in `tools/terraform/check.sh`.

| Source | Rows | Expected |
|---|---|---|
| Inventory (cleanup and audit) | 102 | 100 allow, 2 deny (watchdog tags) |
| Probe and sweep (cleanup) | 57 | 45 allow, 12 not required (with the reason) |
| Run role (smoke, collector) | 11 | allow |
| Terraform, 38 resource types (30 in the C1 profile) | 212 | 193 allow, 19 not required (types outside C1) |
| Negative rows | 38 | deny |
| **Total** | **420** | **0 mismatches** |

**Negative control (measured):** the same rows on `main`'s policies give **24 mismatches**:
KMS and SQS for cleanup and audit, the audit role's S3 tag and version reads, the sweep's topic
delete, five S3 configuration removals, `kms:DescribeKey` for the RDS managed secret, the
capacity providers removal, and the topic's create, tag, set and delete. Removing any one new
statement fails the test (`test_main_policies_fail_the_matrix`).

**Found before X2 by the matrix and the provider source (AWS provider 6.75.0):**

| Finding | Effect on C1 if left | Correction |
|---|---|---|
| The ECS and RDS service-linked roles do not exist in the account (measured, section 4); `DenyIdentityOutsideCampaignRoles` stops every GitHub role from creating them | the first ECS cluster or RDS instance create fails | `roots/guardrails/service-linked-roles.tf` creates them (ECS and RDS by default; ELB allowed for the ALB profiles). The deny is unchanged |
| `CreateDBInstance` with a managed master password needs the caller's `kms:DescribeKey` (RDS user guide) | the database create fails | deploy statement `DatabaseSecretKey`, read only, this account and region |
| The provider deletes `aws_ecs_cluster_capacity_providers` with `PutClusterCapacityProviders` (empty lists) | the cleanup role's destroy fails | `ecs:PutClusterCapacityProviders` in `RemoveTagged` (tag condition) and in `DenyPermanentRemoval` |
| The provider deletes the S3 public access block, ownership controls, encryption and lifecycle resources with the matching delete calls, which IAM authorizes with the `Put*` actions; versioning is suspended with `PutBucketVersioning` | the cleanup role's destroy fails | cleanup statement `BucketConfigurationRemoval` on campaign buckets only |
| Step Functions log delivery | none: the permissions belong to the state machine's role, already granted | none |

**Outside C1, recorded for later profiles (not changed):** the deploy role cannot create, and the
cleanup role cannot delete, load balancers, target groups and listeners (`enable_alb` profiles).
This needs a decision before any ALB profile (C2 or C3).

**Basis of the Terraform rows:** 39 from the provider source, 11 from AWS documentation, 162 from
the provider documentation. The last group, and `CreateDBInstance` on an option group that is not
specified, are hypotheses until the authenticated validation.

**Limit:** the AST, the tables, the evaluator, moto and the Terraform mocks do not prove IAM's
effective decisions. Section 8 closes that gap with IAM's own simulator.

## 4. Read-only AWS calls (owner's profile, measured)

| Call | Result |
|---|---|
| `iam:GetRole` on the four service-linked roles (ECS, RDS, ELB, Application Auto Scaling for ECS) | none exists |
| `budgets:DescribeBudgets` (both budgets) | month-to-date actual USD 0.00, forecast USD 0.30; last updated 2026-12-13 10:59Z, **before** the C1 attempt (17:09Z). The zero does not cover the attempt |

No Cost Explorer query was made.

## 5. IAM changes (rendered with the placeholder account; exact diff)

Statement-level difference between `main` and this branch. The boundary, the watchdog policy, the
network guardrails and the run and publish roles are unchanged.

```text
deploy:     + DatabaseSecretKey    kms:DescribeKey                                        key/* (account, region)
deploy:     + AlertTopicCreate     sns:CreateTopic, sns:TagResource                       pdr-<env>-*-alerts
                                   if aws:RequestTag/pdr:project = payer-data-readiness and aws:RequestTag/pdr:deployment-id present
deploy:     + AlertTopicChange     sns:SetTopicAttributes, sns:TagResource, sns:DeleteTopic  pdr-<env>-*-alerts
                                   if aws:ResourceTag/pdr:project = payer-data-readiness and aws:ResourceTag/pdr:deployment-id present, region
cleanup:    ~ RemoveTagged         + ecs:PutClusterCapacityProviders, sns:DeleteTopic; + pdr-<env>-*-alerts (same tag condition)
cleanup:    + BucketConfigurationRemoval  s3:PutBucketPublicAccessBlock, s3:PutBucketOwnershipControls,
                                   s3:PutEncryptionConfiguration, s3:PutLifecycleConfiguration, s3:PutBucketVersioning
                                   on campaign buckets (pdr-<env>-*), not objects
cleanup, audit: + InventoryListings  kms:ListKeys, sqs:ListQueues  "*" if aws:RequestedRegion = us-east-1
cleanup, audit: + InventoryTagReads  kms:DescribeKey, kms:ListResourceTags, sqs:ListQueueTags  key/*, queue * (account, region)
audit:      + CampaignBucketReads  s3:GetBucketTagging, s3:ListBucketVersions  campaign buckets, not objects
guardrails: ~ DenyPermanentRemoval + sns:DeleteTopic, ecs:PutClusterCapacityProviders
guardrails root: + aws_iam_service_linked_role for ecs.amazonaws.com and rds.amazonaws.com
```

Sizes without whitespace: deploy 9,141 of 10,240; cleanup 6,645; audit 2,120;
`pdr-github-guardrails` 5,770 of 6,144.

**Kept:** every explicit deny (watchdog, guardrails topic, state bucket, registry, image registry,
leases, regions, tag removal and rewrite, permanent removal, default VPC, F-12), the workload
boundary, and the absence of a boundary on the GitHub roles (as applied under D-83).

## 6. Costs (reconciled, D-95)

| Item | Value | Level |
|---|---|---|
| Original estimate for attempt 1 (controller) | USD 1.08: the model's floor for one execution, applied to 0.021 measured hours. **Kept on record** in the [attempt record](c1-attempt-1.md) | estimate, a floor by design |
| Evidence that apply never ran | deploy record: `reason` "terraform plan failed", no apply call; plan log ends at the release validation; administrative inventory 0 resources across 13 services | measured |
| Operations performed | registry read and write, lease create, campaign record and variables, Terraform backend reads: about 30 S3 requests on the state bucket; STS and read API calls without charge | estimate (from the deploy's code path; requests not metered) |
| Incremental cost estimated after the run | USD 0.0002 (S3 requests at list price); no resource-hours | estimate |
| Billed, available | none attributable: the budgets' last update predates the attempt (section 4) | measured |
| Residual request and storage cost | the registry, lease and campaign objects (a few KB) stay in the state bucket: under USD 0.0001 a month | estimate |
| **Reconciled spend of attempt 1** | **USD 0.01**: the higher of attributable billing (not yet available) and the operations estimate, rounded up to the cent. Recorded as rc.1's `recorded_aws_spend_usd`. It may only increase if billing later shows more | estimate, conservative |
| Authorized adjustment | the USD 1.08 floor is not counted against C1 for this attempt only, because apply never started. Any run that starts provisioning keeps the floor. No generic cost-guard bypass | D-95 |

**C1 allocation:** USD 3.00. rc.2's cap is USD 2.99 (3.00 − 0.01), enforced by the cumulative
rule. **Projection (conditional, D-95):** USD 2.46 is the controller's gate formula for rc.2
(E1 1.08 + max(1.08, E1) + 0.30 reserve). USD 2.48 is the cost model's gross estimate for both
lifecycles (6 infrastructure hours, USD 1.91 + 30% contingency). They use different methods and
both stay within USD 2.99; with attempt 1, USD 2.47 and USD 2.49. Without the authorized
adjustment the gate would have been USD 1.08 + 2.46 = USD 3.54, over the allocation. The totals
stay USD 50 with USD 15 reserve; no limit was raised.

## 7. EEF record (EEF 1.0.0; 72 indicators, 58 required, 13 checkpoints unchanged)

| Item | Value | Level |
|---|---|---|
| Defects observed in the run | D1 (release pattern), D2a (four services not listable) | measured |
| Defects found by inspection, preventive | D2b (audit S3 fail-open), D2c (SNS topic); and, by the matrix: the missing service-linked roles, `kms:DescribeKey` for the RDS secret, the capacity providers and S3 configuration removals | measured (not run failures) |
| Earlier defects carried | D3 (0.8-45), D4 (0.8-44) | measured |
| Diagnosis time | run end to design pull request #61 merged: one working session | approximate: no reliable common clock between the agent session and the commit timestamps |
| Implementation time | one working session (this pull request) | approximate |
| Rework | a new candidate (rc.2), one code pull request, a guardrails apply, an authenticated validation, the O-2 steps for rc.2, a new C1 | measured (planned) |
| Human interventions so far | enable `campaign.yml`; dispatch C1; approve the design; merge #61; approve ADR 0014 and the cost reconciliation; next: dispatch `cleanup.yml` plan, disable `campaign.yml`, merge | measured |
| Matrix | 420 rows, 0 mismatches; 24 on `main`'s policies | measured |
| Mutations | IAM 69 of 69 detected (12 new); code 130 of 130 detected (13 new) | measured |
| Costs | section 6 | estimate |
| Offline limits | IAM decisions not proven; the provider-documentation rows are hypotheses | stated |
| Authenticated validation | pending (section 8) | not collected |

Nothing was filled with zeros. The second cycle stays NO-GO; C1 is not complete; the
comparison stays NOT SHOWN EQUIVALENT. The reference kit and the GCP and Azure records are
unchanged.

## 8. Guardrails apply, authenticated validation and recovery (each under its own authorization)

> **Results (2026-12-13):** applied from `5dd0b22` (5 changes, not 4: the watchdog Lambda code);
> the cleanup plan found one more D2 incompatibility. See the
> [authenticated validation record](rc2-authenticated-validation.md).

**Guardrails plan and apply** (as under D-83, from the owner's profile, after this pull request is
merged):

1. Working directory identical to `git archive` of the merge commit; toolchain from
   `tools/terraform/install.sh`; S3 backend, key `guardrails/terraform.tfstate`; no lock.
2. `terraform plan -out` in `roots/guardrails`. **Expected (hypothesis):** 2 to add (the ECS and
   RDS service-linked roles), 4 to change (the deploy, cleanup and audit inline policies and
   `pdr-github-guardrails`), 0 to destroy, no replacement. If a service-linked role exists by
   then, import it instead of creating it.
3. The owner authorizes the apply of that saved plan. Order: the managed policy and the inline
   policies only add allows or denies; no intermediate state grants more than the final one.
4. Post-apply plan: no changes. Watchdog still `DISABLED`.

**Authenticated validation (read only):**

1. `python tools/checks/iam_simulate.py --profile <owner> --out <owner-only folder>/simulate.json`:
   every asserted matrix row as an `iam:SimulatePrincipalPolicy` call on the real role.
   Expected: 0 mismatches. A mismatch on a provider-documentation row corrects the table, never
   relaxes a deny without a new decision.
2. `cleanup.yml` in `plan` mode for `smoke-12131709-1158`: the real inventory under the cleanup
   role, now listing all 13 services. Expected: no listing error; no eligible resource (the
   deployment created none); the lease and the registry entry reported.

**Recovery, path B** (`smoke-12131709-1158`, registry `active`, lease `held`, expired):

1. **Now, owner:** `cleanup.yml` in `plan` mode on the current `main` (dispatch command in the
   pull request). It is read only (plan document, no lease or registry write). Expected with the
   old IAM: `inconsistent`, with the listing errors of D2a. That result is the authenticated
   evidence for D2.
2. After the guardrails apply: `plan` again (validation step 2), then `execute` with the
   confirmation, `verify`, the independent audit, and the registry reconciliation, each under
   the owner's authorization. No break-glass, no forced lease release; the lease's expiry is not
   proof of a clean environment.

**`reconcile` is not read only.** There is no `reconcile.yml`. The campaign's `reconcile` stage
runs under the cleanup role and writes the registry (it demotes an unconfirmed `audited-clean` to
`audit-failed`). The design's mention of a `reconcile.yml` audit-role check is corrected in the
ADR's amendments.

**`campaign.yml`:** the owner disables it until rc.2 is authorized: `gh workflow disable
campaign.yml`. Its template is unchanged by this pull request, so its active copy stays valid
under B4; `cleanup.yml` stays enabled.

## 9. Path to the rc.2 publication

1. The owner merges this pull request (CI green). Commit M.
2. Guardrails plan, apply authorization, apply, post-apply plan (section 8).
3. Authenticated validation and recovery of `smoke-12131709-1158` (section 8), until the registry
   entry is `audited-clean` through the residual audit.
4. X2 = M or a later code commit. The four lifecycle scenarios dispatched on X2 itself, then
   `python tools/release/prepin.py --version v0.8.0-rc.2 --commit <X2>`: every check passes.
5. The rc.2 authorization records pull request (records only, ADR 0011): rc.2 `authorized` with
   commit X2 and its approval row; `publish.yml` re-activated as a byte-for-byte copy of the
   template at X2 with `approved-publish.json`; `approved-campaign.json` naming rc.2.
6. Tag `v0.8.0-rc.2` on X2, publication, attestation, digest record (its digest is shown, not
   presumed equal to rc.1's), O-3 for rc.2, the C1 go/no-go, and a C1 dispatch under its own
   authorization.
