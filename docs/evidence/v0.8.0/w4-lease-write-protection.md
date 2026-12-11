# W4: lease write protection (offline implementation)

Recorded 2026-12-11. W4 was approved by the owner on 2026-12-11 for offline implementation and
for the next guardrails plan. Not applied; no IAM change is effective; A1 has not been run.
AWS spend: USD 0.00.

Base: pull request #21 (A-81), which changes the same shared policy. This change is stacked on it.

## 1. What is protected, and how

The lease protocol (A-71, `lifecycle/pdr_lifecycle/lease.py`) uses two kinds of write:
- `If-None-Match: *` to create a lease;
- `If-Match: <ETag>` for every later write: renewal, intent, logical release and takeover.

It never deletes a lease. W4 makes IAM refuse anything else, in two layers.

| Layer | Binds | Statements |
|---|---|---|
| State bucket policy (`modules/budget-guardrails`, template `lease-protection.json.tftpl`) | every principal, including break-glass and administrators | `DenyUnconditionalLeaseWrites` (neither header); `DenyWildcardLeaseOverwrite` (`If-Match: *`); `DenyLeaseCreateExceptIfAbsent` (`If-None-Match` other than `*`); `DenyLeaseDeletion` (`DeleteObject`, `DeleteObjectVersion`) |
| Shared managed policy `pdr-github-guardrails` (all GitHub roles) | deploy, run, cleanup, audit, publish | `DenyUnconditionalLeaseWrites`, new. Deletion was already denied by `DenyRegistryDeletion` and version removal by `DenyStateBucketChanges` (`s3:DeleteObjectVersion*`) |
| Watchdog inline policy (the managed policy is not attached to it) | watchdog Lambda role | `DenyUnconditionalLeaseWrites` and `DenyLeaseDeletion`, new |

The role layer is defence in depth. It still holds if an administrator changes the bucket
policy, and the M-pre simulation can evaluate it per role.

**A-80 is not anticipated.** No permission is granted. The run role still has no access to
`leases/*`; a Terraform test asserts it (`w4_lease_writes`).

## 2. Confirmed in the official AWS documentation (2026-12-11)

Pages read:
- Service Authorization Reference, Amazon S3: https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazons3.html
- Conditional writes: https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html
- Enforcing conditional writes: https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes-enforce.html
- Conditional deletes: https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-deletes.html

| Fact | Source |
|---|---|
| `s3:if-match` and `s3:if-none-match` are String condition keys ("Filters access by the request's 'If-Match' / 'If-None-Match' conditional header") | Service Authorization Reference, condition keys |
| Both keys are listed on `s3:PutObject` (object and access point resources) | Service Authorization Reference, actions |
| `s3:PutObject` is the action for PutObject, CreateMultipartUpload, UploadPart, CompleteMultipartUpload and a CopyObject destination | Service Authorization Reference, API-to-action table |
| AWS's own enforcement examples use `Null` on these keys, e.g. a Deny on `s3:PutObject` with `"Null": {"s3:if-match": "true"}` | Enforcing conditional writes, examples 1 to 3 |
| `If-None-Match` expects `*`; `If-Match` expects an ETag; a mismatch is `412 Precondition Failed`; a concurrent conflicting request can get `409 Conflict` | Conditional writes |
| `If-None-Match` applies only to the current version; if the current version is a delete marker, the write succeeds | Conditional writes, note on versioned buckets |
| CopyObject without either header: 403; with them: 501 Not Implemented | Enforcing conditional writes |
| Conditional deletes exist (`If-Match` on DeleteObject, `*` or an ETag); key `s3:if-match` | Conditional deletes; enforcing conditional deletes |

**Not established by the pages:**
- whether `If-Match: *` is accepted on PutObject. W4 denies it anyway on leases;
- the exact Actions-table rows for DeleteObject and DeleteObjectVersion. W4 denies both
  unconditionally, so no condition key is needed there.

## 3. The cases the owner asked to evaluate

| Case | Result |
|---|---|
| `If-None-Match` on the first acquisition | allowed (`*` only). A second creator gets 412 from S3 |
| `If-Match` on renewal | allowed with an ETag; the value is checked by S3 (412 if stale) |
| `If-Match` on logical release | the same: release is a conditional overwrite with `status = released` |
| Write with a wrong ETag | not visible to IAM; S3 refuses it with 412 (documented). Tested in the lease suite against moto |
| Write with no condition | **denied** (bucket policy, shared policy, watchdog policy) |
| Concurrency between owners | S3 serializes conditional writes: one 200, the other 412 or 409. The lease's own tests cover the race (`tests/test_lease.py`) |
| Versioning | the bucket is versioned. `If-None-Match` only sees the current version, so a delete marker would let a new creator succeed: **DeleteObject is denied to every principal**. Removing the current version would make an older lease current again (a rollback of the generation): **DeleteObjectVersion is denied to every principal** |
| Version expiry | the lifecycle rule expires *noncurrent* versions after 30 days. The current lease never expires. The lease keeps its last 20 transitions in the object itself, and the campaign evidence is exported. That is a service action, not a principal, so IAM does not apply |
| Other writes: multipart | `CreateMultipartUpload` and `UploadPart` carry no conditional header, so they are denied on leases; no multipart lease can be assembled |
| Other writes: copy | CopyObject into a lease: denied without a header, 501 with one |
| Other writes: tagging | `PutObjectTagging` does not change the body or the ETag that the protocol compares. Not denied |
| Other writes: ACL, retention, legal hold | denied to GitHub roles (`DenyStateBucketChanges`); ACLs are disabled (`BucketOwnerEnforced`); Object Lock is not enabled |
| Other writes: restore, replication, encryption | `RestoreObject`: Standard storage class, nothing to restore. Replication: no configuration, and `PutReplicationConfiguration` is denied to GitHub roles. `UpdateObjectEncryption` changes encryption, not content; not evaluated further |
| Session policies | they can only narrow a session's permissions; they cannot lift an explicit Deny. The plan's read-only session policy (D-76) is therefore unaffected |
| All roles involved | deploy and cleanup write leases (conditionally); watchdog writes them; audit reads them; run and publish have no access. All are bound by the bucket policy; GitHub roles by the shared policy; the watchdog by its own |
| Administrative and break-glass | the break-glass wrapper uses the same lease code, so its writes are conditional. Its operator is not a project role, so only the bucket policy binds it. An administrator can still change the bucket policy (`PutBucketPolicy` is denied to every GitHub role). That escape hatch is visible in CloudTrail and is the documented recovery path for a corrupt lease: conditional writes with `aws s3api put-object --if-match`, never a delete |

## 4. Residual risks (not removed by W4)

1. **The header's presence is not ownership.** IAM sees that `If-Match` is present, not whose
   ETag it carries. A principal allowed to read and write leases can read the current ETag and
   overwrite another holder's lease. Only the lease code's holder checks prevent that. Those
   principals are deploy, cleanup, the watchdog and administrators; run, audit and publish cannot.
   A test states this limit explicitly (`test_a_correct_etag_is_not_proof_of_ownership`).
2. **Administrators** can change the bucket policy. That is accepted as the recovery path.
3. **Suspending versioning** is denied to GitHub roles only. With versioning suspended, the version
   protections above would not apply. The conditional-write behaviour under suspension is not
   documented in the pages read.
4. **The policy text is evaluated offline, not AWS.** The effective behaviour is shown only by A1.

## 5. Tests

| Kind | What |
|---|---|
| Terraform (mocked) | `budget-guardrails`: run `w4_lease_protection_for_every_principal` (each statement, `Principal = "*"`, deny-only bucket policy, TLS statement kept). `iam-guardrails`: run `w4_lease_writes` (shared and watchdog statements, deletion and version denies, 6,144-character limit, no lease access for run, audit and publish: A-80 deferred) |
| Negative (Python) | `tests/test_lease_write_policy.py`. It evaluates the bucket template's statements with IAM's documented operator semantics: <ul><li>every request the lease code sends in a full acquire, renew, intent, release and takeover sequence is allowed;</li><li>nine bypasses are denied;</li><li>other state objects are out of scope;</li><li>the ownership limit holds</li></ul> |
| Mutations | 10 IAM mutations (`w4-*` in `tools/checks/iam_mutations.py`, detected by `terraform test`) and 6 lease-runner mutations (`w4-policy-*` and `lease-code-sends-unconditional-writes`, detected by the Python tests): all detected. The existing `a71-leases-deletable` anchor moved with the new statement and is still detected |

## 6. For the next plan and M-pre

- **Plan effect (expected):** in-place updates, no new resource:
  - `aws_s3_bucket_policy.state` (bucket policy);
  - `aws_iam_policy.github_guardrails` (shared policy);
  - `aws_iam_role_policy.watchdog`.
- **M-pre scenarios to add** (simulation with the context keys `s3:if-match` and
  `s3:if-none-match`, and the bucket policy as the resource policy where the simulator accepts
  one). For deploy, cleanup and watchdog:
  - unconditional PutObject on a lease: denied;
  - `If-None-Match: *`: allowed;
  - `If-Match` with an ETag: allowed;
  - `If-Match: *`: denied (bucket policy);
  - `If-None-Match` with an ETag: denied (bucket policy);
  - DeleteObject and DeleteObjectVersion: denied.

  For run, audit and publish: no lease write at all. The simulator does not model session
  policies or S3's ETag check; those stay limitations.

## 7. A1 preparation (not run; needs the owner's authorization after the apply)

A1 shows the effective behaviour in AWS. It uses one probe object, `leases/a1-w4-probe.json`. The
key does not match the deployment ID pattern, so the cleanup, the watchdog and the campaign
ignore it. **A lease can never be deleted, so the probe stays in the bucket permanently**: a few
hundred bytes, with negligible cost.

| Step | Identity | Request | Expected |
|---|---|---|---|
| 1 | cleanup role | PutObject, `If-None-Match: *` | 200 (created) |
| 2 | cleanup role | same again | 412 |
| 3 | cleanup role | PutObject, no header | AccessDenied |
| 4 | cleanup role | PutObject, `If-Match: *` | AccessDenied |
| 5 | cleanup role | PutObject, `If-None-Match: "<etag>"` | AccessDenied |
| 6 | cleanup role | PutObject, `If-Match: <stale ETag>` | 412 |
| 7 | cleanup role | PutObject, `If-Match: <current ETag>` | 200 |
| 8 | cleanup role | DeleteObject; DeleteObjectVersion (current version ID) | AccessDenied (both) |
| 9 | deploy role | steps 3, 4, 8 | AccessDenied |
| 10 | run and audit roles | PutObject with `If-Match` | AccessDenied (no allow: A-80 deferred) |
| 11 | the owner's administrator session | steps 3 and 8 | AccessDenied (bucket policy binds every principal) |

The evidence records the status codes and the request IDs, with no account ID or ARN; the logs
are sanitized.
