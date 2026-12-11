# G1, G2, A-70 and A-71 IAM changes: offline verification (D-76, D-77)

Recorded 2026-12-11. Offline only: mocked providers, no credentials, no AWS call, no plan against
AWS, no apply. These changes reach AWS only through a guardrails plan and apply, each under a
separate authorization. No account ID, ARN, endpoint or credential appears below; the tests use
the placeholder account `111111111111` and the placeholder VPC `vpc-0123456789abcdef0`.

## 1. Official reference, action by action

Sources: the AWS Service Authorization Reference pages for each service, read on 2026-12-11
through the web-fetch agent.

- **raw**: the row was read in the page text.
- **summary**: the row was seen only in a model-written summary of the page, so it is
  unverified.
- `aws:ResourceTag` means the key is listed for the action's resource type.

### 1.1 Cleanup role removals

| Action | Resource type (* required) | `aws:ResourceTag` | Source | IAM limit applied |
|---|---|---|---|---|
| `ec2:DeleteVpc`, `DeleteSubnet`, `DeleteInternetGateway`, `DeleteRouteTable`, `DeleteRoute`, `DeleteSecurityGroup`, `RevokeSecurityGroupIngress`, `RevokeSecurityGroupEgress`, `DeleteVpcEndpoints`, `DeleteNatGateway` | one required type each | yes | raw | project tag, deployment ID, region |
| `ec2:DetachInternetGateway` | internet-gateway*, vpc* | yes, both | raw | same; both resources must be tagged |
| `ec2:DisassociateRouteTable` | route-table, subnet, internet-gateway, others (none required) | yes, each | raw | same |
| `ec2:ReleaseAddress` | elastic-ip (not required) | yes | raw | same |
| `ec2:TerminateInstances` | instance* | yes (22 keys read in full) | raw | not granted (no instances in a campaign) |
| `ec2:DeleteNetworkInterface`, `DeleteVolume`, `DeleteSnapshot` | one required type each | yes | raw | not granted (service-managed ENIs are untagged; no volumes) |
| `rds:DeleteDBInstance` | db* | yes | raw | project tag, deployment ID, region, `db:pdr-*` |
| `rds:DeleteDBSubnetGroup`, `rds:DeleteDBParameterGroup` | subgrp*, pg* | yes | summary (the `pg` resource row is raw) | same, `subgrp:pdr-*`, `pg:pdr-*` |
| `ecs:DeleteCluster`, `ecs:DeleteTaskDefinitions` | cluster*, task-definition* | yes | raw | tag conditions and `pdr-*` names |
| `ecs:DeregisterTaskDefinition` | **none listed** | — | raw | `"*"` in us-east-1 only (finding F1) |
| `ecs:StopTask` | task* | yes | summary | `task/pdr-*/*` (tasks may be untagged) |
| `logs:DeleteLogGroup` | log-group* | yes | summary | tag conditions and `/pdr/*`, `/aws/lambda/pdr-*` |
| `states:DeleteStateMachine` | statemachine* | yes | raw | tag conditions and `pdr-*` |
| `states:StopExecution` | execution* | yes | raw | `execution:pdr-*:*` (executions carry no tags of their own) |
| `scheduler:DeleteSchedule` | schedule* | **contradictory** (the action row lists it, the resource row does not; schedules cannot be tagged) | raw | `schedule/*/pdr-*` only (gap G-a) |
| `lambda:DeleteFunction` | function* | yes | raw | tag conditions and `pdr-*` |
| `ecr:DeleteRepository`, `ecr:DeleteLifecyclePolicy` | repository* | yes | raw | tag conditions and `repository/pdr-*` |
| `secretsmanager:DeleteSecret` (key secrets) | Secret* | yes | raw | tag conditions and `pdr-*/smart/*` |
| `secretsmanager:DeleteSecret` (RDS master secret `rds!*`) | Secret* | yes, but RDS creates these secrets and they do not carry the campaign's tags | raw | `rds!*` only (gap G-b) |
| `iam:DeleteRole`, `iam:DeleteRolePolicy`, `iam:DetachRolePolicy` | role* | yes | raw | tag conditions and campaign role patterns |
| `s3:DeleteBucket`, `DeleteBucketPolicy`, `DeleteObject`, `DeleteObjectVersion` | bucket*, object* | summary only | summary | campaign bucket names only (gap G-c) |

### 1.2 Tagging

| Fact | Source |
|---|---|
| `ec2:CreateTags` lists `ec2:CreateAction`, `aws:RequestTag` and `aws:TagKeys`. The EC2 guide says that with `ec2:CreateAction`, users "are not permitted to tag any existing resources" | raw (reference and EC2 user guide) |
| Creating with tags needs the tag action in ECS (`CreateCluster`, `RegisterTaskDefinition`), Logs (`CreateLogGroup`), Step Functions (`CreateStateMachine`), Lambda (`CreateFunction`), ECR (`CreateRepository`), Secrets Manager (`CreateSecret`), IAM (`CreateRole`) and RDS (`CreateDBInstance`) | raw (API-operation tables), except RDS and parts of ECS and Logs (summary) |
| The untag actions of ECR, Lambda, Secrets Manager, IAM, Step Functions and Scheduler list `aws:TagKeys` | raw |
| No EC2 condition key identifies a default VPC (`ec2:IsDefault` does not exist) | raw |

### 1.3 Evaluation (IAM user guide, raw)

- An explicit deny in any policy overrides an allow.
- A permissions boundary, the identity policy and a session policy combine as an intersection.
- A session policy cannot grant more than the role's policy.

## 2. AWS provider 6.75.0 (source at tag `v6.75.0`, measured)

- `aws_vpc`, `aws_subnet`, `aws_internet_gateway`, `aws_route_table`, `aws_security_group`,
  `aws_eip`, `aws_nat_gateway`, `aws_vpc_endpoint` and `aws_vpc_security_group_ingress_rule`
  send their tags in the creating call (`TagSpecifications`). A separate `CreateTags` happens
  only in partitions that refuse tags on create (`aws_vpc_endpoint`), which does not apply to
  the `aws` partition.
- `aws_default_security_group` calls `updateTags` only when the desired tags, including the
  provider's default tags, differ from the group's. It then revokes every rule
  (`forceRevokeSecurityGroupRules`), and its delete is a no-op.

## 3. Changes (branch `iam-g1-g2-guardrails`)

- **Shared denies → managed policy.** `pdr-github-guardrails` (path `/pdr/`) is attached to
  every GitHub role. The inline policy is updated only after the attachment (`depends_on`).
  Reason: the deploy inline policy was 9,865 of 10,240 characters (measured), so no new Deny
  fitted.
- **G1:**
  - `NetworkRemove`: 13 EC2 removals, with conditions project tag, deployment ID present and
    us-east-1. It is shared by deploy and cleanup.
  - The deploy `Network` statement no longer removes anything.
  - Cleanup `RemoveTagged`: RDS, ECS, Logs, Step Functions, Lambda, ECR, key secrets and IAM,
    under the same conditions.
  - The gaps G-a to G-c keep their name patterns.
- **G2:**
  - `DenyTagRemoval` (every GitHub role, 15 actions).
  - `DenyControlTagRewrite`: a control key on a resource that already has a deployment ID.
  - `DenyTagWrites` on cleanup, run, audit and publish.
  - Deploy: no untag action. `ec2:CreateTags` only through `TagOnCreate` (`ec2:CreateAction` =
    the 10 creating calls).
- **D1:** `DenyDefaultVpc` (by ARN) and `DenyDefaultVpcContents` (`ec2:Vpc`). The IDs come from
  a read-only `aws_vpcs` data source of the guardrails root at plan time and are never
  committed. With no default VPC, both statements are omitted.
- **D2:** `DenyPermanentRemoval` on `pdr:lifecycle = permanent`.
- **A-70:** the VPC's default security group (`aws_default_security_group.locked`) moved to the
  campaign root on the provider alias `aws.untagged` (no default tags). No tags, no rules. A
  module with `configuration_aliases` cannot pass `terraform validate` on its own, hence the
  move. No campaign state exists, so no `moved` block is needed.
- **A-71 (IAM part):**
  - `leases/*`: read and write for deploy, cleanup and the watchdog, read for audit.
  - Deleting a lease is denied with the registry.
  - The watchdog's S3 invariant (D-62) now reads "registry read, leases written".
- **F1 (finding, measured from the reference):** `ecs:DeregisterTaskDefinition` has no resource
  type, so the former statement scoped to `task-definition/pdr-*` could never authorize it, and
  a destroy would have been refused. It is now `"*"` in us-east-1 (statement
  `TaskDefinitionRevisions`). This is a hypothesis until C1 confirms it.

## 4. Sizes (measured, `terraform console`, placeholder account)

| Policy | Before | After | Limit |
|---|---:|---:|---:|
| deploy (inline) | 9,865 | 7,904 | 10,240 |
| cleanup (inline) | 7,093 | 5,267 | 10,240 |
| run (inline) | 5,421 | 3,220 | 10,240 |
| audit (inline) | 3,647 | 1,484 | 10,240 |
| publish (inline) | 3,486 | 1,285 | 10,240 |
| `pdr-github-guardrails` (managed, one default VPC) | — | 4,806 | 6,144 |

## 5. Tests (offline, measured)

- `terraform test`, `modules/iam-guardrails`: **20 passed, 0 failed**. New runs:
  - `default_vpc_denied_when_present`;
  - `no_default_vpc_no_empty_statement`;
  - `protected_vpc_ids_must_be_vpc_ids`;
  - `g1_cleanup_removals_need_project_tags` (also: every cleanup action is a deploy action);
  - `g2_control_tags_cannot_be_removed_forged_or_rewritten`;
  - `a71_leases`.

  `guardrail_denies_on_every_github_role` now checks the managed policy and its attachment to
  every role.
- `tools/terraform/check.sh`: exit 0. Every module and root, the five profiles, TFLint clean,
  Checkov 0 failed. **No Checkov waiver added.**
- Mutation runs, `tools/checks/iam_mutations.py` (new, reproducible): **16 of 16 detected**.
  Covered: G1 (4), G2 (5), D1, D2, A-71 (2), the shared policy left off one role, and A-70 (a
  tagged or an open default group).
- `tests/test_iam_mutations.py` (standard library, in CI) keeps every mutation applicable to the
  current files.
- `check_repo.py`: 0 findings. Unit tests: 375 OK (102 skipped). Ruff: clean.

## 6. Limitations and residual risks

- **Not evaluated by IAM.** Offline tests check policy documents, not decisions. The
  guardrails plan, and C1 afterwards, show real behaviour (R9). Points to watch:
  - F1;
  - G4 (a destroy that needs a non-removal call);
  - whether RDS deletes its managed secret under the deploy or cleanup identity.
- **Gaps:** G-a (schedules), G-b (RDS-managed secret) and G-c (S3 buckets, tag support not
  confirmed) are limited by name pattern only. The code-side ownership cross-check of
  document 19 is their second layer, not a replacement.
- **Re-attribution.** The deploy role can still write tags on `pdr-*` resources that have no
  deployment ID yet. It needs the owner's approval for every run.
- **S3 tags.** `PutBucketTagging` replaces a bucket's whole tag set and lists no `aws:TagKeys`
  in the part of the reference that was read. So `DenyControlTagRewrite` may not stop the deploy
  role from rewriting a campaign bucket's tags. Bounded by the bucket name pattern and the cross-check.
- **Partial reading.** The reference pages were partly read where marked "summary". Each such
  row is listed above.
- **Apply order.** The managed policy is attached before the inline policies shrink
  (`depends_on`). A failed apply between the two steps leaves a role with both the inline and
  the managed denies, which is stricter, not looser.

Spend: USD 0.00.
