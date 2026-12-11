# Effort record: D-81 work (2026-12-11, evening)

This continues the earlier effort records. Every figure is labelled:
- **measured**: a timestamp, a test or a run log;
- **estimate**;
- **not measured**.

Engineering time is not measured. Wall-clock times come from pull request and merge timestamps
(GitHub API, UTC), and they include waiting. No advertising, and no comparison with other clouds.

## 1. Pull requests (measured)

| PR | Scope | Opened | Merged |
|---|---|---|---|
| #23 | Suite integrity check by stable identifiers | 20:45 | 21:24 (owner) |
| #24 | W4: no blind lease writes or deletions | 21:06 | 21:41 into #21's branch (owner) |
| #25 | The two timing races in the campaign and break-glass tests | 21:13 | open |
| #26 | D-81 record, C1 scope (A-79), the A-80 gate | 21:32 | open |
| #27 | C1 operations runbook | 21:35 | open |
| #28 | The mutation runs in their own CI job | 21:40 | open |
| #29 | A-77, A-78 and the second-execution gate | 21:57 | open |
| #30 | Build reproducibility result (A-81 review) | 22:04 | open |

**Human interventions (measured, from the merges):**
- the merges of #17, #19, #23 and #24;
- the merge of `main` into #21 (`3aba118`), which is section 2.

## 2. Mutations lost in a merge, and their recovery

| | |
|---|---|
| What happened (measured) | The conflict resolution of `3aba118` (merging `main` into #21) kept one side of the mutation list, and dropped the 9 A-81 lease mutations |
| How it was found (measured) | A normal push to #21 was rejected (non-fast-forward). The re-fetched branch was compared with the local one |
| Recovery (measured) | `ebc7e49`, a normal commit (no force push or reset). Each restored mutation was run alone and was detected; the list returned to 81 |
| Prevention (measured) | #23: one register per change in `tools/checks/required/`, checked by identifier, not by count, in CI. In #29 it found two stale anchors and one ambiguous anchor before any mutation ran |
| Rework (measured) | one restore commit and one register commit on #21 |

## 3. The intermittent cancellation test

| | |
|---|---|
| Cause (measured) | The test clock against the controller's minute-based deployment tags, plus a fixed `sleep(1.0)` race. The signature was reproduced deterministically with a controller clock one minute ahead |
| Result (measured) | Old code: 0/100 failures idle, **100/100 under load** (40 busy processes on 20 cores). Fixed code: 0/100 idle, 0/100 under load |
| CI frequency (estimate) | about 2 % (hypothesis); one failure observed in 11 CI runs. Evidence: `docs/evidence/v0.8.0/intermittent-cancellation-test.md` (#25) |
| Fix | deterministic synchronisation on observed events; no test disabled, and no rerun counted as a fix |

## 4. Registry cost estimate (A-81)

- **The figure (estimate):** at most USD 0.20 a month.
  - Basis: two retained pipeline releases at the measured 1.0 GB uncompressed.
  - Source: the C1 cost reassessment (#18).
- **The persistent stack** goes from USD 0.05 to 0.31 a month with the registry (estimate). Both
  amounts are recorded apart from the USD 3 C1 allocation.
- **Billed amounts:** not measured. Nothing exists in AWS.

## 5. W4 (#24)

- **Measured:**
  - 9 IAM mutations, 6 lease mutations, 2 Terraform runs and 7 unit tests, all registered;
  - every mutation detected;
  - the official AWS facts are cited with their URLs in the W4 document, `docs/evidence/v0.8.0/w4-lease-write-protection.md` (#21 after #24).
- **Defects found while implementing (measured):**
  - an IAM mutation anchor broke;
  - an existing watchdog assertion had to skip Deny statements.
- **Rework:** one Terraform check rerun after a provider registry network timeout. It is
  infrastructure, not a code defect.
- **Not done:** A1, which is prepared but needs a separate authorization.

## 6. A-80 deferred for least privilege

- **Measured:**
  - the run role gets no lease access;
  - the W4 Terraform test asserts it;
  - A-77 works without it, because the run jobs check the window handed over by deploy (#29).
- **Cost of the choice:** the run jobs act on time, not on a fencing token. That is residual risk
  1 in document 22, section 3, and it is tested.
- **A-80** stays a mandatory C2 gate (backlog 0.8-16).

## 7. Second-execution financial model (#29)

| | |
|---|---|
| Formula (owner) | `E1 + max(1.08, E1) + 0.30 ≤ 3.00` |
| Constants (measured against `cost/estimate.py`) | USD 1.08 at 3 h, plus 0.10 per extra hour, rounded up to the cent. The estimator gives 1.0782 at 3 h, 1.1784 at 4 h and 1.2786 at 5 h. The test keeps the controller at or above the estimator, by less than 2 cents, from 0 to 8 h |
| Defect found (measured) | A floating-point error turned 1.18 into 1.19 before the cent rounding. It was fixed by rounding before the ceiling, and the test covers it |
| Approved examples (measured) | eligible at 3 h (projection 2.46) and 5 h (2.86); not eligible at 5.5 h (hours) or with a billed E1 of 1.68 (projection 3.66) |

## 8. CI time (measured)

- **Before #28:** `adapters` took 15 to 19 minutes of its 20-minute limit. Lifecycle tests took
  396 s and mutation runs 645 s, on #21. #22 was cancelled at 20 minutes, just after
  `72/72 detected`.
- **After #28 (its own run):** `adapters` took about 6.5 minutes, with the mutations in a parallel
  job.
- **One `main` run failed** at `3b0bfc4` while starting the database services (infrastructure).
  The next `main` run passed.

## 9. Local mutation runs (measured)

- **Time:** a mutation that runs the moto stage tests takes 1 to 2 minutes; a pure one takes
  seconds.
- **One mutant hung the stage suite:** the window check removed made smoke wait for a Step
  Functions execution that never ends under moto, at 99 % CPU for over 4 minutes. The test now
  mocks the wait in every subtest, so a mutant fails at once. The runner's 900 s timeout would
  have stopped it.

## 10. Build reproducibility (#30, measured)

- **Without a fix:** pipeline and api are not reproducible across two builds without cache. The
  `publish.yml` gate fails closed.
- **With a candidate fix, a proposal:** both are reproducible run to run.
- **Causes:**
  - file times and the configuration's `created` time;
  - the apt and dpkg logs;
  - timestamp-based `.pyc` files;
  - a pip cache left by a nested sdist build.
- **Machine time:** about 6 minutes for the four builds without a fix, and 7 minutes for the
  four with it.
- **One incident:** the `docker save` archives filled the temporary area, which is in memory. The
  owner approved deleting the files this session had created, and the measurement was repeated.
  The default build cache was never touched.

## 11. Limits

- Engineering time and AI time are not measured separately.
- Wall-clock times include waiting for merges and CI.
- No AWS cost was incurred: USD 0.00.
