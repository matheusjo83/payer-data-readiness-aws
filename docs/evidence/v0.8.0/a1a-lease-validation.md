# A1a: the lease protocol and W4 on the real state bucket (stopped at step 6)

> **Later (D-84):** the owner chose option 1 of section 6. A1a was resumed from step 7 on the same
> keys and ended with both leases `released`; see the [resumption and consolidated
> result](a1a-resumption.md). This record of the first run is unchanged below.

Recorded 2026-12-12. Authorized by the owner after #38: the A1a protocol of the
[post-apply record](guardrails-post-apply-validation.md), section 5, with the operator's
administrator session, limited to two keys. **Result: steps 1 to 5 passed; step 6 did not return
the expected status, and the run stopped there as the stop criteria require.** No forbidden write
or deletion was accepted. Not repeated or resumed: that needs the owner's authorization.

Sanitized facts only: no account, ARN or bucket name. The raw console log, the sanitized report
and the pre-registered keys are kept outside the repository (owner-only).

## 1. Before the run (measured)

| Check | Result |
|---|---|
| `main` | `287627e` (merge of #38); CI green on every job before the first write |
| Identity | the operator's SSO session (an administrator role subject to the bucket policy); the account of the applied plan; us-east-1; session valid |
| Bucket | the state bucket of the applied plan (backend configuration) |
| W4 policy | live bucket policy equal to the applied document (canonical SHA-256 `f07df5ee2ddaf26a17e9fb34306bd4409b6d8f2e3373d29a161ce840d00c4412`), checked by the script before and after |
| Versioning, lifecycle | versioning `Enabled`; rule `old-state-versions` (noncurrent versions expire after 30 days) unchanged |
| Campaigns | no object under `leases/` or `campaigns/`, no deployment registry file, no ECS cluster |
| Watchdog | schedule `DISABLED`; dry-run |
| Script | `tools/validation/a1a_lease.py`, SHA-256 `869ca2e8c3ff609e547378f94ae45fc41e2a7f4c1fb3463786563a2afedb5bd0`, checked again just before the run; rehearsed offline against a local fake S3 (no AWS) |
| Keys, registered before the run (12:44:30Z) | `leases/a1-validation-20261212-4a559e8d.json` and its `-race` variant; the script refuses any other key (regex and exact match) |
| Local evidence | folders `700`, files `600` |

The script makes no SDK retries (one attempt per call), classifies every error (authorization,
precondition, concurrency, credentials, connectivity, other) and stops at the first unexpected
outcome. An error is a pass only when its status and class are the expected ones.

## 2. Run (measured)

2026-12-12 12:49:12.308Z to 12:49:18.676Z (6.4 s).

| Step | Request | Expected | Observed | Result |
|---|---|---|---|---|
| 1 | acquire with `If-None-Match: *`, by `pdr_lifecycle.lease` | 200 | 200; object present (152 ms) | **pass** |
| 2 | a second `If-None-Match: *` on the existing key | 412 | 412 `PreconditionFailed` | **pass** |
| 3 | renew with `If-Match: <ETag>`, by `pdr_lifecycle.lease` | 200, new ETag | 200, new ETag | **pass** |
| 4 | write with the stale ETag of step 1 | 412 | 412 `PreconditionFailed` | **pass** |
| 5 | write without a condition | 403 (W4) | 403 `AccessDenied` | **pass** |
| 6 | write with `If-Match: *` | 403 (W4) | **501 `NotImplemented`** | **stopped** |
| 7 to 11 | — | — | not run | — |
| 12 | read-back (always run) | — | see section 4 | done |

### Step 6

The write was **not accepted**, and the object is unchanged. But the refusal came from S3
(`501 NotImplemented`), not from the bucket policy (`403`). **It does not show that W4's
`DenyWildcardLeaseOverwrite` works,** and it is not counted as a pass.

- The official documentation (PutObject API; S3 User Guide, conditional writes) says `If-Match`
  "expects the ETag value" and `If-None-Match` "expects the '*' character". It does not document
  `If-Match: *`, a 501 for it, or whether such a request is refused before or after the bucket
  policy is evaluated. The 501 is **measured** here; the order of evaluation is unknown.
- Reading (hypothesis): S3 does not implement the wildcard for `If-Match` on PutObject. Step 7
  (`If-None-Match` other than `*`) would then probably also be refused by S3 before W4 can be seen.
  W4's two statements for these cases stay as defense in depth (for example, should S3 accept
  them later); the simulator showed their logic (B3, B5, level M).
- **No protection is weaker than designed:** the request was refused. The expected result
  (403) is kept, and the step is recorded as not passed.

## 3. What A1a shows so far

| Property | Shown |
|---|---|
| S3 conditional create (`If-None-Match: *`) and its refusal on an existing key (412) | **yes** (real S3) |
| S3 conditional renewal (`If-Match: <ETag>`) and refusal of a stale ETag (412) | **yes** (real S3) |
| The project's lease code (`acquire`, `renew`) against real S3 | **yes**, for acquisition and renewal |
| W4 refuses an unconditional write, for an administrator session | **yes** (403 `AccessDenied`) |
| W4 refuses `If-Match: *` | **no**: S3 refused it first (501) |
| Concurrency (one winner per round), logical release, deletion refused, versions kept | **not run** |
| Plain HTTP refused | **not run**: a signed request over plain HTTP would expose the signature and the session token. No safe mechanism with the operator's session; an alternative needs the owner's authorization |
| The GitHub roles' permissions, the intersection with session policies | **not in A1a** (A1b, A2) |

A1a uses an administrator session that the bucket policy binds. Its results are not proof of the
GitHub roles' permissions.

## 4. State of the objects (measured)

| Key | Versions | State |
|---|---|---|
| `leases/a1-validation-20261212-4a559e8d.json` | 2 (564 and 454 bytes; 1,018 bytes in all); no delete marker | **held** by the A1a holder (lease TTL 600 s from 12:49Z: expired since about 12:59Z, still `held`) |
| `leases/a1-validation-20261212-4a559e8d-race.json` | none (never written) | — |

No other object under `leases/`. The bucket policy is unchanged (same hash before and after). The
Terraform state, the deployment registry and every other prefix were not touched: the script
refuses them. The `held` test lease is not a deployment and no code reads it (the watchdog and the
cleanup derive lease keys from registry entries). Its release is a write and waits for the
owner's authorization. **Retention:** the current version stays as evidence; the noncurrent
version expires after 30 days through the existing lifecycle rule. The sanitized report keeps
every ETag and version ID, so the evidence does not depend on that version.

## 5. Operations and cost

S3 requests by the script: 6 `PutObject` (2 accepted, the two versions; 4 refused: 412, 412,
403, 501), 4 `HeadObject`, 1 `GetObject`, 2 `ListObjectsV2`, 2 `ListObjectVersions`,
2 `GetBucketPolicy`, 1 `GetBucketVersioning`; the pre-checks added about 10 reads. Objects
created: 1; versions: 2; stored: 1,018 bytes. **Estimate: about USD 0.00006** at list price
(PUT, COPY, POST and LIST USD 0.005 per 1,000 requests; GET and other reads USD 0.0004 per
1,000), storage negligible. Not zero; to be reconciled with the bill.

| File (outside the repository) | SHA-256 |
|---|---|
| sanitized report (steps, ETags, version IDs, operations) | `96f033536b77d275e7f8b5d1e0669bf2d9e2993e628d04043986344ff72c61f9` |
| console log | `f93c547e1c80d05018bd4cef440f023481bbd42077671638b1e1dd28536f43d0` |
| pre-registered keys and policy hash | `28822904312c7cf33e3f2ce4dac6b798b5731526c381f204efa0fa759f40d0ed` |

## 6. Options for the owner (none taken)

1. **Amend steps 6 and 7 and resume on the same keys** (recommended). New criterion for those
   two: "never accepted; 403 shows W4, 501 shows an S3 refusal and leaves W4 not shown", with the
   original expectation and this result kept. Resume from step 7 with the same token: adopt the
   held lease through `Lease.adopt` (owner and generation from the object), then steps 7 to 12,
   ending with both keys `released`. A script change (a `--resume-from` option), reviewed and
   rehearsed offline, with a new hash. About 30 more requests.
2. **Release only:** one conditional write that sets the test lease to `released`, and stop A1a
   here. Concurrency, deletions and versions stay not shown.
3. **Leave it as is:** the lease stays `held` and expired; A1a is incomplete.

The plain-HTTP check needs a separate decision either way (for example, a request from a
throwaway identity whose credentials have no value, or keeping the simulator result B8 only).
