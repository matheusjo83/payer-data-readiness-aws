# Effort record: pull requests #13 to #18 (for the technical article)

Recorded 2026-12-11. All times are UTC.

**Source of each figure:**
- **measured:** the GitHub API (pull requests, workflow runs), the local session log
  (message timestamps), the work log;
- **estimate:** a figure decided or computed before the fact.

Figures are not added across intervals that overlap, and nothing is extrapolated. Vendors and
tools are named only where a figure comes from them.

## 1. Time

### 1.1 Working session (measured, local session log)

| Interval | Start | End | Duration |
|---|---|---|---:|
| From the owner's instruction that produced #13 to the next authorization (one continuous session, no parallel session) | 15:27:58 | 17:22:11 | 1 h 54 min 13 s |

Inside that interval, Claude Code worked on several fronts in parallel (tool calls overlap).
**No per-front duration is given, because the fronts were not timed separately.** The pull
request intervals below overlap and are not added up.

### 1.2 Pull requests (measured, GitHub API)

| PR | Content | Created | Merged by the owner | Open for | Files | Lines added / removed |
|---|---|---|---|---:|---:|---|
| #13 | Review before the watchdog (documentation) | 15:39:46 | 15:58:08 | 18 min 22 s | 11 | 942 / 24 |
| #14 | Docker-absent shim test | 15:48:38 | 16:15:41 | 27 min 3 s | 1 | 11 / 5 |
| #15 | Campaign controller (`campaign.py`) | 16:13:50 | 16:44:23 | 30 min 33 s | 8 | 1,649 / 21 |
| #16 | Watchdog lease integration, W1, W2 | 16:52:21 | 17:20:45 | 28 min 24 s | 9 | 1,086 / 54 |
| #17 | Break-glass wrapper | 17:11:41 | open | | 6 | 793 / 2 |
| #18 | Image, preflight, cost and critical-path documents | 17:16:26 | open | | 7 | 529 / 1 |

"Open for" includes the owner's review time and the CI time; it is not work time.

### 1.3 Tool time (measured, work log)

| Tool run | Duration |
|---|---:|
| Terraform plan of `6334336` (connected, read-only) | 14 s |
| IAM simulation M-pre, 74 scenarios | 1 min 46 s |
| PostgreSQL integration tests, 28 tests in isolated containers | 80.7 s |

### 1.4 CI time (measured, GitHub API; workflow `ci`, the six branches)

| Measure | Value |
|---|---:|
| Completed runs | 10: 8 passed, 1 cancelled by a newer push, 1 failed |
| Sum of run durations (each run's wall time; runs overlap) | 1 h 54 min 26 s |
| Wall time with at least one run active (the union, no overlap counted twice) | 1 h 29 min 51 s |
| Span | 15:39:49 to 17:40:31 |

The failed run (17:31:56 to 17:40:31) was on a merge of `main` into #17 (`537b8dd`). The test
`tests.test_campaign.StageTest.test_cancellation_during_apply` (from #15) failed once: outcome
`recovery` instead of `cancelled`. It is not reproduced locally (8 of 8 passes), and it passes on
`main`. It is recorded as an intermittent failure under investigation; the failed job was re-run.

Run durations are the workflow's wall time, not billed runner minutes. GitHub's billing was not
checked; no figure here comes from it.

### 1.5 Estimated against observed

| Item | Estimate (made before) | Observed |
|---|---|---|
| Local integration run, first time | 30 to 60 min, mostly image pulls and builds | 80.7 s for the tests; setup time not measured separately |
| Merge to C1 readiness | not estimated per pull request | not applicable |

No other per-task estimate was recorded beforehand, so no other comparison is made.

## 2. Who did what

| Kind | Items |
|---|---|
| **Human interventions** (the owner) | 2 instructions in the interval (15:27:58, 15:38:34); 4 merges (#13 to #16); `main` merged into two branches. One of those merges (`386a968`, into #16) dropped 18 mutations and a backlog row from the resolved files. Found afterwards by a file-by-file comparison; restored in #19 |
| **AI-assisted work** (Claude Code, under the owner's authorizations) | code, tests, mutations, Terraform source, documents, commit messages and pull requests of #13 to #18; the plan and M-pre runs; the local integration run |
| **Architectural decisions** | by the owner only: D-79 and D-80 (approvals with conditions). Proposed and still open in this period: A-77 to A-81 and W4. Claude Code proposes and the owner decides (design first, CLAUDE.md) |

## 3. Defects, fixes, rework, tests

| | Count | Detail |
|---|---:|---|
| Defects found and fixed before merge | 7 | listed in the work log entry "offline work of D-80" (template injection, the watchdog continuing after a listing error, an unrealistic concurrency test, a surviving mutation, duplicated IAM mutation targets, `preexec_fn`, literal ARN patterns) |
| Defects found after merge | 1 | the merge that dropped the watchdog mutations; rework in #19 |
| Intermittent CI failure | 1 | section 1.4 |
| Tests added or changed | | #14: the Docker-absent shim test made runnable on machines with Docker; #15: 30 tests, 15 mutations; #16: 33 tests, 18 code and 6 IAM mutations, 21 Terraform runs; #17: 22 tests, 11 mutations |

## 4. Cost

| | Value | Kind |
|---|---:|---|
| AWS spend of the period | USD 0.00 | estimate: the only AWS calls were STS, an IAM simulation and plan reads, which have no list price. No bill has been checked for the period |
| C1 allocation | USD 3 | limit (D-72) |
| Project allocation | USD 50 | limit |

The five C1 cost scenarios of the [reassessment](c1-cost-reassessment.md) are kept unchanged.
They are gross list-price estimates with 30 % contingency, not billed amounts:

| Scenario | Total (USD) |
|---|---:|
| Baseline, two lifecycles, 6 h | 2.16 |
| Slow provisioning and cleanup, 8 h | 2.36 |
| Idle up to 12 h | 2.76 |
| Idle up to 14 h | 2.96 |
| One retry (third partial lifecycle) | 3.06 |

Two further sensitivity lines exist: a stuck run (3.96) and an abandonment of a day (4.97).

Billed cost is recorded separately after a campaign. The reconciliation (D-41) keeps three
amounts: gross, credits and billed.
