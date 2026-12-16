# v0.8.0-rc.4: guardrails apply and candidate authorization at X4' (D-99)

Recorded 2026-12-15/16. Sanitized facts only. The plan, its JSON, the apply and post-apply logs and the
simulation output stay outside the repository in an owner-only folder. No account ID, ARN, endpoint,
bucket name or credential appears below. Equivalence stays **NOT SHOWN EQUIVALENT**.

## 1. Identity

- **X4** = `6278f15c5530`, the merge commit of #80. `ci.yml` run 49667717043: six jobs green.
- **X4'** = `505032b25527`, the merge commit of #81 (0.8-73). The owner chose it to replace X4 as the code identity (D-99 extension).
- Delta X4 → X4' (`git diff --stat`):
  - `tools/lifecycle/campaign.py`, `tests/test_campaign.py`, `tools/checks/iam_matrix.py`, `tools/checks/lease_mutations.py`;
  - `tools/checks/required/audit-roles.json`, the backlog and the rc.4 implementation record.
  - **No change** to `infra/`, `lifecycle/` (the watchdog package) or `.github/`.
- #81's CI: six jobs green.
- rc.1, rc.2 and rc.3 stay `retired`. Their commits, tags, digests, attestations and evidence are unchanged.

## 2. Guardrails plan and apply (from X4; measured)

| Step | Result |
|---|---|
| Working directory | the owner-only guardrails folder, synchronized to `git archive` of X4 (`infra/terraform`, `lifecycle`) and compared file by file. Same backend, Terraform 1.17.3 and variable values as the D-98 plan |
| Plan `p6278f15.tfplan` | **0 to add, 3 to change, 0 to destroy**. SHA-256 `4562d383554e986acd6e29afe78a2d37761c775f3c7833fae558cde48851fec3` |
| Content | deploy and cleanup inline policies: one statement added to each (`ValidateStateMachines`, `states:ValidateStateMachineDefinition`, `Resource "*"`, `aws:RequestedRegion` = the campaign region) and none removed. Watchdog Lambda: `source_code_hash` only (and `last_modified`) |
| Before the apply | plan SHA-256 checked, `main` still X4. The Lambda archive's base64 SHA-256 equalled the planned hash. Schedule `DISABLED`, environment only `PDR_REGISTRY_URI` |
| Apply (23:12:17 to 23:12:33 UTC, 16 s) | **`Apply complete! Resources: 0 added, 3 changed, 0 destroyed.`** No `-target` |
| Post-apply plan | **`No changes`** |
| Plan at X4' (read only) | **`No changes`**. The working directory equals the X4' archive, so there was no second apply |
| Watchdog after | `DISABLED`, environment only `PDR_REGISTRY_URI` (dry run), code SHA-256 equal to the X4 archive. **Not activated** |

OIDC, trust policies, permissions boundaries, permanent policies, regional restrictions and ownership protections were not in the plan.

## 3. Authenticated IAM simulation (read only, X4 code, applied policies)

- `iam_simulate.py`: **447 rows, 0 mismatches**. The new rows: `ValidateStateMachineDefinition` allowed for deploy and cleanup.
- Scope check (`simulate-principal-policy`):

  | Role | Campaign region | Another region |
  |---|---|---|
  | deploy, cleanup | allowed | explicit deny |
  | audit, run, publish | implicit deny | explicit deny |

- At X4', the only IAM-relevant change is one read by the audit role, `iam:ListRoles`, already granted by `ReadOnly`. The simulation gives allowed, so it was not repeated in full.

## 4. Lifecycle, pre-pin and contracts

| Check | X4 | X4' |
|---|---|---|
| `lifecycle.yml` success / failure / cancel / timeout | 49673236005 / 49673249006 / 49673262708 / 49673275708 | 49682352375 / 49682357092 / 49682361788 / 49682365941 |
| Expected ends (success; the other three failed or cancelled by design), `verify` success on all | yes | yes |
| `prepin.py --version v0.8.0-rc.4` | **may be pinned**, 18 of 18 | **may be pinned**, 18 of 18 |

- The four scenarios on X4' ran in parallel, one concurrency group per scenario.
- Contracts:
  - 0.8-66: the matrix (479 rows, 0 mismatches) and the simulation.
  - 0.8-70 and 0.8-73: tests and mutations in CI.
  - Fail-closed, with each state case:

    | State case | Outcome |
    |---|---|
    | Unreadable, corrupt or another version | refused |
    | A role left in the state | residual |
    | Missing or inconsistent state with a live role | the independent audit fails, and the reconcile demotes the entry |
    | IAM listing fails | listing error, unclean |

## 5. Independent cleanup: limitation and control (D-99 item 3)

- `cleanup.yml` alone still identifies campaign roles from the **state** (0.8-70). It has no audit-role job.
- **Control:** a recovery through `cleanup.yml` is complete only after an **independent read-only audit that reads IAM directly**. It runs the same code (`teardown.audit` and `campaign_roles`) under the owner's read-only profile, as in the R2 recovery. `audited-clean` is not accepted as final if roles remain or the inventory reports a listing error.
- The existing flow can guarantee it, so there is no blocker before go/no-go.

## 6. Delta between X4' and this pull request (ADR 0011, records only)

| Path | Change |
|---|---|
| `release-gates.json` | v0.8.0-rc.4 `proposed` → `authorized`, `commit` null → X4', decision text |
| `docs/05-approvals.md` | D-99 appended, with the X4' extension |
| `infra/github/templates/approved-campaign.json`, `approved-publish.json` | candidate rc.3 → rc.4 at X4'. Templates unchanged (same SHA-256), so the active copies are unchanged. rc.3 moved to `history` |
| `docs/04-release-plan.md` | 0.8-74 marked as a blocker of cycle 2; 0.8-75 (CI/CD optimization priority) |
| this record, status, handoff, work log | narrative |

## 7. Finance

| Item | USD | Class |
|---|---|---|
| Global budget / protected reserve / C1 cumulative | 50 / 15 / 3 | limits, unchanged |
| rc.1 / rc.2 / rc.3 | 0.01 / 0.01 / 0.25 | provisional estimates, recorded. The owner confirmed rc.3 (D-99) |
| Balance and rc.4 cap | 2.73 | provisional |
| C1 projection, two executions (6 h) | 2.48 | estimate with 30 % contingency. Cycle 1 (3 h) about 1.24 |
| Cost guard | stops at 90 % of USD 3 at USD 0.413/h, so at 6.54 h of one execution | code, computed |
| Billed | AWS Budgets USD 0.00 actual, month to date (billing delay) | pending |
| Guardrails apply | about 0 | estimate (IAM, Lambda code) |

0.8-74 (the second-execution gate is not cumulative) **blocks cycle 2**.

## 8. EEF 1.0.0 and CI time (input to 0.8-75)

| Item | Value | Class |
|---|---|---|
| Defects found in the D-99 validation | 1 (0.8-73), fixed by #81; 1 for cycle 2 (0.8-74) | measured |
| Revalidation after X4' | about 20 min wall clock from the merge of #81 to the pre-pin. X4' CI on `main` (run 49682305895): 00:19:44 to 00:39:36Z, the critical path. 4 lifecycle scenarios in parallel: 1.1 to 4.4 min each, all done by 00:24:29Z. Read-only guardrails plan; pre-pin | measured |
| Required CI on a pull request or `main` (six jobs) | about 20 to 30 min a run (#80: two runs, the first cancelled by a branch update; #81: one run; X4 and X4' on `main`) | measured, wall clock |
| Human interventions | merges of #80 and #81, D-99, its X4' extension, AWS session renewal | measured |
| Rework | X4 → X4' revalidation (lifecycle, pre-pin, CI); one failed local filter on the simulation output, not repeated | measured |
| Campaign results | after C1 cycle 1 of rc.4 | not yet available |

## 9. Tag and admission (2026-12-16)

- The tag `v0.8.0-rc.4` → X4' `505032b` was pushed after the `main` CI on the records merge (`c1a18f2`, run 49688869068, six jobs green).
- `candidate.py --from-tag --campaign C1-smoke`: 17 of 18 passed. **One failure:** the D-99 row ended in `| Owner | date |`, not the required `| Approved by <name>, <date> |` (records defect, #82). Fixed in the row; the decision itself is unchanged.
- With the fix, the candidate is **admitted** (local check). The tag stays valid: ADR 0011 puts the authorization in a later commit.
- Rework: one records pull request.
