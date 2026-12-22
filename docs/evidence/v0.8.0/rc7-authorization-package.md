# v0.8.0-rc.7: consolidated authorization package (proposal)

Prepared 2026-12-22. **Nothing here is authorized or has run.** The candidate's commit is **X7**, the merge commit of the
0.8-95 pull request. rc.7 is `proposed`. Equivalence stays **NOT SHOWN EQUIVALENT**. Steps, stop rules, contingency and presence
are those of the [rc.6 package](rc6-authorization-package.md); only what differs is here.

## 1. What changes from rc.6

| Area | Change |
|---|---|
| IAM, guardrails | **one policy, one action**: `states:ListExecutions` in `pdr-boundary`, limited to campaign state machines by the existing deny. **Needs an apply** |
| Checks | `requirements.py` counts a permission only when the role's policy and the boundary both allow it, covers the calls the state machines make themselves and every grant of the 22 roles; the contract is rendered with the persistent registry, as the deploy does |
| Workload, images, workflows, `lifecycle/` | no change |

## 2. Evidence for the IAM change

| Check | Result |
|---|---|
| Read-only plan against the account | 0 to add, **1 to change**, 0 to destroy |
| AWS IAM policy simulator, the rendered states role with the boundary | rc.6 boundary: `implicitDeny`; new: `allowed` on a campaign machine, `explicitDeny` on any other |
| The same, all 45 grants of the states role | all `allowed` |
| Offline, the 22 campaign roles against the boundary | no other gap; the rc.6 boundary is reported |

The simulator is AWS's policy evaluation, not a campaign: the state itself is still unproven in AWS.

## 3. Finance (estimates, gross list prices)

| Item | USD |
|---|---|
| Global budget, reserve, C1 cap | 50, 15, 4.00 (unchanged) |
| Booked, rc.1 to rc.6 | 0.82 |
| **rc.7 cap** | **3.18** |
| Run budget (cap less the 0.30 reserve); new work stops at | **2.88**; **2.59** |
| The execution, planned 3 h | 1.08 |

## 4. Steps that differ

| Step | Action | Who |
|---|---|---|
| 2 | Apply the saved boundary plan, only if it is still 0 to add, 1 to change, 0 to destroy; then a plan with `No changes` | Claude, once authorized |
| 3 to 9 | tag, publication, digest, go/no-go, one execution, evidence, audit: as for rc.6, with `v0.8.0-rc.7` | as for rc.6 |

## 5. What is still unproven in AWS

The seven tasks of `lakehouse-full-refresh` (`wal2json` on RDS among them) and the SMART key writer. They passed only in the
simulated contract run, so this execution may still find a defect there.
