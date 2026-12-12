# A1b: the four GitHub roles against W4 and the lease protocol (run 49024253617)

Recorded 2026-12-12. **Authorization:** the owner's approval of PR #42's results and the A1b
authorization of 2026-12-12 (D-88). The protocol and expected results are in
[the activation record](a1b-activation.md), sections 8 and 9.

**Result: complete. 29 of 29 checks passed in the four roles. No CRITICAL line, no `held`
lease, nothing outside the three `a1b-validation-*` keys.**
- The workflow was disabled right after the run.
- The operator's read-back agrees with the reports.

## 1. Before the run (read only)

| Check | Result |
|---|---|
| `main` CI on `08b2bd3` (merge of #42) | success, 6 of 6 jobs |
| `.github/workflows/campaign.yml` on `main` | SHA-256 `741bc011…7544`, equal to `approved.json` and to the reviewed source; structural check: 0 findings; no earlier run |
| Concurrent changes | no open pull request; `main` unchanged between the checks and the dispatch |
| Active campaigns | the registry holds no deployment; the only resources tagged `pdr:deployment-id` are the 10 permanent guardrails resources |
| Registry | SHA-256 `b0218484…`, `{"deployments": []}`, one version, AES256 |
| Watchdog | schedule `DISABLED`, mode unset (dry-run) |
| Budgets | two budgets of USD 50; actual spend USD 0.00 and forecast USD 0.32 for the month (AWS figures, not billed amounts) |

## 2. The run

- **Dispatch.** One dispatch at 20:46:19Z with `gh workflow run`: `main`, `confirm=A1b`.
- **Approval.** The owner approved `aws-campaign` in GitHub. Nothing was retried.

| Job | Started | Completed | Result |
|---|---|---|---|
| plan (no credentials) | 20:46:26Z | 20:46:36Z | success |
| *waiting for the owner's approval* | 20:46:36Z | 20:48:42Z | about 2 min |
| a1b-deploy | 20:48:42Z | 20:48:51Z | success |
| a1b-cleanup | 20:48:55Z | 20:49:08Z | success |
| a1b-run | 20:49:12Z | 20:49:27Z | success |
| a1b-audit | 20:49:31Z | 20:49:46Z | success |

- **Duration:** 3 min 25 s in all. About 1 min 4 s of it was in the four role jobs; the rest
  was the plan and the wait.
- **Sanitizer:** 0 replacements in every report, in the run and again locally.
- **Reports:** [a1b-run-49024253617/](a1b-run-49024253617/).

## 3. Result by role

| Role | Checks | Positive | Negative and W4 | Final state |
|---|---|---|---|---|
| deploy | 10/10 | acquire 200; renew 200; release 200, read back `released` | second `If-None-Match: *` 412; stale ETag 412; no condition 403 (resource-based deny: W4 shown); `If-Match: *` and `If-None-Match: <ETag>` 501 (refused by S3, W4 not shown by these: D-84); DeleteObject and DeleteObjectVersion 403 (W4 shown) | its key `released` |
| cleanup | 12/12 | the same on its own key; takes deploy's released lease with If-Match, generation 2, and releases it | the same as deploy | both keys `released` |
| run | 4/4 | `PDR_STATE_BUCKET` shown by HeadObject on the registry with the expected owner | lease GetObject 403 (no identity-based allow: A-80 deferred); create and renew 403 (identity-based deny); DeleteObject 403 (resource-based deny, W4 shown) | wrote nothing |
| audit | 3/3 | GetObject on deploy's key 200 (`released`) | write with the current ETag 403 (identity-based deny); DeleteObject 403 (W4 shown) | wrote nothing |

**Identity, in every job:** the role name was as expected, and the account matched its role-ARN
secret. Each job made one STS call: one token request and one assume-role attempt
(`disable-retry`).

## 4. Operator read-back (owner's session, read only, 20:50Z)

| Object | Versions | Current |
|---|---|---|
| `leases/a1b-validation-20261212-4280398f-deploy.json` | 5 (20:48:49Z to 20:49:06Z) | `released`, generation 2, history acquired → heartbeat → released → acquired after release (cleanup) → released |
| `leases/a1b-validation-20261212-4280398f-cleanup.json` | 3 (20:49:04Z to 20:49:05Z) | `released`, generation 1 |
| `leases/a1b-validation-20261212-4280398f-run.json` | none (404) | the run role cannot create it, as expected |
| `registry/deployments.json` | 1 | unchanged (`b0218484…`) |
| A1a's leases | 3 and 20 | unchanged |

- **Matches the expectation.** The deploy key reached version 5 and the cleanup key version 3,
  as section 9 expected.
- **Encryption.** AES256 on both lease objects.
- **Nothing else changed.** No delete marker outside `guardrails/`. The 10 permanent resources
  are unchanged, and the watchdog is still `DISABLED` and in dry-run.
- **The test objects stay.** W4 forbids deleting them; they are small and versioned. Their
  `expires_at` of 20:59Z only matters for a holder still active, and both are `released`.

**Workflow disabled** at 20:50:16Z (`disabled_manually`). Running it again needs a new
authorization, and re-enabling it too.

## 5. Limits

- **Trusts.** They are not exercised negatively, such as another branch, another workflow or a
  pull request. V-1 stays the only evidence of `job_workflow_ref`.
- **Wildcard forms.** For `If-Match: *` and `If-None-Match: <ETag>`, S3 answers 501 before the
  policy, so these requests do not show W4 (D-84, unchanged).
- **TLS.** Still shown only by simulation (B8).
- **CloudTrail.** The lookup at 20:50Z was too early: delivery lags. Section 6 records the one
  at 20:55Z.
- **Not validated by A1b:** the publish role, A2 and F-12.

## 6. CloudTrail (later lookup, 20:55Z, window 20:46Z to 20:52Z, read only)

- **`AssumeRoleWithWebIdentity`: exactly 4.** One per role job (`pdr-a1b-<role>-49024253617`)
  at 20:48:48Z, 20:49:02Z, 20:49:22Z and 20:49:40Z, all without error. This is the live sign of
  one attempt per job: `disable-retry`, D-87.
- **No management write event in the window.** The other events are reads: `GetCallerIdentity`,
  `ListBuckets`, `GetSchedule`, `GetResources`, `Decrypt`, and the operator's SSO sign-in.
- **What CloudTrail cannot show here.** S3 object-level calls are data events, which are not
  recorded by default; the reports and the version read-back cover them.

## 7. Cost (estimates at list price, not billed amounts)

| Item | Estimate |
|---|---|
| A1b: 48 S3 requests in the role jobs (17 deploy, 22 cleanup, 5 run, 4 audit) (PUT, GET, HEAD, LIST, DELETE classes); STS free | under USD 0.0005 |
| Pre-run and read-back reads (S3, Scheduler, Lambda, tagging, budgets, CloudTrail) | under USD 0.0001 |
| Storage of 8 small object versions | under USD 0.00001 a month |

GitHub Actions minutes are free for a public repository. The limits are unchanged: USD 50 in all,
USD 3 for C1, USD 0.31 a month recurring.
