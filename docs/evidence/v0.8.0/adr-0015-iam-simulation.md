# ADR 0015: read-only IAM simulation of alternative A (2026-12-14)

Owner-authorized (D-97), read only: `iam:SimulateCustomPolicy` from the owner's profile. Nothing in
the account was changed. The script ran outside the repository. Resources are shown by label, and
no account ID or ARN is recorded.

## Method

- **Policies:** the deploy role's applied policies, read on 2026-12-14: the inline allow policy, the
  shared deny policy `pdr-github-guardrails` (16 statements, 5,770 characters) and
  `pdr-github-network-guardrails`. The role has no permissions boundary.
- **Three configurations:**
  - **current:** as applied.
  - **proposed:** the shared policy without `DenyControlTagRewrite`, plus a new deploy-only
    policy with one deny per control key. Each deny matches when `aws:TagKeys` contains the key,
    `aws:ResourceTag/<key>` is not null, and `aws:ResourceTag/<key>` differs from
    `${aws:RequestTag/<key>, 'absent'}`.
  - **old+new:** both the old statement and the new policy.
- **Creation context:** `aws:ResourceTag/*` equals `aws:RequestTag/*`. That is the behaviour
  inferred from C1 rc.2 cycle 1 ([record](c1-rc2-cycle-1.md)).
- **Statement attribution:** each matching deny is named by simulating that statement alone.
- **Variant without a default value** (`${aws:RequestTag/<key>}`): same decisions in all 34
  scenarios.

## Results: 34 scenarios, 0 mismatches against the expected decision

| ID | Scenario | Action | Resource | Expected (proposed) | Proposed | Current | Old+new | Deny statement (proposed) |
|---|---|---|---|---|---|---|---|---|
| 1-iam-create | create with valid control tags (tag on create: ResourceTag = RequestTag) | `iam:CreateRole` | role | allowed | **allowed** | allowed | allowed | – |
| 1-iam-tag | its tag action at creation | `iam:TagRole` | role | allowed | **allowed** | explicitDeny | explicitDeny | – |
| 4-iam | change pdr:deployment-id of an existing resource | `iam:TagRole` | role | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteDeploymentId` |
| 1-logs-create | create with valid control tags (tag on create: ResourceTag = RequestTag) | `logs:CreateLogGroup` | loggroup | allowed | **allowed** | allowed | allowed | – |
| 1-logs-tag | its tag action at creation | `logs:TagResource` | loggroup | allowed | **allowed** | explicitDeny | explicitDeny | – |
| 4-logs | change pdr:deployment-id of an existing resource | `logs:TagResource` | loggroup | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteDeploymentId` |
| 1-secretsmanager-create | create with valid control tags (tag on create: ResourceTag = RequestTag) | `secretsmanager:CreateSecret` | secret | allowed | **allowed** | allowed | allowed | – |
| 1-secretsmanager-tag | its tag action at creation | `secretsmanager:TagResource` | secret | allowed | **allowed** | explicitDeny | explicitDeny | – |
| 4-secretsmanager | change pdr:deployment-id of an existing resource | `secretsmanager:TagResource` | secret | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteDeploymentId` |
| 1-rds-create | create with valid control tags (tag on create: ResourceTag = RequestTag) | `rds:CreateDBInstance` | db | allowed | **allowed** | allowed | allowed | – |
| 1-rds-tag | its tag action at creation | `rds:AddTagsToResource` | db | allowed | **allowed** | explicitDeny | explicitDeny | – |
| 4-rds | change pdr:deployment-id of an existing resource | `rds:AddTagsToResource` | db | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteDeploymentId` |
| 1-ecs-create | create with valid control tags (tag on create: ResourceTag = RequestTag) | `ecs:CreateCluster` | cluster | allowed | **allowed** | allowed | allowed | – |
| 1-ecs-tag | its tag action at creation | `ecs:TagResource` | cluster | allowed | **allowed** | explicitDeny | explicitDeny | – |
| 4-ecs | change pdr:deployment-id of an existing resource | `ecs:TagResource` | cluster | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteDeploymentId` |
| 1-sns-create | create with valid control tags (tag on create: ResourceTag = RequestTag) | `sns:CreateTopic` | topic | allowed | **allowed** | allowed | allowed | – |
| 1-sns-tag | its tag action at creation | `sns:TagResource` | topic | allowed | **allowed** | explicitDeny | explicitDeny | – |
| 4-sns | change pdr:deployment-id of an existing resource | `sns:TagResource` | topic | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteDeploymentId` |
| 2-iam | create without the control tags | `iam:CreateRole` | role | report | **allowed** | allowed | allowed | – |
| 2-sns | create without the control tags (SNS requires them) | `sns:CreateTopic` | topic | implicitDeny | **implicitDeny** | implicitDeny | implicitDeny | – |
| 3 | idempotent rewrite of the same control tags | `iam:TagRole` | role | allowed | **allowed** | explicitDeny | explicitDeny | – |
| 5 | change pdr:expires-at | `iam:TagRole` | role | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteExpiresAt` |
| 6 | change pdr:lifecycle to permanent | `iam:TagRole` | role | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteLifecycle` |
| 6b | change pdr:project | `iam:TagRole` | role | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteProject` |
| 7a | no RequestTag, no ResourceTag, no control key (Name only) | `iam:TagRole` | role | allowed | **allowed** | allowed | allowed | – |
| 7b | control keys on an untagged resource (S3 path: bucket, then tagging) | `s3:PutBucketTagging` | bucket | allowed | **allowed** | allowed | allowed | – |
| 7c | control key in TagKeys, ResourceTag present, RequestTag absent (default value) | `iam:TagRole` | role | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteDeploymentId` |
| 8 | remove a control tag | `iam:UntagRole` | role | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyTagRemoval` |
| 8b | remove a control tag (ECS) | `ecs:UntagResource` | cluster | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyTagRemoval` |
| 9a | re-attribute another deployment's role to this one | `iam:TagRole` | role_other | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteDeploymentId` |
| 9b | same-value write on another deployment's role (no-op) | `iam:TagRole` | role_other | allowed | **allowed** | explicitDeny | explicitDeny | – |
| 10a | tag the watchdog function (permanent) | `lambda:TagResource` | watchdog | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyWatchdogChanges` |
| 10b | tag the guardrails alert topic (permanent) | `sns:TagResource` | guard_topic | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyAlertTopicChanges` |
| 10c | rewrite pdr:lifecycle permanent -> temporary | `iam:TagRole` | role | explicitDeny | **explicitDeny** | explicitDeny | explicitDeny | `DenyControlTagRewriteLifecycle` |

## Findings

1. **The current configuration reproduces the incident.** Each tag action at creation is
   `explicitDeny` in six services, as measured in run 49388094230. The proposed configuration
   allows them.
2. **The old shared deny must go.** With "old+new", the creation is still denied, because an
   added policy cannot neutralize an existing explicit deny.
3. **The controls are kept.** Re-attribution (4, 9a), expiry (5), lifecycle (6, 10c) and project
   (6b) changes are denied, and so are tag removal (8, 8b) and changes to the permanent watchdog
   and alert topic (10a, 10b). Allowed: creation, idempotent rewrites (3, 9b), untagged resources
   (7b) and non-control keys (7a).
4. **The default value works in the simulator** (7c). With a control key in the request, the
   resource tag present and no request tag, the deny matches.
5. **Observation, existing gap (not caused by ADR 0015):** `iam:CreateRole` without the control
   tags is allowed (2-iam). Today only the provider's default tags put them on a role. SNS
   requires them (2-sns). See the targeted review in the implementation pull request.

## Limits

- The simulator evaluates the policies and the context it is given. It does not show which
  context keys a service actually sends when it creates a resource. The creation context here is
  an inference from measured failures, not proof of service behaviour.
- The simulator does not evaluate service control policies or resource policies, and none were
  given.
- Definitive proof is the next C1 deploy with the corrected policy.
