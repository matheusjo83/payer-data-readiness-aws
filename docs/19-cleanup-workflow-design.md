# Emergency cleanup workflow `cleanup.yml` (backlog 0.8-04): design

Status: **A-63 to A-69 approved by the owner on 2026-12-11, subject to the refinements in this
revision (D-76). A-70 (option a) and A-71 approved with conditions (D-77).** The G1, G2, A-70 and
A-71 IAM changes are implemented offline
([evidence](evidence/v0.8.0/iam-g1-g2-offline.md)) and not applied. **Implemented offline in
PR #11 (merged at `11c345a`) and its review follow-up PR #12 (section 12):** the lease, the cleanup stages, the not-runnable `cleanup.yml` template and
their tests. Not run against AWS, not moved into `.github/workflows/`. AWS spend: USD 0.00.
Sections 1–11 are the approved design; where the build differs, section 12.2 says how and why.

Figures are labelled **measured**, **estimate** or **hypothesis**. "Official reference" means
the AWS Service Authorization Reference, read on 2026-12-11 (section 3).

## 1. Purpose and boundaries

`cleanup.yml` removes everything that belongs to **one registered campaign deployment** when the
campaign workflow cannot: the destroy job failed, timed out or never ran, or the run was
cancelled. It is one of three cleanup paths in document 17, section 12. The other two are the
watchdog and the owner's local break-glass session.

It runs in the reviewer-free environment `aws-campaign-cleanup` with the remove-only role
`pdr-github-cleanup`. That role already trusts `cleanup.yml` on `main`, and `check_repo.py`
already confines the environment to `campaign.yml` and `cleanup.yml`. No new environment or
secret is needed.

Out of scope:

- guardrail, shared or permanent resources;
- other projects, regions or accounts;
- any create, change or run action.

**Principle.** IAM is the boundary. Code checks are defence in depth, never a substitute for an
IAM restriction. Where IAM cannot express a restriction, this document says so and gives the
alternatives (sections 3.3 and 9).

## 2. What exists (repository at `24c7e9c`, measured)

| Item | State |
|---|---|
| `lifecycle/pdr_lifecycle/teardown.py` | `destroy()` (Terraform wrapper, refuses unless the release gate permits deployment), `sweep()` (dependency order, 3 passes, tag-scoped), `audit()` (per-service listing) |
| `lifecycle/pdr_lifecycle/tags.py` | `belongs()` requires both `pdr:project = payer-data-readiness` and `pdr:deployment-id`. Registry entries have status `active`, `destroyed` or `audited-clean` |
| `infra/github/templates/campaign.yml` | `destroy` job (cleanup role) and `audit` job (audit role); `tools/lifecycle/campaign.py` (the C1 controller) is not written |
| Campaign root | S3 backend, `use_lockfile = true`, key `campaigns/<deployment id>.tfstate` (R6). Provider `default_tags` on every resource. The network module adopts the VPC's default security group (`aws_default_security_group`, all rules removed) |
| Watchdog | applied; **schedule disabled, handler in dry-run** (C1 preflight, D-42). Its own delete statement already requires `aws:ResourceTag/pdr:project` |
| Cleanup policy | the deploy statements reduced to removal and read verbs, plus state and registry read and write, `ecs:StopTask` and `states:StopExecution`, plus the shared guardrail Deny statements |

## 3. G1 and G2: IAM review

### 3.1 EC2 actions of the cleanup role, one by one (official reference)

Source: [Actions defined by Amazon EC2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html).
In the applied policy, every action below is granted on `Resource = "*"` with a region condition
only (measured, `modules/iam-guardrails/main.tf`, statement `Network`).

| Action | Resource types (* required) | `aws:ResourceTag` supported | Needed by cleanup | Proposed |
|---|---|---|---|---|
| `DeleteVpc` | vpc* | yes | yes | Allow with tag conditions (3.2) |
| `DeleteSubnet` | subnet* | yes | yes | Allow with tag conditions |
| `DeleteInternetGateway` | internet-gateway* | yes | yes | Allow with tag conditions |
| `DetachInternetGateway` | internet-gateway*, vpc* | yes, both types | yes | Allow with tag conditions (both resources must be tagged) |
| `DeleteRouteTable` | route-table* | yes | yes | Allow with tag conditions |
| `DeleteRoute` | route-table* | yes | yes | Allow with tag conditions |
| `DisassociateRouteTable` | route-table, subnet, internet-gateway, others (none required) | yes, each type | yes | Allow with tag conditions |
| `DeleteSecurityGroup` | security-group* | yes | yes | Allow with tag conditions |
| `RevokeSecurityGroupIngress` | security-group* | yes | yes | Allow with tag conditions |
| `RevokeSecurityGroupEgress` | security-group* | yes | yes | Allow with tag conditions |
| `DeleteVpcEndpoints` | vpc-endpoint* | yes | yes | Allow with tag conditions |
| `ReleaseAddress` | elastic-ip (not required) | yes | yes | Allow with tag conditions |
| `DeleteNatGateway` | natgateway* | yes | yes | Allow with tag conditions |
| `DeleteTags` | about 60 types; `aws:RequestTag`, `aws:TagKeys` | — | **no** | **Remove** (G2) |
| `DeleteNetworkInterface` | network-interface* | yes | not granted today | Not granted. ENIs left by Lambda or ECS are service-managed and untagged, so a tag condition would never match them. The service releases them; the audit reports a blocked VPC deletion, and the next run retries |
| `DeleteVolume`, `DeleteSnapshot`, `TerminateInstances` | volume*, snapshot*, instance* | yes (`TerminateInstances` only partly read) | not granted; the campaign creates no instances or volumes | Not granted. The sweep's handlers for these kinds remain for the audit only |

Two facts from the reference shape the design:

- **No condition key identifies a default VPC** (`ec2:IsDefault` does not exist; `ec2:Tenancy`
  "default" is a tenancy value). Default VPCs are therefore protected by tag absence (3.2) and by
  an explicit Deny on their ARNs (3.2, D2).
- When an action names several resources (`DetachInternetGateway`, `DisassociateRouteTable`), a
  tag condition is evaluated on each authorized resource. Every one must be a campaign resource.

### 3.2 Proposed cleanup statements (A-66, as refined)

- **C1, Allow.** The 13 actions above with `Resource = "*"` and `StringEquals`:
  - `aws:ResourceTag/pdr:project = payer-data-readiness`;
  - `aws:RequestedRegion = us-east-1`.

  This also needs `Null: aws:ResourceTag/pdr:deployment-id = false`: permanent or shared
  resources carry the project tag but no deployment ID.
- **D1, Deny (all GitHub roles).** Every EC2 write on the default VPCs of the account and on
  resources inside them: by ARN for the VPC, and by `ec2:Vpc` for subnets, security groups and
  route tables. The ARNs come from a read-only `aws_vpcs` data source (`isDefault = true`) in
  the guardrails root. With no default VPC, the statement is empty.
- **D2, Deny (all GitHub roles).** Removal actions on resources tagged
  `pdr:lifecycle = permanent`. This tag is reserved for shared resources, for example
  repositories of published images.
- **Other services: done offline.** Every removal action of the cleanup role was checked
  against its service's reference
  ([evidence, section 1](evidence/v0.8.0/iam-g1-g2-offline.md#1-official-reference-action-by-action)).
  - Where `aws:ResourceTag` is supported, the action carries the C1 conditions: RDS, ECS,
    Logs, Step Functions, Lambda, ECR, key secrets and IAM.
  - Three gaps keep the `pdr-*` name pattern as the IAM limit, with the 5.3 cross-check as a
    second layer:
    - G-a: schedules cannot be tagged;
    - G-b: the RDS-managed master secret;
    - G-c: S3 tag support was not confirmed in the reference.
  - **F1:** `ecs:DeregisterTaskDefinition` has no resource type. The former `pdr-*` scope could
    never authorize it, so it is now `"*"` in us-east-1.

### 3.3 G2: control tags (`pdr:project`, `pdr:deployment-id`, `pdr:expires-at`, `pdr:lifecycle`)

**Review of every role (measured, applied policies):**

| Role | Tag-writing or tag-removing actions today |
|---|---|
| deploy | `ec2:CreateTags`, `ec2:DeleteTags` (`Resource = "*"`); `rds:AddTagsToResource`, `rds:RemoveTagsFromResource`; `ecs:`, `logs:`, `states:`, `lambda:`, `ecr:` `TagResource` and `UntagResource`; `secretsmanager:TagResource`; `iam:TagRole`, `iam:UntagRole`; `s3:PutBucket*` (includes bucket tagging). All except EC2 are scoped to `pdr-*` names; the watchdog's are denied |
| cleanup | `ec2:DeleteTags`, `rds:RemoveTagsFromResource` (inherited through the removal verbs) |
| run, audit, publish | none |
| watchdog | none |
| campaign roles (boundary) | none (the ceiling has no tag action) |

Proposed:

1. **Cleanup:** remove `ec2:DeleteTags` and `rds:RemoveTagsFromResource`. The cleanup verb filter
   excludes tag actions by name, so they cannot return through a future deploy change.
2. **Deploy, removal of tags:** remove every untag action (`ec2:DeleteTags`,
   `rds:RemoveTagsFromResource`, `*:UntagResource`, `iam:UntagRole`). Ephemeral create and
   destroy never removes a tag. A later re-apply that drops a tag would fail visibly, which is
   acceptable.
3. **Deploy, EC2 tags:** `ec2:CreateTags` only with `ec2:CreateAction` set to the creating
   actions the campaign uses. The official reference lists the key on `CreateTags`, and the EC2
   guide states that with it users "are not permitted to tag any existing resources". The
   actions are `CreateVpc`, `CreateSubnet`, `CreateInternetGateway`, `CreateRouteTable`,
   `CreateSecurityGroup`, `AuthorizeSecurityGroupIngress`, `AuthorizeSecurityGroupEgress`,
   `CreateVpcEndpoint`, `AllocateAddress` and `CreateNatGateway`. This blocks forging the
   project tag onto a foreign or default resource.
   - **A-70, resolved (option a).** `aws_default_security_group` would tag the VPC's default
     security group after `CreateVpc` created it untagged. The resource now sits in the
     campaign root (`aws_default_security_group.locked`) on a provider alias without default
     tags. Provider 6.75.0 then makes no `CreateTags` call and still revokes every rule.
     There is no `CreateTags` exception and no Checkov waiver.
   - **Confirmed (provider source at `v6.75.0`):** every other EC2 resource of the campaign
     sends its tags in its create call (`TagSpecifications`).
4. **Deploy, other services:** tag writes stay scoped to `pdr-*` names. A Deny is added on
   writing a control key to a resource that already carries a different `pdr:deployment-id`
   (`StringNotEquals` on `aws:ResourceTag` with a `Null` guard), where the service supports both
   keys. It is verified per service as in 3.2.
5. **All roles other than deploy:** an explicit Deny on every tag-writing and tag-removing action,
   so drift cannot add them back.

**Residual (documented):**

- The deploy role, which needs the owner's approval for every run, can still tag `pdr-*` named
  resources of other services. Two layers bound this: the single-active-campaign preflight rule,
  and the ownership cross-check of 5.3 (state against tags).
- Hiding a resource by stripping its tags is no longer possible for any GitHub role. A resource
  in the state without matching tags is reported as an inconsistency (5.3).

## 4. Alternatives for the workflow (A-63, approved)

| Option | Decision |
|---|---|
| **A. Standalone `cleanup.yml`, plan by default, shared stage code** | **Approved** |
| B. Reusable `destroy` of `campaign.yml` | Rejected: changes `job_workflow_ref` and couples the emergency path to the campaign |
| C. Owner's break-glass only | Fallback when GitHub is unavailable (same stage code) |

## 5. Design (option A, refined)

### 5.1 Trigger and inputs

`workflow_dispatch` only, from `main`. Inputs reach the code through `env:`, never inline (zizmor).

| Input | Rule |
|---|---|
| `deployment_id` (required) | `^[a-z0-9][a-z0-9-]{2,62}$`; must name a registry entry of this project in us-east-1 |
| `mode`: `plan` (default) or `execute` | `plan` runs only the plan job |
| `confirm` | for `execute`, must equal `deployment_id`. **Necessary, never sufficient:** every guard below still applies |
| `evidence`: `keep` (default) or `delete-verified` | section 5.7 |
| `evidence_run_id` | the campaign run whose artifact verifies the evidence bucket |

`concurrency: cleanup-${{ inputs.deployment_id }}`, `cancel-in-progress: false`. The group is
separate from the campaign's group, because GitHub keeps one pending run per group and would
replace a queued one. Exclusion across systems is the lease (5.4).

### 5.2 Jobs and time budget

Every job runs in `aws-campaign-cleanup` and assumes `pdr-github-cleanup` itself
(`role-duration-seconds: 3600`, actions pinned by SHA). The permissions are
`contents: read`, `id-token: write`, `actions: read`.

| Job | Session policy (`inline-session-policy`) | Timeout | Work |
|---|---|---|---|
| `plan` | **read only**: `Describe*`, `List*`, `Get*`, `tag:GetResources`, `s3:GetObject` on the registry, lease and campaign state. Every write is denied by IAM for this session | 15 min | guards, cross-check, inventory, eligible set, cost of waiting; plan artifact with a SHA-256 digest |
| `execute` (only `mode = execute`, `needs: plan`) | none (the role's own policy) | 45 min. Internal deadline at 30 min: no new deletion starts after it | lease, revalidation against the plan, stop, destroy, sweep, evidence bucket |
| `verify` (`needs: [plan, execute]`, `if: always()` when execute was requested) | read only, plus `s3:PutObject` on the registry and lease objects | 20 min | residual audit, registry status, lease release, sanitized report, artifact upload |

The final audit and the evidence publication run in their own job, with fresh credentials and a
dedicated time budget. They are never squeezed by a slow destroy.

**Guards in every job, before any other AWS call:**

- **Input guard.** The `deployment_id` regex, `confirm`, and the input combination are checked
  before credentials are requested. A failure exits 2.
- **Identity guard.** `sts:GetCallerIdentity` must return the assumed role `pdr-github-cleanup`,
  in the account named by the role secret. The account ID is masked (`::add-mask::`) before any
  output. A mismatch exits 2.
- **Campaign guard.** The GitHub API is asked for `campaign.yml` and `cleanup.yml` runs in
  progress, and the lease (5.4) is checked.

### 5.3 Ownership cross-check (no decision on tags alone)

A resource is **eligible** only if all of these hold:

1. **Registry.** The entry exists, with project `payer-data-readiness`, region `us-east-1` and
   the deployment ID. Its `name_prefix` and `expires_at` are taken from it.
2. **Tags.** Both ownership tags match. If present, `pdr:expires-at` equals the registry's
   `expires_at`. `pdr:lifecycle = permanent` is never eligible.
3. **State.** A Terraform-managed kind must be in `campaigns/<id>.tfstate`, matched by ID or ARN.
   A kind created outside Terraform is eligible only from a closed list: tasks started by Step
   Functions, log groups created by services, RDS automated backups. It must also pass 4.
4. **Identifiers.**
   - The ARN's account is the caller's, and the region is us-east-1.
   - Named resources start with the registry's `name_prefix`.
   - Unnamed EC2 resources lie in a VPC that is itself eligible.
5. **Protected set.** Not in the protected set: the state bucket, the registry, leases,
   `pdr-watchdog*`, `pdr-guardrails-*`, `pdr-github-*`, `pdr-boundary`, default VPCs and their
   contents, `pdr:lifecycle = permanent`, and the evidence bucket unless 5.7 passes.

**Inconsistency stops the destructive phase.** In any of these cases `execute` stops before its
first write, or at once if a write has started:

- a state resource without matching tags;
- a tagged resource that matches neither the state nor the closed list;
- a name, account, region or expiry mismatch;
- a registry entry already `audited-clean` while resources exist;
- an execute-time eligible set that contains anything absent from the plan (time-of-check
  protection).

The verdict is `inconsistent` (exit 3), and the report gives every reason. The owner decides
through break-glass. Without state (deploy failed before the first write), 3 falls back to 1, 2
and 4 together, never to tags alone.

### 5.4 Mutual exclusion: campaign, cleanup, watchdog (A-71)

A **lease object** `leases/<deployment id>.json` in the state bucket uses S3 conditional writes:
`If-None-Match: *` to create it and `If-Match: <ETag>` to take it over or release it. Its content
is holder (`campaign`, `cleanup`, `watchdog`), run reference, acquisition time, expiry and
status.

- **Campaign:** the deploy job acquires it until the deployment's `expires_at`. The campaign's
  destroy job releases it.
- **Cleanup:** `execute` acquires it before its first write, and `verify` releases it
  (`if: always()`). If the lease is valid and held by a campaign or cleanup run that the GitHub
  API shows in progress, cleanup refuses. The owner cancels that run first.
- **Watchdog:** acquires it per deployment per invocation. It skips a deployment whose lease is
  valid and held by someone else. *Superseded by D-77 and [document 21](21-watchdog-lease-integration.md):*
  a campaign lease past the deployment's `expires_at` is **not** void; the watchdog takes it over
  only with the runtime proof (section 12.1), never on expiry alone.
- **Takeover:** only if the lease is released or expired **and** the holder is inactive. For
  GitHub, the run is in a terminal state. For the watchdog, the expiry has passed.
- **IAM:** `s3:GetObject` and `s3:PutObject` on `leases/*` for deploy, cleanup and the watchdog,
  and read for audit. No role gets `s3:DeleteObject` on leases: release is an overwrite. This
  changes the guardrails root (with A-66) and the watchdog policy (watchdog proposal).

### 5.5 Terraform lock (A-68, refined: age is never enough)

`execute` releases a Terraform lock (`campaigns/<id>.tfstate.tflock`) only if all hold:

1. the cleanup run holds the lease (5.4);
2. the GitHub API shows no `campaign.yml` or `cleanup.yml` run in progress, other than this one;
3. the lock is at least 60 minutes old;
4. the lock is read with its ETag and ID, then read again immediately before
   `terraform force-unlock`, and both reads are identical.

Otherwise the run waits with `-lock-timeout=10m` and then stops with verdict `locked`. The lock
ID, its age and both reads are recorded.

### 5.6 Execute steps

1. Acquire the lease. Revalidate the guards and the cross-check, and compare the eligible set
   with the plan's.
2. Stop running work: `states:StopExecution` and `ecs:StopTask` on eligible items only.
3. `terraform destroy` on the state with the deploy-time variable file (A-65), if both exist.
   Cleanup is not gated by the release gate (A-64): removal-only, registry and cross-check
   instead. A destroy error is recorded and the step continues with the sweep.
4. Sweep the eligible set in dependency order, hourly charges first. Three passes, stopping at
   the internal deadline.
5. Handle the evidence bucket (5.7).

### 5.7 Evidence before destruction (A-67)

- `keep` (default): the evidence bucket is retained and listed. Its storage is well under USD
  0.01 a month for C1-sized evidence (estimate).
- `delete-verified`: the `campaign-evidence` artifact of `evidence_run_id` is downloaded, and its
  `SHA256SUMS` is checked against every bucket object, read and hashed. The bucket is deleted
  only on a full match. Otherwise it is kept, with the reason.
- The bucket is never deleted in a run whose plan or cross-check reported anything inconsistent.

### 5.8 Verify, registry and verdicts

- Residual audit (`teardown.audit()`) with fresh credentials.
- **`audited-clean` only when every service was listed without error and nothing eligible is
  left**, apart from listed mandatory waits and a bucket retained by decision. A listing error
  leaves the status at `destroyed`, with verdict `incomplete`.
- Registry: a conditional write (`If-Match`) that changes only the target entry's `status`. On
  HTTP 412 it re-reads, at most 3 times. It never removes an entry or changes `expires_at`.
- Verdicts and exits:

| Verdict | Exit |
|---|---|
| `clean` | 0 |
| `residual` or `incomplete` | 1 |
| `refused` | 2 |
| `inconsistent` | 3 |
| `locked` | 4 |

### 5.9 Idempotency

Every step converges to absence:

- a missing state skips Terraform;
- `NotFound` counts as done;
- a status that is already set is not rewritten;
- artifacts are named with the run ID.

A second `execute` on a clean deployment makes no write call except the lease and the registry
no-op check, and exits 0.

### 5.10 Sanitized evidence (A-69)

- The JSON report is schema-validated (`tools/lifecycle/schema.py`). It holds inputs, guards,
  cross-check, plan digest, actions, failures, retained items, inconsistencies, lease and
  registry transitions, and the hourly cost estimate.
- Every file passes `sanitize.py` before upload. The new pattern for AWS unique IDs
  (`AROA…`, `AIDA…`) closes R2.
- Terraform output is kept as a sanitized tail only, and the account ID is masked in the log.
- The artifact is named `cleanup-<deployment id>-<run id>` and kept for 90 days. A summary
  record reaches `docs/evidence/` by pull request.

### 5.11 Cost protection

- The cleanup role creates nothing, and its calls have no list price. Runners are free for a
  public repository. **Estimate: USD 0.00 per run.**
- Hourly charges go first, and `plan` shows the estimated cost of waiting.
- The budget (USD 50) only alerts. Until the watchdog acts, `cleanup.yml` and the owner are the
  removal paths. The watchdog in act mode is a C1 gate (section 8), proposed separately.
- C1 stays within USD 3 and the project within USD 50.

## 6. Tests (offline: moto on loopback, fake `terraform`, lifecycle simulation; no AWS call)

**Positive**

1. `plan` lists the deployment, and the recorded calls contain no write.
2. `execute` stops, destroys and sweeps in order, and the audit is clean.
3. A second `execute` deletes nothing and exits 0.
4. Without state, the sweep runs on registry, tags and names together.
5. A lock that meets every condition of 5.5 is released.
6. `delete-verified` with matching checksums deletes the evidence bucket.
7. A partial failure followed by a rerun converges.
8. A registry 412 is re-read, and no other entry is lost.
9. A lease takeover from a terminated holder succeeds.

**Negative** (each also asserts zero writes on foreign or protected resources)

10. Untagged, other-project, other-deployment, `permanent`-tagged and default-VPC resources:
    never touched.
11. The protected set: never touched.
12. Unregistered deployment, wrong region in the entry, bad regex, `confirm` mismatch:
    refused, exit 2.
13. Wrong role name or account: refused before any write.
14. A campaign run in progress, or a valid foreign lease: refused.
15. A lock younger than 60 minutes, a run in progress, a changed lock between the two reads,
    or no lease held: no force-unlock.
16. A checksum mismatch or missing artifact: the bucket is kept.
17. **Hidden resources:**
    - a state resource with its `pdr:deployment-id` removed: inconsistency, exit 3, no write;
    - a resource with a forged project tag, absent from state and from the closed list:
      inconsistency;
    - the audit lists both.
18. Eligible set at execute larger than the plan: inconsistency.
19. A listing error in verify: status stays `destroyed`, verdict `incomplete`.
20. Plan job: any write attempted under the read-only session policy fails. Tested with moto's
    IAM enforcement (`INITIAL_NO_AUTH_ACTION_COUNT`) where it supports session policies;
    otherwise statically, by asserting the workflow's session policy has no write action.

**IAM (`terraform test`, offline with mocks)**

21. Cleanup EC2 removals carry the C1 conditions. No role other than deploy has any tag write or
    removal action. Deploy has no untag action, and `ec2:CreateTags` has `ec2:CreateAction`.
    D1 and D2 are present.
22. Mutation runs: removing a condition, adding a tag action or widening a resource is detected.

**Workflow and repository**

23. `tests/test_cleanup_template.py` checks:
    - `workflow_dispatch` only, the environment, only `PDR_CLEANUP_ROLE_ARN`;
    - the jobs and timeouts of 5.2, with the plan job's session policy;
    - permissions, SHA pins, inputs through `env:`.
24. `check_repo.py` confinement unchanged. Mutations adding another environment or secret are
    refused.
25. A `cleanup` scenario in `tools/lifecycle/simulate.py` and `lifecycle.yml` (fake cloud, free
    CI): campaign interrupted, then cleanup, including the lease.

## 7. Acceptance criteria

1. Tests 1–25 pass. Every negative test asserts zero writes on foreign and protected resources.
2. Idempotency (test 3) and plan-without-writes (tests 1 and 20) pass.
3. Static checks are clean: `check_repo.py` 0 findings, the unit tests, Ruff, ShellCheck,
   actionlint, zizmor, and `tools/terraform/check.sh` (TFLint, Checkov).
4. The `lifecycle` simulation passes the cleanup scenario on free CI.
5. Generated reports pass `sanitize.py` with 0 replacements, and the unique-ID pattern is tested.
6. The per-service condition-key verification (3.2, 3.3) is recorded, with every gap stated.
7. This document is updated as built. Document 17 (sections 4, 6 and 12), the backlog and the
   status are updated.
8. No AWS call during implementation; USD 0.00.
9. Live, each step under its own authorization: the G1 and G2 apply with a drift-free plan
   afterwards; a `plan` run against the C1 deployment; a clean residual audit after C1.

## 8. Gates before C1 (the owner's, 2026-12-11)

1. G1 and G2 corrected, applied and validated, each under separate authorization.
2. Cleanup implemented and passing the offline tests.
3. Watchdog validated and running in act mode (separate proposal).
4. The emergency recovery procedure documented (this document, sections 5 and 10).
5. The cost limits verified: USD 3 for C1, USD 50 for the project.
6. Explicit authorization of C1.
7. **The campaign side of the lease implemented in `campaign.py` and tested** (owner,
   2026-12-11): the deploy job acquires it, every campaign job renews it, the destroy job
   releases it, and a cleanup or watchdog takeover is possible only by the protocol of 12.1.

## 9. Decisions

| ID | Decision | Status |
|---|---|---|
| A-63 | Option A | Approved with refinements (D-76) |
| A-64 | Not gated by the release gate; registry and cross-check instead | Approved with refinements (D-76) |
| A-65 | Deploy stores the non-secret variable file at `campaigns/<id>.tfvars.json` | Approved (D-76) |
| A-66 | G1 and G2 in the guardrails root, as refined in section 3 | Approved with refinements (D-76) |
| A-67 | Evidence bucket kept by default; deleted only after checksum verification | Approved (D-76) |
| A-68 | Force-unlock under every condition of 5.5 (age is never enough) | Approved with refinements (D-76) |
| A-69 | Sanitizer pattern for AWS unique IDs | Approved (D-76) |
| A-70 | The campaign VPC's default security group: option (a), no tags, through a provider alias without default tags | Approved with conditions (D-77); implemented offline |
| A-71 | Lease object in the state bucket for mutual exclusion (5.4), with the protocol requirements of D-77 | Approved with conditions (D-77); IAM paths implemented offline, protocol with the cleanup implementation |

## 10. Emergency recovery procedure (summary)

1. Run `cleanup.yml` in `plan` for the deployment and read the report: eligible set,
   inconsistencies, hourly cost.
2. If a campaign run is in progress, cancel it in GitHub. Its `if: always()` export, destroy
   and audit run.
3. Run `execute` with `confirm`, and read `verify`.
4. For `inconsistent`, `locked` or `incomplete`: do not force. The owner decides, with
   break-glass (local profile, same stage code, same report).
5. If GitHub is unavailable: the watchdog (once in act mode) removes expired hourly charges,
   and the owner uses break-glass.

## 11. Manual steps for the owner

- **None for the offline implementation.**
- **Later, each under its own authorization:**
  - decisions A-70 and A-71;
  - the merge of each pull request;
  - the guardrails plan and apply for G1, G2 and the leases;
  - the watchdog validation and activation;
  - in an emergency, cancelling a stuck campaign run.

## 12. As built (PR #11 merged at `11c345a`; review fixes and mutation runner in PR #12; 2026-12-11)

PR #11 was merged before its final review commit. That commit carries two lease fixes
(`ensure()` past the local deadline; a retried release whose first write landed), a
`*DoesNotExist` code in the executor, eight new tests, the mutation runner and a narrower verify
job, and goes to `main` through PR #12. Neither lease fix affects a path the merged code calls
(`ensure()` has no caller; the release fix changes only the report after an ambiguous S3
response).

### 12.1 Lease protocol (`lifecycle/pdr_lifecycle/lease.py`)

- **Object:** `leases/<deployment id>.json`: `schema`, `deployment_id`, `status` (`held` or
  `released`), `generation`, `holder` (`kind`, `owner_id` a random UUID per acquisition, `run_id`,
  `max_runtime_s`), `acquired_at`, `renewed_at`, `expires_at`, `intent` and the last 20
  transitions (`history`).
- **Atomic acquisition:** `If-None-Match: *` creates it; `If-Match: <ETag>` replaces a released or
  taken-over lease. S3 accepts one of two racing writers (412 or 409 for the other); the loser
  reads again and decides again.
- **Renewal, intent, release:** every write is `If-Match` on the ETag this holder last wrote.
  Release is a conditional overwrite with `status = released` and an outcome. No role can delete
  a lease (`DenyRegistryDeletion` covers `leases/*`).
- **Fencing token:** `generation`, incremented on every acquisition and takeover.
- **Takeover:** a held lease is taken over only if it is expired (plus 60 s of clock skew)
  **and** the holder is proven inactive: by an external check (a terminal GitHub run, cleanup
  only), or by `renewed_at + max_runtime_s + 60 s` having passed. Expiry alone never authorizes.
- **Local deadline:** measured on the monotonic clock from when the last successful write was
  *sent*, `ttl − safety`. Past it, the holder no longer counts itself as owner (`held` is false,
  `ensure()` raises) whatever S3 says.
- **Stale processes:** a holder that resumes after a takeover gets 412 on its next write and
  stops (`LeaseLost`).
- **Ambiguous writes** (timeout or 5xx after the write landed): the holder re-reads once and
  adopts the object only if it still names its `owner_id` and `generation`; a release that
  landed is recognized as done.
- **S3 unavailable:** `LeaseUnavailable`; no new destructive step starts until a renewal
  succeeds; past the local deadline it becomes `LeaseLost`.
- **Heartbeat:** a thread renews every 120 s during `terraform destroy`; on loss it interrupts
  Terraform (SIGINT, then SIGTERM after 60 s).
- **Hand-over between jobs:** execute writes `ownership.json` (deployment, `owner_id`,
  generation); verify adopts the lease only if the object still matches, then releases it.

**Fencing limit (stated).** AWS service APIs accept no fencing token. Before each destructive call
the executor writes an intent (`lease.intent`) that must leave at least 60 s of validity. A
process paused for longer than that between the intent write and the call could still issue
that one call after losing the lease. The window is bounded by the job timeout, not removed.

**Lease objects and the state bucket's lifecycle (measured, guardrails plan):** versioning is
enabled and noncurrent versions expire after 30 days, so every lease write stays recoverable for
30 days. Cost: a few hundred bytes per write, negligible (estimate). Object Lock is not enabled.

### 12.2 Cleanup (`lifecycle/pdr_lifecycle/cleanup.py`, `tools/lifecycle/cleanup.py`)

As designed in sections 5.1–5.11, with these differences:

| Design | Built | Why |
|---|---|---|
| 5.2: the plan artifact carries the eligible set and a SHA-256 digest | the full plan stays on the plan job's runner. The published `handoff.json` holds HMAC-SHA-256 hashes of the eligible keys under a random 32-byte key; the key passes to execute only as a job output | an artifact of a public repository must hold no ARN or account ID; unkeyed hashes of ARNs could be tested against guesses |
| 5.6: stop work, then destroy | Terraform init and the lock decision come first, then stop work, then destroy | a lock that may not be released must stop the run before any destructive step (found by test 15) |
| 5.7: every bucket object hashed | every object **version** is hashed, and an object outside `evidence/` blocks the deletion | a noncurrent version or a stray object would be deleted unverified |
| 5.8: verify reads execute's report | verify takes execute's verdict and failure count as job outputs (no identifier), re-reads retained items and in-flight deletions from AWS, and waits up to 720 s for deletions still in progress | the execute artifact may be missing (cancelled job); verify must stand alone |
| 5.3: `audited-clean` while resources exist is an inconsistency | only while **eligible** resources exist; a retained evidence bucket or a deletion already in progress is not | a rerun after a clean run must not refuse because of a kept bucket |
| Test 20: moto IAM enforcement | static: the recorded calls of the plan and verify stages are matched against the template's session policies | moto does not evaluate session policies; a static match is level S of document 20, not proof |

**F1 (task definitions):** the ARN comes from the state; account, region, `family:revision`,
the family prefix, the description returned by ECS (ARN, family, revision) and the deployment's
tags must all match. No prefix match decides alone; external `pdr-*` task definitions are
never deregistered (tested).

**S3 (gap G-c, confirmed).** The S3 user guide states that `aws:ResourceTag` on general purpose
buckets is evaluated only after ABAC is enabled on the bucket, and that with ABAC enabled
`PutBucketTagging` and `DeleteBucketTagging` stop working. ABAC is not enabled on any project
bucket. **Bucket tag conditions therefore protect nothing in IAM here;** bucket protection is by
name only (the state bucket and the protected names), and in code a bucket is eligible only with
registry, tags, name prefix and state together. Tags alone never authorize a delete (tested,
with and without state). Not confirmed in this review: whether `PutBucketTagging` replaces the
whole tag set (the earlier evidence says so). Suggested hardening, not applied: add
`s3:TagResource` and `s3:UntagResource` to the tag-write denies.

**Asynchronous operations:** RDS instances, NAT gateways, endpoints, tasks, clusters and load
balancers are recorded `in_flight` when their delete is accepted. A lease loss stops new calls
but cannot recall one already accepted; verify lists what is still deleting.

### 12.3 What is proven, and how

| Category | Items |
|---|---|
| **Implemented** | lease protocol (12.1); plan, execute, verify stages; F1 checks; protected set; evidence verification; registry update (`If-Match`, monotonic status); `cleanup.yml` template (not runnable); job-output helper; AROA/AIDA sanitizer pattern (A-69); `interrupted` lifecycle scenario; mutation runner `tools/checks/lease_mutations.py` |
| **Tested offline (standard library)** | lease protocol against an in-memory store with S3's conditional-write semantics and fault injection (28 tests: simultaneous acquisition, ownership loss, stale process, expiry alone, abrupt interruption, outage, ambiguous writes, heartbeat thread); the cleanup's pure guards; the template's structure; the sanitizer |
| **Validated with mocks (moto, in process)** | the full stages against moto's EC2, RDS, ECS, S3, Step Functions, Logs and Secrets Manager (STS replaced by a stub that returns the role's identity): positive path, idempotency, partial failure and rerun, lease takeover, lease lost mid-sweep, S3 outage, internal deadline, lock, hidden resources, foreign and protected resources untouched; the S3 conditional writes of the lease adapter; the lifecycle simulation's `interrupted` scenario |
| **Mutation runs** | 28 mutations of the lease and cleanup safeguards, all detected (15 lease, 6 pure guards, 7 against moto) |
| **IAM, verified statically only** | the cleanup role's actions and conditions (`terraform test`, 20 runs; IAM mutations 17/17, PR #10); the plan session policy contains only read actions; the verify session policy contains read actions plus `s3:PutObject` on the registry object and `leases/*` (12.6); every call the two stages make is matched by its job's policy. **This proves the text, not IAM's decision.** |
| **Not validated on AWS** | every IAM decision; S3 conditional writes on the real bucket; ECS task definition deletion; RDS deletion with its managed secret and automated backups; Terraform destroy under the cleanup role; the workflow itself (never run) |

**Mock limits (stated):** moto does not evaluate IAM or session policies; it deletes immediately
where AWS has `deleting` states (RDS, NAT gateways) and removes task definitions at once instead
of `DELETE_IN_PROGRESS`; `DeleteDBInstanceAutomatedBackup` is not implemented (the code treats a
backup that disappears with its instance as done); its S3 conditional writes follow the
documented status codes but not AWS's concurrency timing.

### 12.4 Residual risks

1. **IAM unproven** until levels M, A and C of [document 20](20-iam-validation-matrix.md).
2. **Fencing window** of 12.1.
3. **S3 bucket protection by name only** (G-c); schedules (G-a) and the RDS-managed secret (G-b)
   likewise.
4. **Plan and verify jobs can read every object** their session policies allow (`s3:GetObject`
   on `*`, bounded by the role's own policy), including Terraform state.
5. **The campaign side of the lease is not built** (`campaign.py` does not exist): until it is,
   only the cleanup and the simulation take the lease.
6. **The watchdog takes no lease yet** ([document 21](21-watchdog-lease-integration.md)); it must
   stay disabled.

### 12.5 Pending and blocked

- **Owner:** merge PR #12 (the review fixes, the mutation runner and this documentation).
- **Needs separate authorization:** moving `cleanup.yml` into `.github/workflows/`; the
  guardrails apply (G1, G2, A-70, A-71, D-78 fix); IAM validation levels M, A and C; the watchdog
  proposals A-72 to A-76 and their implementation; C1.

### 12.6 Session policies by job (corrected wording, 2026-12-11)

Earlier text described plan and verify together as "read only". They differ:

| Job | Credentials | May change state |
|---|---|---|
| `plan` | the cleanup role, narrowed by an `inline-session-policy` of read actions only (`Describe*`, `List*`, `Get*`, `tag:GetResources`, `s3:ListAllMyBuckets`, `s3:ListBucket*`, `s3:GetBucket*` reads, `s3:GetObject`) | **no** |
| `execute` | the cleanup role's own policy (no session policy): the removal verbs under the tag, region and name conditions of section 3, the guardrail denies, state and registry access | **yes**: authorized removals only, each after a lease intent write and the code's cross-check |
| `verify` | the cleanup role, narrowed by the same read actions plus one statement: `s3:PutObject` on `pdr-tfstate-*/registry/deployments.json` and `pdr-tfstate-*/leases/*` | **only** the registry status (conditional, monotonic) and the lease release |

**Verify cannot provision or delete campaign resources (verified statically).** A session
policy can only narrow the role: an action it does not list is denied. The verify policy lists no
`Create*`, `Run*`, `Start*`, `Put*` (other than the two object paths), `Delete*`, `Stop*`,
`Terminate*`, `Deregister*` or `Release*` action. `tests/test_cleanup_template.py`
(`test_plan_and_verify_read_only_execute_full_role`) fails if a write other than that
`s3:PutObject` appears. Limits:

- the check is of the policy text; IAM's decision on it is a level M row of document 20;
- `s3:PutObject` on `leases/*` would let verify write a lease object of another deployment; the
  code writes only its own, conditionally, and the guardrails deny deleting leases and the
  registry;
- the reads include `s3:GetObject` on every object the role may read, Terraform state included
  (residual risk 4 above).

### 12.7 The window between the intent write and the AWS call (review, 2026-12-11)

The risk is **reduced, not eliminated.** This section states how far.

**Mechanism.** Before each destructive call the executor writes an intent (`If-Match`). The write
fails unless this holder still owns the lease and at least 60 s of validity would remain
(`min_validity_s`). Then the call is made. AWS service APIs accept no fencing token. Nothing
stops a call that a process has already decided to make.

**Measured parameters (code at `6334336`).**

| Holder | TTL | Safety | Local deadline after a write | `max_runtime_s` recorded | Platform bound |
|---|---|---|---|---|---|
| cleanup (`cleanup.yml` execute) | 600 s | 180 s | 420 s | 2700 s | job `timeout-minutes: 45` (2700 s) |
| cleanup (break-glass, local) | 600 s | 180 s | 420 s | 2700 s | **none** |
| watchdog (proposal, document 21) | 300 s | 60 s | 240 s | 120 s | Lambda timeout 120 s |
| campaign | **not built** | | | | |

**Why a paused process usually cannot overlap.** Another actor takes over a held lease only
after its expiry plus 60 s skew **and** a proof that the holder is gone:

- a terminal GitHub run: the runner's processes are ended with the run (hypothesis about GitHub's
  behaviour, not tested here);
- or `renewed_at + max_runtime_s + 60 s` passed: true only after the platform bound killed the
  process, as long as `max_runtime_s` is at least that bound.

Under those two assumptions a live holder is never taken over, so a delayed call cannot overlap
another holder's work.

**Maximum window when an assumption fails:**

1. **Break-glass sessions:** no platform bound. A laptop suspended after an intent write can
   wake after 2700 + 60 s and issue its call while a watchdog or a new cleanup holds the lease.
   The window is unbounded in principle.
   - Mitigation to approve: break-glass runs the stage under a hard `timeout 2700` wrapper.
   - The break-glass holder records a `max_runtime_s` larger than any expected suspension.
   - The owner never runs two removal paths at once (document 19, section 10).
2. **`max_runtime_s` below the real bound** (a configuration error): window up to the
   difference. Mitigation to approve: the stage asserts that `max_runtime_s` ≥ the job timeout,
   with a test.
3. **Clock skew above 60 s** between actors: window up to the excess skew. Runners and Lambda use
   NTP-synchronized clocks (hypothesis).
4. **Terraform destroy.** One intent covers the whole destroy. The heartbeat (every 120 s)
   detects a loss and sends SIGINT. Terraform stops starting operations but finishes those in
   flight; SIGTERM follows after 60 s. If the lease were taken over while Terraform runs, calls
   could continue for up to about 120 + 60 s, plus the duration of calls already in flight.

**Expiry of the holder's own lease.** If S3 is unreachable, the holder starts no new call
(`LeaseUnavailable`) and gives up at its local deadline (420 s). Others cannot take over before
expiry plus the proof, so the outage alone creates no overlap.

**Asynchronous operations already accepted** (RDS instance, NAT gateway, endpoint, cluster
deletion; task stop) continue on AWS's side after any lease change. The next holder sees them
`deleting` and must not call again (`SKIP_STATES`, `teardown.GONE`).

**Cleanup and watchdog overlap.** If both somehow acted on the same deployment, both only remove.
A second delete of the same resource returns not-found or an invalid-state error, and the code
treats it as done or as a recorded failure. That is harmless for removal. The dangerous overlap
is **creation versus removal**: a campaign deploy writing resources while a cleanup or the
watchdog removes them. That is why the campaign side of the lease (`campaign.py`) is a
**mandatory gate before C1** (section 8, gate 7).

**Further reductions (proposals; none applied):**

- verify the lease right after each call, and report a call made after a loss;
- keep TTLs short;
- the break-glass `timeout` wrapper;
- a code assertion that `max_runtime_s` covers the platform bound;
- W4 (conditional-write condition keys in IAM), if confirmed in the reference.

The tag, region and name conditions of IAM still bound **what** any delayed call can delete,
whoever holds the lease.

