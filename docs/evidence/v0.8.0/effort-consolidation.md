# Engineering effort: consolidation up to 2026-12-13 (for the article)

This consolidates the effort records ([13 to 18](effort-record-13-18.md), [D-81](effort-record-d81.md)), the
[O-1 results](o1-results.md) and the repository's history. Every figure is labeled:
- **measured**: git or GitHub timestamps, run logs;
- **estimate**;
- **not measured**.

Engineering time itself was never measured, so wall-clock figures include waiting and parallel
work. Parallel activities are **not summed** as if sequential. The number of pull requests, lines or
tests is not used as a measure of complexity, nor to compare clouds.

## 1. Calendar (measured, git and GitHub)

| Date | Commits on `main`'s history | Pull requests opened |
|---|---|---|
| 2026-12-07 | 35 | — (local repository, no remote yet) |
| 2026-12-08 | 60 | — |
| 2026-12-09 | 12 | — |
| 2026-12-10 | 24 | — |
| 2026-12-11 | 105 | 32 |
| 2026-12-12 | 42 | 20 |
| 2026-12-13 | (this work) | 1 |

- **Open to merge, measured over 51 merged pull requests:** median 0.28 h, 90th percentile 2.74 h,
  maximum 6.93 h.
- **What that interval includes:** CI, review and the owner's wait. It is not engineering time.

## 2. Methodology change (to be stated in any comparison)

- **Before D-88.** Many small pull requests, each with its own authorization and a human merge.
- **From D-88 (2026-12-12): extended autonomy.** Offline work, tests and documentation are
  grouped, and human interventions are batched into authorization blocks (O-1, O-2, O-3).
- **Why it matters.** Pull-request counts and waits before and after the change are not
  comparable, and other projects using a different method must not be compared with them directly.

## 3. Real execution and rework, O-1 (measured, from [O-1 results](o1-results.md))

| Item | Measured |
|---|---|
| A2 | 18 s |
| Watchdog dry-run | 3 s |
| F-12, three runs | 14 s, 3 min 23 s, 1 min 08 s |
| Rework caused by EC2 throttling under the one-attempt policy | one fix pull request (#48) and its CI cycle; one extra run; DryRun spacing and an endpoints-only scope (#50); one more run |
| Human interventions | merges of #45, #47, #48, #50, #52; the authorizations of O-1 and of the third run |
| Cost | about USD 0.057 (estimate) |

The governance choice of one attempt per call made throttling visible as stops. That cost is
attributed to the governance, not to the provider.

### Adoption of upstream v3.10.0, final validation (2026-12-23, measured)

| Item | Runner minutes | Result |
|---|---:|---|
| Equivalence matrix, method 2 (51392927533) | 397 | passed, 6 of 6 |
| Regression, method 1 (51392932321) | 57 | failed: one pending measurement |
| Regression, method 2 (51410989139) | 81 | passed; memory of dbt accepted for C1 (D-114) |
| Images and C1 twice, local (51414317898) | 19 | passed; baseline approved (D-116) |

Decisions: D-110 to D-116. Rework: a method judged by one control (D-113); a sanitizer that broke nested JSON (0.8-103). AWS cost: USD 0.00.

Security rework (D-117): identifiers in published records, contained the same day; the cause was a sanitizer that each publisher had to call and nothing checked. Corrected with a fail-closed barrier (ADR 0016), offline, USD 0.00.

## 4. Incidents and corrections (measured, from the records)

| Incident | Record |
|---|---|
| Mutations lost in a merge, then recovered with a normal commit | effort record D-81 §2 |
| Intermittent cancellation test (100/100 failures under load before the fix) | `intermittent-cancellation-test.md` |
| Stacked pull request merged into a branch, not `main` (#46), then corrected (#47) | `WORK_LOG.md`, 2026-12-12 |
| Candidate self-reference (a commit cannot name itself): found in O-2 preparation, solved by ADR 0011 | `o2-preparation.md` §2 |
| Non-reproducible images; Docker's default builder refusing `rewrite-timestamp` | `build-reproducibility.md`, `o2-preparation.md` §1 |

## 5. Categories for the article

| Category | Status |
|---|---|
| Application development (adapters, workload) | not measured separately (commits mix categories) |
| Cloud-native adaptation, infrastructure, security and governance, tests, CI | not measured separately; the pull-request titles and ADRs allow a later classification |
| Real execution | measured per run (section 3; C1 will add its own) |
| Human wait | measured as open-to-merge intervals, which include CI |
| Rework | measured per incident (section 4) |

From now on, the C1 package records measured stage and execution durations (Evidence Collector).
Engineering time per category stays **not measured** unless a time log is kept.
