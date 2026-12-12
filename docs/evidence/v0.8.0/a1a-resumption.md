# A1a resumed from step 7: consolidated result

Recorded 2026-12-12. Authorized by the owner after #39 (D-84): revise the acceptance criterion
of steps 6 and 7, then resume A1a from step 7 on the same two keys. Plain HTTP stays at the
simulator result (B8) by decision, and no identity was created. **Result: steps 7 to 10 and the
ten concurrency rounds behaved as the revised protocol requires; both test leases are
`released`.** A1a is **complete with limitations**, not passed in full: the wildcard
statements of W4 and the plain-HTTP refusal are not shown by a real request (section 6).

Sanitized facts only: no account, ARN or bucket name. The raw console log, the sanitized reports
and the registration files are kept outside the repository (owner-only).

## 1. First run (unchanged)

The [first run](a1a-lease-validation.md), 12:49:12Z to 12:49:18Z: steps 1 to 5 passed; step 6
(`If-Match: *`) expected 403 from W4 and observed **501 `NotImplemented`** from S3. The record,
its expectation and its result are kept as they were. Its report (SHA-256 `96f03353…`) is the
input of the resumption and was only read.

## 2. Why it stopped

The stop criteria included "a W4 protection behaves unexpectedly". The 501 is a refusal, but by
S3 and not by the bucket policy, so W4's `DenyWildcardLeaseOverwrite` was not shown. The script
stopped, left the test lease `held` and released nothing.

## 3. Criteria revision (D-84, after the first run)

Approved by the owner for steps 6 and 7 only, after the first run and without changing its
result:

| Outcome | Classification |
|---|---|
| 403 `AccessDenied` | operation refused; attributed to W4 only with sufficient evidence (S3's error message naming an explicit deny in a resource-based policy) |
| 501 `NotImplemented` | refused by S3; W4 not shown by this operation |
| any 2xx | critical protection failure; stop at once |
| any other outcome | unexpected; stop and investigate |

No error is an automatic pass. Step 6 keeps its original expectation (403) and its observed
result (501). W4 is unchanged.

## 4. The revised script and its rehearsal

`tools/validation/a1a_lease.py`, new SHA-256
`f74a46a1a81826ab6434c0f593791d7f9263b7ec10b13c500f5c42fac413b026` (commit `3deeb5a`); the first
run's version `869ca2e8c3ff609e547378f94ae45fc41e2a7f4c1fb3463786563a2afedb5bd0` stays in the
history at `f3fc541`.

- **Scope:** the two keys of token `4a559e8d` only (exact set and pattern); a resumption only for
  that token, only from step 7, and only when the prior report says the run stopped at step 6.
  The output file may not exist: earlier results are never overwritten.
- **Identity:** the caller's account must equal the authorized profile's account, the caller
  must be that profile's SSO role, the region us-east-1. Every S3 call carries the expected
  bucket owner.
- **Proof that the object is the first run's, before any write:** policy hash; versioning; only
  that key under `leases/`; exactly the two version IDs, ETags and sizes of the first run, no
  delete marker; both bodies read by version ID with an MD5 equal to their ETag; content with
  holder `breakglass`, run `a1a`, owner `a1a-4a559e8d`, generation 1, history `acquired` then
  `heartbeat`; the race key with no version and no delete marker. **The lease's expiry is never
  a reason to take it over:** the release uses `Lease.adopt`, which checks owner and generation,
  and the script also requires the adopted ETag to be the first run's.
- **No retries:** one attempt per SDK call; the lease code's release is capped at one write (a
  second attempt stops before it is sent).
- **Unexpected change:** the main key is re-read after step 7 and before the release; any
  change stops the run.

`tools/validation/a1a_rehearsal.py` runs the resumption against moto, a local fake S3, with
no AWS access. moto does not evaluate bucket policies, so the W4 refusals and every fault are
injected at the HTTP layer; the script runs unmodified. **18 scenarios, all as expected**
before the real run (summary SHA-256 `117d776a…`). After the run, the rehearsal's fake account,
ARN and credentials were replaced by the project's placeholders so the repository check passes.
It was rerun (summary `869fac2f…`) and the validated script did not change.

**Correction, 2026-12-12:** that rerun was **not** equivalent. Its placeholder messages contained
angle brackets, which made the injected XML error bodies invalid. botocore then lost the error
code and the message, so scenario 2 (403 with a resource-policy deny) showed "attribution not
shown". It was still counted as passing, because the rehearsal did not check the attribution.
The rehearsal before the real run (`117d776a…`) was correct. The rehearsal now uses plain words
and checks the attribution of step 7 and of the deletions. Rerun: 18 of 18, with the
attributions as designed, and summary `117d776a…`, **identical to the rehearsal before the real
run**. `tests/test_rehearsal_attribution.py` now catches the defect: it parses every injected
message through botocore, and a mutation with angle brackets shows the loss. This does not affect
the real run, which read S3's own messages. No A1a operation was repeated.

| Scenario | Outcome |
|---|---|
| valid resumption; step 7 answered 501, 403 with a resource-policy deny, 403 without attribution | completes; 10 rounds, one winner each; both keys `released`; 3 and 20 versions; no delete marker |
| step 7 answered 412 | stop (other code) |
| step 7 answered 2xx | critical stop |
| step 7 connectivity failure | stop (connectivity) |
| prior report's ETag differs from the bucket | stop before any write |
| object changed by another process before the run | stop before any write |
| object changed by another process during the rounds | stop before the release (`LeaseLost`) |
| unexpected owner | stop before any write |
| race key already written by another process | stop before any write |
| another token; a prior report naming another key | stop before any AWS call |
| another account | stop after the identity call |
| a race participant gets 403; a connectivity failure | stop, classified (authorization; connectivity) |
| two participants win | critical stop |
| a deletion is accepted | critical stop |
| the guard on four keys outside the scope | four refusals |

**The ten rounds (shown offline before the real run).** Each round uses only the race key and
starts from a checked state: absent for round 1, `released` by the previous round otherwise. Two
participants, each with its own S3 client, wait on one barrier and send the same conditional
write: `If-None-Match: *` on the absent key, `If-Match: <the released ETag>` on a released one
(the project's acquire-after-release). The winner then releases with `If-Match` on its own ETag,
which resets the logical state for the next round. There are no deletes, and every write is
conditional.

## 5. Resumption (measured)

**Pre-checks, 18:23:00Z (read-only):**
- the account and the SSO role equal the `pessoal` profile's; region us-east-1;
- the watchdog is dry-run and its schedule `DISABLED`;
- no deployment registry object, no ECS cluster, no running Step Functions execution.

Then, inside the script, every proof of section 4 passed. The lease had expired at 12:59:15Z;
the expiry was not used to take it over.

**Run: 18:23:14.256Z to 18:23:34.632Z (20.4 s), exit code 0.**

| Step | Request | Criterion | Observed | Shows |
|---|---|---|---|---|
| 7 | write with `If-None-Match: <current ETag>` | refused (D-84) | **501 `NotImplemented`**; the object unchanged (same ETag and version afterwards) | refused by S3; **W4 not shown** |
| 8 | ten contests on the race key | exactly one winner per round | **10 of 10**: one 200 and one 412 each | S3 conditional writes |
| 9 | release of the main key: `Lease.adopt` + `release` (one `If-Match` write) | reads back `released`, same owner, generation 1 | yes | the project's lease code |
| 9 | the race key after round 10's release | reads back `released` with round 10's ETag | yes | — |
| 10 | `DeleteObject` on the main key | 403 | **403 `AccessDenied`**, S3 naming an explicit deny in a resource-based policy | **W4 shown** |
| 10 | `DeleteObjectVersion` on the first version | 403 | **403 `AccessDenied`**, same attribution | **W4 shown** |
| 11 | plain HTTP | not run by decision | — | simulator only (B8) |
| 12 | read-back | — | see section 7; policy hash before = after | — |

**Rounds.** Participants `rNN-p0` and `rNN-p1`. ETags are shortened to 8 characters; the report
keeps them whole.

| Round | Initial state (ETag) | Condition | Codes (p0, p1) | Wins | Refusals | After contest | Release | Final state (ETag) | Contest ms | Round ms |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | absent | `If-None-Match: *` | 200, 412 | 1 | 1 | held by r01-p0 | 200 | released (`37006a4a`) | 1078.9 | 1904.7 |
| 2 | released (`37006a4a`) | `If-Match` `37006a4a` | 200, 412 | 1 | 1 | held by r02-p0 | 200 | released (`0183af56`) | 670.8 | 1484.1 |
| 3 | released (`0183af56`) | `If-Match` `0183af56` | 200, 412 | 1 | 1 | held by r03-p0 | 200 | released (`299575f1`) | 648.6 | 1465.2 |
| 4 | released (`299575f1`) | `If-Match` `299575f1` | 200, 412 | 1 | 1 | held by r04-p0 | 200 | released (`1549610d`) | 626.7 | 1439.1 |
| 5 | released (`1549610d`) | `If-Match` `1549610d` | 200, 412 | 1 | 1 | held by r05-p0 | 200 | released (`311583a0`) | 629.5 | 1439.1 |
| 6 | released (`311583a0`) | `If-Match` `311583a0` | 200, 412 | 1 | 1 | held by r06-p0 | 200 | released (`fadd928a`) | 674.8 | 1470.2 |
| 7 | released (`fadd928a`) | `If-Match` `fadd928a` | 200, 412 | 1 | 1 | held by r07-p0 | 200 | released (`3051538f`) | 670.3 | 1470.2 |
| 8 | released (`3051538f`) | `If-Match` `3051538f` | 200, 412 | 1 | 1 | held by r08-p0 | 200 | released (`2c0a0e44`) | 632.5 | 1455.7 |
| 9 | released (`2c0a0e44`) | `If-Match` `2c0a0e44` | 200, 412 | 1 | 1 | held by r09-p0 | 200 | released (`2be564ce`) | 587.7 | 1383.9 |
| 10 | released (`2be564ce`) | `If-Match` `2be564ce` | 200, 412 | 1 | 1 | held by r10-p0 | 200 | released (`f2bf2cc3`) | 620.4 | 1406.7 |

Every refusal was a precondition failure (412); there was no 409, no authorization failure and
no connectivity failure. **Reading of the timings (measured, then hypothesis):**
- **Measured:** the loser's call lasted about twice the winner's, about 620 ms against 310 ms.
  From the client's side, both requests were in flight together.
- **Measured:** S3 resolved them one after the other (412, not 409), and `p0` won every round.
- **Hypothesis:** the order comes from the client side, for example thread start order. It
  was not investigated.

So the rounds show exactly one winner per contest and a winner's write that cannot be lost. They
do not show a symmetric race or S3's 409 path. The project's code treats 409 and 412 alike.

## 6. Consolidated result

| Property | Real request | S3 | W4 | Simulator only |
|---|---|---|---|---|
| conditional create; refusal on an existing key (412) | step 1, 2 | **shown** | — | — |
| conditional renewal; refusal of a stale ETag (412) | step 3, 4 | **shown** | — | — |
| one winner per contest, ten rounds (412 for the loser) | step 8 | **shown** | — | — |
| the project's lease code: acquire, renew, adopt, release | steps 1, 3, 9 | **shown** | — | — |
| unconditional write refused | step 5: 403 | refused | **shown** by reasoning: the administrator session has an Allow, so only the bucket policy can deny | B1 |
| `If-Match: *` refused | step 6: 501 | **refused by S3** | **not shown** | B5, level M |
| `If-None-Match` other than `*` refused | step 7: 501 | **refused by S3** | **not shown** | B3, level M |
| `DeleteObject`, `DeleteObjectVersion` refused | step 10: 403 | refused | **shown** (S3 names a resource-based policy deny) | B6, B7 |
| versions kept, no delete marker | step 12 | **shown** | — | — |
| plain HTTP refused | not run | — | configured; **not validated by a real request at A1a** | **B8** |
| the GitHub roles' permissions; the intersection with session policies | not in A1a | — | — | A1b, A2 |

**Not shown, and why:**
- W4's `DenyWildcardLeaseOverwrite` and `DenyLeaseCreateExceptIfAbsent`: S3 refuses both forms
  first (501). They stay as defense in depth, shown only in the simulator. **Not removed and not
  weakened.**
- `DenyInsecureTransport`: configured and simulated (B8). Not validated by a request, because a
  signed request over plain HTTP would expose the signature and the session token; the owner chose
  not to create a throwaway identity. **To review before C1.**

A1a uses the operator's administrator session, which the bucket policy binds. **It is not a proof
of the GitHub roles' permissions; A1b and A2 remain required.**

## 7. Final state of the objects (measured)

| Key | Versions | Delete markers | Current version | State |
|---|---|---|---|---|
| `leases/a1-validation-20261212-4a559e8d.json` | 3 (745 + 564 + 454 = 1,763 bytes) | none | `1Y8IYbLJ…`, ETag `690431d0…` | **released** (owner `a1a-4a559e8d`, generation 1) |
| `leases/a1-validation-20261212-4a559e8d-race.json` | 20 (3,862 bytes) | none | `WyYhL4Bu…`, ETag `f2bf2cc3…` | **released** (round 10's winner) |

- **First run's versions:** both are intact (`DgZwXSEr…` and `X.UuGQu1…`).
- **Other objects:** nothing else is under `leases/`; the bucket policy is unchanged (hash before
  equals after); the Terraform state, the registry and every other prefix were not touched.
- **Retention:** the objects stay as evidence. The noncurrent versions (2 and 19) expire after
  30 days through the existing lifecycle rule, which was not changed. The sanitized reports keep
  every version ID and ETag.

## 8. Operations and cost

**Script requests:**
- 32 `PutObject`, of which 21 were accepted: 10 winners, 10 round releases and 1 main release.
  11 were refused: step 7's 501 and the 10 losers' 412.
- 35 `GetObject`, 1 `HeadObject`, 2 `ListObjectsV2`, 4 `ListObjectVersions`, 2 `GetBucketPolicy`,
  1 `GetBucketVersioning`.
- 2 `DeleteObject`, both refused, and 1 STS call.

**Pre-checks:** 1 S3 read, plus control-plane reads (Lambda, Scheduler, ECS, Step Functions, STS).

**Storage:** about 4.6 KB more, 5,625 bytes in all.

**Estimate:** about **USD 0.0002** at list price.
- Write and list requests cost USD 0.005 per 1,000 and reads USD 0.0004 per 1,000; deletes are
  free; storage is negligible.
- With the first run, **about USD 0.0003 for A1a**, inside the authorized increment (under
  USD 0.001).
- This is not a billed amount; it is to be reconciled with the bill.

| File (outside the repository) | SHA-256 |
|---|---|
| resumption report (sanitized) | `fa6bbed39cd40e717767bd51577d386cd3dae22331dea9775c7e5f17fd7da2af` |
| resumption console log | `f2a66455634079df47963679f4959212431bb8a820e12c572065ae6682d1be5a` |
| resumption registration (keys, prior report hash, script hash) | `e3a3572a55a8c6283c5c56ce435639cd404a9f4fcc942eb4a524954b4ccbdbe2` |
| first run's report (input, unchanged) | `96f033536b77d275e7f8b5d1e0669bf2d9e2993e628d04043986344ff72c61f9` |

## 9. Residual risks

- **W4's two wildcard statements:** shown only in the simulator. If S3 began to accept those
  forms, the first real proof would come from production use. Mitigation: they are in the
  policy and tested by the IAM simulation on every change.
- **Plain HTTP:** no real request; the bucket policy statement is the only control, shown in the
  simulator. To review before C1 (D-84).
- **Concurrency:** S3 resolved every contest sequentially (412) and the same participant won;
  the 409 path is shown only offline. The lease code handles 409 and 412 alike.
- **Administrator session only:** the GitHub roles and their session policies are not
  exercised (A1b, A2).
- **Test objects:** 23 versions under `leases/`, all `released`. No code reads them: the
  watchdog and the cleanup derive lease keys from registry entries.
