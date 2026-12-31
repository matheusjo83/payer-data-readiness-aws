# Retirement of candidate v0.8.0-rc.8 (D-124)

Decided 2026-12-24, recorded in `main` on 2026-12-30 (D-125). AWS cost USD 0.00.

| Item | Value |
|---|---|
| Candidate | `v0.8.0-rc.8`: never tagged, published, authorized or executed |
| Reference commit | `d4efbfed37ab443639313e5402805e25d7c2a6e1`, preserved |
| Status | `retired` in `release-gates.json`; admission and publication refuse it (`tests/test_candidate.py`). The number is never reused, and no tag or release is created for it |
| Operational authorization | D-122, **not granted** |
| Reason | **a later review of what the security checks cover**, not a functional failure |
| Spend | 0. C1 booked stays USD 1.02 of 4.00; the balance of 2.98 is not an authorization |

## What the review found

| Limitation of the checks | Consequence |
|---|---|
| The scanner lists packages. A library compiled into another package has no entry of its own | findings in such libraries, some Critical, were not reported |
| Programs used as inputs were verified by hash and not scanned | a file can be the expected one and still have Critical findings |

The review rested on versions, published sources and build definitions. **No flaw was exploited and no incident occurred.** The correction belongs to the common baseline in the original project, so that every
cloud keeps the same one. The controls of this repository are corrected in their own pull request (D-125).

## What stays valid

- **The functional results at the reference commit:** equivalence matrix, regression, the two local C1 runs, the approved C1 baseline (D-116). They describe upstream v3.10.0 and are the reference for the next version.
- **The functional evidence of rc.7**, the C1 that passed on AWS on 2026-12-22. It showed that the workload runs, not that its components had no flaw. It is not reclassified.
- The [lifecycle simulations](rc8-early-simulations.md) and the lists of packages, as history. A new candidate repeats them.
- The statement "no Critical" in the earlier security reviews, **only for what the scanner covers**. Those records are kept as written, with this limitation.

## What ends

- The temporary [acceptance of 12 High vulnerabilities](rc8-accepted-vulnerabilities.md) (D-120): valid only for the executions of rc.8.
- The draft authorization in the [package](rc8-authorization-package.md), section 6.4.
- The approvals of rc.7 and rc.8: none passes to a later candidate.

Equivalence on AWS stays **NOT SHOWN EQUIVALENT**.
