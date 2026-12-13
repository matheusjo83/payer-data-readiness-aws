# ADR 0014: Corrections for candidate v0.8.0-rc.2 after the first C1 attempt

Status: **accepted** (2026-12-13, D-95), with the amendments below. The owner approved it and
authorized one offline implementation pull request. The guardrails apply, the rc.2 tag, the
publication and a new C1 each still need the owner's authorization.

## Context

The first C1 attempt, [run 49138425217](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/49138425217)
(candidate `v0.8.0-rc.1`), stopped in 3 min 23 s and created no AWS resource
([record](../evidence/v0.8.0/c1-attempt-1.md)). The O-2 publication had earlier met a registry
scan race (0.8-45) and an aged lifecycle window (0.8-44). All four defects passed every offline
gate:

- the unit suite;
- the Terraform tests with mocks;
- the lifecycle simulation on moto;
- the IAM mutation tests.

Two reasons explain this:

- moto does not evaluate IAM;
- no test related what the code and Terraform call to what the roles allow.

The candidate's code is fixed at X (ADR 0011), so every correction needs a new candidate, rc.2.

## Defects and root causes (measured)

| ID | Where | What happened | Root cause |
|---|---|---|---|
| D1 | `infra/terraform/modules/context/variables.tf:31` | `terraform plan` refused `release = "v0.8.0-rc.1"`: "release must look like v0.2.0" | The variable predates candidates (ADR 0011). Three version patterns disagree: Terraform `^v\d+\.\d+\.\d+$`; `preflight.py` `-rc\.[0-9]+` (admits rc.0); `candidate.py` and `publish.yml` `-rc\.[1-9][0-9]*` |
| D2a | `lifecycle/pdr_lifecycle/inventory.py` and the GitHub roles' read actions (`iam-guardrails`) | destroy (cleanup role) and audit (audit role) could not list four services, so the eligible set "cannot be trusted": destroy did nothing, and audit, reconcile and report failed | `lambda:ListTags` on `pdr-watchdog` meets the `DenyWatchdogChanges` explicit deny (`lambda:*`). `kms:ListKeys`, `kms:DescribeKey`, `kms:ListResourceTags`, `sqs:ListQueues` and `sqs:ListQueueTags` are not in `read_only_actions`. `logs:ListTagsLogGroup` is a deprecated API; the roles have `logs:ListTagsForResource` |
| D2b | `inventory.py` S3 lister | not hit in run 1; found in this review | `get_bucket_tagging` treats `AccessDenied` like "untagged" and skips the bucket. The audit role has no `s3:GetBucketTagging`, so **it never sees a campaign bucket and can report clean with one left (fail-open)**. The cleanup and deploy roles have `s3:GetBucket*` on campaign buckets only |
| D2c | campaign root, module `observability` | not hit in run 1 (D1 stopped first); found in this review | `aws_sns_topic.alerts` (`<prefix>-alerts`) is always created. No role allows `sns:CreateTopic`, `sns:SetTopicAttributes` or `sns:DeleteTopic`, so the first apply would fail midway and the cleanup could not remove the topic |
| D3 | `infra/github/templates/publish.yml:209` | `aws ecr wait image-scan-complete` failed 2 s after the push with `ScanNotFoundException`. The scan completed 18 s after the push (0.8-45) | The waiter ends on that error. The basic scan on push needs a few seconds to exist |
| D4 | the candidate pinning procedure | the lifecycle runs were 243 commits behind X; the window is 200 (0.8-44) | The pre-pin simulation ran `candidate.py --offline`, which skips condition 8 |
| D5 | `tools/lifecycle/campaign.py` (failure before apply) | registry `active`, lease `held`; export refused; destroy, audit and reconcile ended in recovery or failure | **Mostly expected:** the lease and the registry entry come before any resource by design (W4), and the destroy adopts the lease. The destroy already handles "no state" (it skips `terraform destroy` and sweeps by tag). It stopped only because of D2a. **One orchestration gap:** export refuses when the deploy never handed off a lease window, instead of recording that nothing was deployed |

## Decision

One code pull request for rc.2. It carries D1 to D5, the matrix tests and the IAM changes in
Terraform. It applies nothing.

### D1: one version contract

- **One pattern:** `^v[0-9]+\.[0-9]+\.[0-9]+(-rc\.[1-9][0-9]*)?$`, the stable releases and the
  ADR 0011 candidates. It is defined once in `tools/release/versions.json` and read by:
  - the Terraform validation (`jsondecode(file(...))`, as `nat-endpoint-protection.json` already is);
  - `preflight.py`, `candidate.py` and `gate.py`.

  `rc.0` and any other suffix are refused.
- **Identity stays where it is.** The regex only checks the form. Whether a candidate may run is
  still decided by `candidate.py` (authorization, pin, tag, digest).
- **Consumers:** `context` is the only module that validates `release`, and it is used by both
  roots, campaign and guardrails. The value only becomes the `pdr:release` tag, and
  `v0.8.0-rc.2` is a valid tag value. No IAM condition reads `pdr:release`.

### D2: inventory and IAM aligned, fail-closed kept

The inventory keeps all 13 services: an audit that cannot list a service is never clean.

| Service, call | Change | Why |
|---|---|---|
| Lambda `ListFunctions`, `ListTags` | skip `ListTags` for names matching the `DenyWatchdogChanges` patterns (`pdr-watchdog*`), read from one shared file. Record them as `protected_permanent` with the reason | No campaign principal can create or change a `pdr-watchdog*` function: the deny covers `lambda:*` for every GitHub role, and the workload boundary allows no `lambda:CreateFunction`. Skipping hides no campaign residual. The deny is **not** relaxed |
| Logs `ListTagsLogGroup` | replaced by `ListTagsForResource(resourceArn=logGroupArn)`, the ARN without `:*` | the supported API; already granted (`logs:ListTagsForResource`) |
| S3 `GetBucketTagging` | `AccessDenied` on a bucket that matches the campaign bucket pattern becomes a listing error (fail-closed). Outside the pattern, it stays "not ours". The audit role gets `s3:GetBucketTagging` and `s3:ListBucketVersions` on campaign buckets | fixes D2b. The audit must see what the cleanup removes |
| KMS `ListKeys`, `DescribeKey`, `ListResourceTags` | added to `read_only_actions` (all GitHub roles) | No campaign principal can create a key today (no `kms:CreateKey` in the deploy role or the boundary). The listing is kept as defense in depth for the independent audit, and the cleanup and audit share one inventory. `ListKeys` has no resource type, so `Resource "*"` is required; the other two take key ARNs but the keys are unknown before listing. Reads only |
| SQS `ListQueues`, `ListQueueTags` | added to `read_only_actions` | same reasoning (no `sqs:CreateQueue` anywhere). `ListQueues` has no resource type (`*`); reads only |
| SNS (campaign topic) | deploy: `sns:CreateTopic`, `sns:SetTopicAttributes`, `sns:GetTopicAttributes`, `sns:ListTagsForResource` on `arn:...:sns:<region>:<account>:pdr-*-alerts`; cleanup: `sns:DeleteTopic` on the same pattern | fixes D2c. `DenyAlertTopicChanges` on `pdr-guardrails-*` is unchanged, and the pattern excludes that topic |

**Not changed:**
- every explicit deny (watchdog, guardrails topic, state bucket, registry, tag rules, regions,
  F-12);
- the boundary;
- write permissions for KMS, SQS or anything else.

### D3: the registry scan wait, bounded

The waiter is replaced by a polling loop of at most 300 s:

- `describe-image-scan-findings` every 5 s, 10 s, 20 s, 30 s, then every 30 s;
- `ScanNotFoundException` and `IN_PROGRESS` are pending;
- `COMPLETE` goes to the existing Critical gate;
- `FAILED`, `UNSUPPORTED_IMAGE`, `AccessDenied` or any other error ends the job at once;
- the deadline ends the job with "scan not available", and the release tag is not added.

The push is never repeated by this loop.

The logic is a small script, `tools/release/ecr_scan_wait.py`, so it can be tested:

- scan absent then complete;
- in progress;
- complete with Critical;
- failed;
- access denied;
- deadline.

### D4: online check before pinning

The pinning procedure (go/no-go §8) gains two steps before a candidate's commit is recorded:

1. dispatch the four lifecycle scenarios on a temporary branch at the commit;
2. run `candidate.py --publish --commit <commit> --head <head>` **online**.

A missing run is reported by its condition, as today. No window, threshold or gate changes.

### D5: early failures recorded, recovery unchanged

- **Export after a failed deploy:** when no lease window was handed off and the deploy record
  says nothing was applied, export records `skipped: nothing deployed`, packages the earlier
  stage records and ends without error. When anything may have been applied, it still refuses.
- **Lease and registry:** no automatic release and no automatic `audited-clean`. Only the
  existing residual audit decides. A pre-apply failure is still assessed by inventory, because
  missing state never proves that nothing exists.
- **Test:** a pre-apply failure in the lifecycle simulation, with the IAM matrix applied (below),
  where destroy and audit end clean and the lease is released.

## Tests (offline) and their limit

- **Version contract:** valid stable and candidate versions; refused `rc.0`, `-beta`, missing
  `v`, extra text. Checked by Python and by a Terraform test on `context` (both roots).
- **Inventory ↔ IAM matrix:**
  - Every client call in `inventory.py` and in the cleanup and audit paths is extracted from the
    AST and mapped to its IAM action (a reviewed table, including the renamed ones).
  - The test checks it against each consuming role's allows and explicit denies, read from shared
    JSON that Terraform also reads.
  - Negative cases: removing any action makes the test fail; a call on a protected resource
    without a skip rule fails.
- **Deploy and destroy coverage:** for each resource type of the campaign root (about 37), a
  reviewed table of the provider's create, read, tag and delete actions, checked against the
  deploy and cleanup roles. D2c is its first case.
- **AccessDenied paths:** a denied call in each lister becomes a listing error and the audit is
  not clean. For S3, inside the campaign pattern it is an error; outside, it is skipped.
- **D3 cases** (above); **D5 pre-apply failure** (above).
- **Regression kept:** W4, F-12, leases, cleanup mutations, EEF K1–K9, the Evidence Collector,
  and the future-state simulation of the rc.2 records.

**Limit, stated:** the AST, the tables, moto and Terraform mocks do not prove IAM's effective
decisions.

**Minimal authenticated validation**, after the guardrails apply and before C1, read only:

- `iam:SimulatePrincipalPolicy` for each GitHub role against the matrix actions, from the owner's
  profile;
- `cleanup.yml` in `plan` mode, which runs the real inventory under the cleanup role;
- `reconcile.yml`, which runs it under the audit role.

## Consequences

- **rc.1:** it stays tagged and published, with its evidence. It is set to `retired` in the rc.2
  authorization records. From this design's merge on, rc.1 is no longer admissible: an ADR is
  not a record (ADR 0011). C1 could not run under rc.1 anyway (D1).
- **`publish.yml`** changes (D3), so the code pull request removes the active copy
  `.github/workflows/publish.yml` and its manifest. The rc.2 authorization pull request
  re-activates it as a byte-for-byte copy of the new template, as O-2 did. `campaign.yml` is
  unchanged and stays active. Its template is unchanged, so `candidate.py` accepts it for rc.2.
- **A guardrails apply** is needed (IAM in D2). It is planned and applied under its own
  authorization, before the authenticated validation.
- **rc.2 has its own identity:** X2, tag, D-number, publication, attestation and digest record.
  Its digest may equal rc.1's (the pipeline image does not change). That is shown, not presumed,
  and recorded without merging the two candidates' records.
- **C1's budget is cumulative:** rc.1's attempt stays in the C1 history (about USD 0.00).

## Amendments at approval (D-95, 2026-12-13)

The owner's conditions and the cross-cutting review changed parts of the design above. Where the
two differ, this section holds. Evidence: [rc.2 implementation record](../evidence/v0.8.0/rc2-implementation.md).

| Topic | Design above | As approved and implemented |
|---|---|---|
| D1 in Terraform | `jsondecode(file(...))` of `versions.json` | A literal pattern in `modules/context`, byte-equal to `versions.json`. A test holds them equal; so does the reconciliation schema and the workflow patterns. `tools/checks/iam_mutations.py` copies only `infra/`, so a file outside it cannot be read there. The bash ERE engine is checked against Python by running it |
| KMS and SQS reads | `read_only_actions`, all GitHub roles | **cleanup and audit only**, the roles that run the inventory. `kms:ListKeys` and `sqs:ListQueues` on `"*"` (the only form IAM accepts) with the region condition; `kms:DescribeKey`, `kms:ListResourceTags` and `sqs:ListQueueTags` on this account's and region's key and queue ARNs. No KMS or SQS write anywhere |
| Watchdog | skip by the deny's name patterns | identified by **trusted identity**: the exact name `pdr-watchdog` and its execution role `pdr/pdr-watchdog` in the function's own account. Any other function in the `pdr-watchdog*` space raises (fail closed). Its tags are never read |
| S3 | campaign bucket pattern | the **project name space**: every bucket named `pdr-*` except the permanent guardrails buckets (`pdr-tfstate-`, `pdr-guardrails-`). `AccessDenied` is never read as "no tags" or "no bucket": only `NoSuchTagSet` means untagged. An untagged bucket named `<prefix>-*` is reported as a resource of the deployment (a partial apply). Buckets outside the name space are counted, not read |
| SNS topic | one deploy statement | `AlertTopicCreate` (`sns:CreateTopic`, `sns:TagResource`, only with the project tags in the request) and `AlertTopicChange` (`sns:SetTopicAttributes`, `sns:TagResource`, `sns:DeleteTopic`, only on a topic carrying them), on `pdr-<env>-*-alerts`. The cleanup deletes it under the G1 tag condition. `sns:DeleteTopic` joins `DenyPermanentRemoval`. `DenyAlertTopicChanges` is unchanged |
| Found by the matrix (before X2) | not in the design | (1) the ECS and RDS **service-linked roles** do not exist in the account (measured read-only) and no GitHub role may create them: the guardrails root creates them; (2) `CreateDBInstance` with a managed master password needs the caller's `kms:DescribeKey`: deploy statement `DatabaseSecretKey`; (3) the cleanup role's `terraform destroy` needs `ecs:PutClusterCapacityProviders` and the S3 configuration removals (`s3:PutBucketPublicAccessBlock`, `s3:PutBucketOwnershipControls`, `s3:PutEncryptionConfiguration`, `s3:PutLifecycleConfiguration`, `s3:PutBucketVersioning`) on campaign buckets |
| D3 | `complete with Critical` among the script's cases | the script only waits; the existing Critical gate of `publish.yml` stays after it, unchanged. Backoff 5, 10, 20, 30 s, then 30 s, for `ScanNotFoundException`, `ThrottlingException`, `PENDING` and `IN_PROGRESS` only; deadline 300 s |
| D4 | `candidate.py --publish` online | `tools/release/prepin.py`: the candidate defined at X2, proposed and unpinned; every required job passed on X2 or an ancestor within the same 200 commits (`gate.GitHub`); the four lifecycle scenarios passed on X2 itself; the cumulative cap |
| D5 | export reads the deploy record | the deploy records its phase and `apply_started`, written to the job output **before** `terraform apply` runs. States: applied, failed before apply, apply interrupted, partial provisioning possible, unknown. Only agreeing records (stage record, job output, a pre-apply phase, no apply log) give "failed before apply"; the export then packages the records locally and uploads nothing. Every other state refuses as before. Destroy, audit, lease and registry are unchanged |
| C1 allocation | cumulative | enforced: a candidate's cap plus the spend recorded by earlier candidates of the same campaign stays within the allocation (`candidate.py`) |
| Authenticated validation | `reconcile.yml` under the audit role | there is no `reconcile.yml`. The campaign's `reconcile` stage runs under the **cleanup** role and **writes the registry** (it demotes an unconfirmed `audited-clean` to `audit-failed`). It is not a read-only check. The audit role's inventory is validated by `iam:SimulatePrincipalPolicy` only |

## Amendment after the first authenticated cleanup plan (2026-12-13)

| Topic | As approved | As amended |
|---|---|---|
| Guardrails alert topic in the inventory | the inventory read the tags of every listed topic; `DenyAlertTopicChanges` unchanged | the real cleanup role's plan (run 49165544900) failed on `listing error in messaging`: the deny refuses `sns:ListTagsForResource` on the account's only topic, the guardrails one. As for the watchdog, the deny stays and the code identifies the topic: the exact name `pdr-guardrails-alerts` in the listed account and region, recorded under `protected`, tags never read. Anything else in `pdr-guardrails-*` raises (fail closed). A weaker identity than the watchdog's (no role to compare); recorded. [Evidence](../evidence/v0.8.0/rc2-authenticated-validation.md) |

## Alternatives rejected

- **Relax `DenyWatchdogChanges` to writes only:** it weakens a guardrail to make a read pass.
- **Remove KMS and SQS from the inventory:** it narrows the audit to what the roles can create
  today, which is the assumption an independent audit should not make.
- **Tagging API (`tag:GetResources`) as the only source:** its index lags and keeps stale
  entries (12 VPC endpoints and 7 Glue sessions seen on 2026-12-13). It is kept as a cross-check
  only.
- **Several pull requests:** each would need its own candidate pin; one coherent change is
  cheaper and keeps one X2.
