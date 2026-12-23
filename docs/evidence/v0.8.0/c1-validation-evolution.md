# C1 rc.1 to rc.5: rework, cost and how the validation contract evolved

Recorded 2026-12-22 as source material for the project's articles. Times are measured from Git and GitHub Actions; costs are
labelled. The original records are not changed. The full history, to rc.7: [seven attempts](c1-seven-attempts.md).

## 1. What each attempt cost and what it taught

| Candidate | Stopped at | Class of defect | Recorded cost (USD, estimate) | What the validation gained |
|---|---|---|---|---|
| rc.1 | before the apply | configuration rule between two tools | 0.01 | the provider's own validation in the checks |
| rc.2 | apply, 45 resources created | IAM: how a service evaluates tags at creation | 0.01 | creation context in the IAM matrix |
| rc.3 | apply, 125 of 130 | IAM: a call the provider makes by itself | 0.25 | the provider's calls in the matrix |
| rc.4 | first task | container: read-only root | 0.25 | image tests on a read-only root |
| rc.5 | third task | integration: inputs never delivered | 0.16 | the contract rendered from Terraform, run with nothing added |

Total booked USD 0.68, estimates. Billing is reconciled apart, in `cost/campaign-ledger.json` (`billed` and `estimated`).

## 2. rc.5: a known gap that the local validation did not detect

- The gap was in the backlog (0.8-24) before rc.1, classified "not blocking for a smoke". Nobody had tested that judgement.
- The local run that should have found it (R-1) was given the missing inputs and the missing variable by hand. It passed 10 of
  10 steps, and that result was used as evidence in the go/no-go.
- The AWS run found it in 26 minutes, for about USD 0.16. The static check written afterwards finds it in 4 seconds.
- The run recorded **57 of 58** required EEF indicators. The missing one is `smart.key_writer`. The count measures how much
  was recorded, not success: `quality.functional` counts as recorded with the value `false`.

## 3. What the new validation found that AWS had not reached

The key bundle (0.8-91) and the evidence pattern (0.8-92) sat behind the failure of rc.5. Fixing only `synthea` would have led
at least one more candidate to fail, at the last step of the workload. `wal2json` on RDS (0.8-93) was a question
that one read-only query answered: not affected at the current default version.

## 4. Effort

| Item | Value | Class |
|---|---|---|
| Campaign, dispatch to end of teardown | about 26 min | measured |
| Record of the failure after the dispatch | 17:19 to 17:47 (Brasília) | measured |
| Retirement, corrections, review and contract run | 17:52 to 18:26 (Brasília), one session with Claude Code | measured, wall clock |
| Contract run, whole workload | 3 min 14 s | measured |
| Contract run, negative cases | under 1 min | measured |
| AWS cost of the correction | USD 0.00 | measured: two read-only calls, no resource |
| Owner's time | not recorded | not available |

## 5. Lessons

1. A local run is evidence only for what it takes from the deployed configuration. Anything supplied by hand must be listed as a
   substitution, and a requirement must never be one.
2. "Not blocking" is a hypothesis about a chain. It needs a test, like any other.
3. A step that has never run hides the defects of the steps behind it. The review has to reach the end of the chain.
4. Coverage of evidence and success of the experiment are different numbers and must be reported apart.
