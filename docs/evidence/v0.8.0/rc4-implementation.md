# rc.4 implementation package: preventive review and corrections (offline)

Prepared 2026-12-15 under the owner's rc.4 preparation authorization. Offline only. Nothing was
applied, tagged, published or run in AWS. The AWS reads were read-only: CloudTrail, the live state,
the registry, the leases and AWS Budgets. No Cost Explorer query was made (0.8-05).
Not a functional result. Equivalence stays **NOT SHOWN EQUIVALENT**.

## 1. Reconciled starting state

| Item | Observed (2026-12-15, read-only) |
|---|---|
| Repository | `main` = `origin/main` = `580e423` (#77). No local change. The `c1-session-close` worktree and the scratch worktrees are kept. Dependabot #78 and #79 are open and not touched |
| Tags | `v0.8.0-rc.1`, `rc.2`, `rc.3`. No rc.4 |
| Operational runs since the recovery | none. The last was cleanup execute 49514855560 (clean) |
| R2 recovery | `smoke-12150119-3eff`: registry **`audited-clean`**, lease `released` (outcome `clean`), audit clean |
| Residual resources | none: no non-default VPC, RDS instance, ECS cluster (one `INACTIVE` entry still in the tagging index), state machine, NAT gateway, Elastic IP, load balancer or secret. The only tagged resources are the 11 permanent guardrails resources |
| Watchdog | `DISABLED`. Its environment holds only `PDR_REGISTRY_URI`, so the mode defaults to `dry-run` (`watchdog.py`) |
| RDS-managed secret fix | #75 (`7942f3e`, merge `40c001d`). The cleanup SNS topic probe is #76 (merge `882a2ae`) |

## 2. Preventive review

Sources:
- CloudTrail, read-only (management events): the campaign run 49437070391 (1,674 events in the window) and cleanup executes 49459007598 (836) and 49514855560 (860). The sanitized extracts are kept in the owner's evidence store.
- The provider source at the locked version (`hashicorp/aws` 6.75.0, `internal/service/sfn/state_machine.go`).
- The AWS Service Authorization Reference (Step Functions) and the ECS tagging documentation.
- The AWS CDK `EcsRunTask` construct.
- The code and the IAM matrix.

Classes: **O** observed failure; **C** defect confirmed by inspection of code or contract; **S** checked offline (matrix, simulation, tests); **H** hypothesis.

| # | Area | Finding | Class | Action |
|---|---|---|---|---|
| 1 | Deploy calls (run 49437070391) | `states:ValidateStateMachineDefinition` denied 5 times (implicit deny) | O | fixed (0.8-66) |
| 1 | Deploy calls | `s3:CreateBucket` with tags denied 3 times (`s3:TagResource`), plus `s3:ListTagsForResource` 3 times. The provider fell back to untagged creation and then tagging | O, not blocking | backlog 0.8-71 |
| 1 | Deploy calls | `iam:CreateServiceLinkedRole` for ECS denied explicitly. The role exists (guardrails, ADR 0014), so the deny is by design | O, expected | none |
| 1 | Destroy calls (execute 49459007598) | the cleanup role's `terraform destroy` plan made the same validation call, was denied 5 times and stopped before any deletion. This explains its unexplained exit 1 | O | fixed (0.8-66) |
| 1 | Destroy calls (execute 49514855560) | denials after `terraform destroy` had already deleted the resources: the sweep's second attempt on resources that were gone (no tags left to match). Verdict clean | O, benign | none |
| 2 | Provider 6.75.0 | `CustomizeDiff` validates a known, changed definition in every plan. Reads call `ListStateMachineVersions`, which `states:List*` already covers | C | matrix rows; phase `plan` (deploy and cleanup) |
| 3 | Pre-create validations | no other `CustomizeDiff` API call found in the 125 created types (CloudTrail errors: none besides the above) | S | none |
| 4 | State machine permissions | `states:CreateStateMachine`, `TagResource`, `iam:PassRole` (states) and the reads are in the matrix and allowed. `PublishStateMachineVersion` only with `publish = true` (not set) | S | none |
| 5 | State machine and task execution | the states role carries the documented `ecs:runTask.sync` set (`RunTask` on campaign task definitions in the cluster, `StopTask`, `DescribeTasks`, the managed events rule, `PassRole` to task and execution roles) and the log delivery set | S (by inspection against the AWS and CDK references) | none |
| 5 | Task tags | `PropagateTags: TASK_DEFINITION` without `ecs:TagResource` | H | backlog 0.8-72 (observe; no preventive grant) |
| 6 | PassRole, boundary, trust | `PassCampaignRoles` limited to campaign roles and four services. The boundary allows `rds!*` secrets and campaign data only | S (`terraform test`) | none |
| 7 | RDS initialization and managed secret | the AWS-managed key (no customer key), so no KMS grant is needed. `ReadDatabaseSecret` names the secret's ARN, and the boundary allows `rds!*` | S | none |
| 8 | Seed, PBM, Synthea, dbt, HAPI, SMART | not exercised in AWS. Order and idempotence are covered by the ASL harness and the adapters tests | H (not proven in AWS) | C1 smoke is the proof |
| 9 | Lakehouse and S3 | task roles per family (read, write and delete sets), within the boundary | S | none |
| 10 | Smoke and collection | the run role's calls are code-extracted in the matrix (`StartExecution`, `DescribeExecution`, `GetExecutionHistory`). Not exercised | S | none |
| 11 | Export and retention | S-1 proven in rc.2 and rc.3 (empty bucket not retained). Export after a successful smoke not exercised | S | none |
| 12 | Destruction and audit | the campaign IAM roles were invisible to the audit. After the failed destroy, 10 residuals were reported while the roles stayed | C (code) and O (CloudTrail) | fixed (0.8-70) |
| 12 | Destruction | the sweep does not wait for in-flight RDS deletions. Fallback path only, once 0.8-66 is fixed | O | backlog 0.8-69 |
| 13 | Implicit resources | RDS-managed secrets (#75); `INACTIVE` ECS clusters in the tagging index (the audit treats them as gone); ECS and RDS service-linked roles (permanent) | O | covered |
| 14 | Workflows and identity | no workflow change: `cleanup.yml` and `campaign.yml` are unchanged, so no new activation. ADR 0011 is unchanged | S | none |

Not inferred: the absence of CloudTrail errors proves nothing for stages that did not run (smoke,
benchmark, export with evidence).

## 3. Corrections

| Part | Change |
|---|---|
| `modules/iam-guardrails/main.tf` | `ValidateStateMachines`: `states:ValidateStateMachineDefinition` on `"*"` in the region (`aws:RequestedRegion`). It is added to the **deploy** and **cleanup** roles only. The action has no resource type or condition key (Service Authorization Reference). Deploy inline policy 9,321 characters, below 10,240 |
| `tests/iam-guardrails.tftest.hcl` | the exact statement on both roles; no other GitHub role has it; the cleanup role's least-privilege assertion names it as its only non-removal action |
| `rendered-policies.json` | re-rendered; `iam_render --check` passes |
| `iam_matrix.py` | the provider's `aws_sfn_state_machine` calls are taken from its source: the plan-time validation in a new phase `plan` (deploy and cleanup) and `ListStateMachineVersions`. 478 rows, 0 mismatches. Without the statements the matrix reproduces both observed refusals exactly (negative control test) |
| `iam_mutations.py` | `rc4-validate-any-region`, `-widened`, `-cleanup-any-region`, `-on-audit`: all detected |
| `pdr_lifecycle/cleanup.py` | `aws_iam_role` is read from the state. `roles_left`: a role still in the state is residual, because only `terraform destroy` removes roles. The plan skips roles and leaves them to terraform destroy |
| `tools/lifecycle/cleanup.py` (verify), `campaign.py` (destroy) | roles left in the state join the residual, so a failed destroy is never `audited-clean`. No AWS call and no IAM change |
| Tests | `test_roles_left` (4), cleanup `test_07a` and campaign destroy with roles left (moto), `test_iam_matrix` negative control |
| `lease_mutations.py` | `roles-left-never-found`, `-planned-as-inconsistent`, `-ignored-by-verify`, `-ignored-by-campaign-destroy`: all detected |
| Required-test registers | `rc4-sfn-validation`, `roles-left`. `security_integrity`: 34 registers, 0 problems |

Local verification (impact-based):
- `terraform test` iam-guardrails: 27 passed.
- Unit suite: 889 OK (201 skipped need moto).
- Moto-affected suites: 146 OK (campaign, lifecycle, simulation, cleanup and templates).
- Ruff clean.
- The full suite and the six required checks run in CI.

## 4. Costs (USD; list prices; billing pending)

| Item | rc.1 attempt 1 | rc.2 cycle 1 | rc.3 cycle 1 and recovery |
|---|---|---|---|
| Measured active infrastructure | 0.021 h, before apply (no resource) | 0.052 h (45 resources, no RDS) | about 2.75 h of two `db.t4g.small` (01:20Z to about 04:05Z); then 10 zero-cost network and RDS group residuals until about 10:08Z |
| Estimate from the measured time | about 0.00 | about 0.00 | about 0.21 (instances 0.176, storage 0.02, secrets 0.02) |
| Recorded (provisional) | 0.01 | 0.01 | **0.25** (0.21 with a margin; not the 0.01 rule) |
| Model floor (controller, one execution) | 1.08 | 1.08 | 1.08: a floor of its formula, not spend |
| Billed | AWS Budgets, month to date at 19:49Z: **USD 0.00 actual**, USD 0.272 forecast for the month. The billing delay applies, so this is not a reconciliation (0.8-05) | | |

- **C1 balance:** USD 3 − 0.01 − 0.01 − 0.25 = **USD 2.73**. This is the cap proposed for rc.4. The earlier USD 2.98 is no longer valid.
- **Global:** USD 50 and the USD 15 reserve are unchanged.
- **Projection:** C1 smoke costs **USD 2.48**: 6 infrastructure hours budgeted, 1.91 plus 30 % contingency (`cost/estimate.py`). That is within USD 2.73, with a USD 0.25 margin. The cost guard stops the run at 90 % of the allocation.

## 5. Candidate records in this package

- `release-gates.json`: **rc.3 `retired`**, USD 0.25 recorded (estimate, subject to billing). **rc.4 `proposed`** and unpinned, with the same required tests and a cap of **USD 2.73**, cumulative. The owner confirms the rc.3 record in the operational package.
- `tools/release/requirements.json`: the rc.4 entry, with the rc.3 tests.
- Tests: a stale test checked the cumulative cap of the retired rc.2 against rc.3's record. It now applies only to a candidate that is not retired. The pre-pin fixture is frozen at the rc.2 view. A new test fixes the rc.4 cap to the balance.

## 6. Not done here (operational package, owner's authorization)

- The guardrails plan and apply from X4. Expected: **0 to add, 3 to change, 0 to destroy**:
  - the deploy and cleanup inline policies;
  - a **code-only** update of the watchdog Lambda, which packages `lifecycle/`, where `pdr_lifecycle/cleanup.py` changed. Its configuration, `DISABLED` schedule and dry-run mode are unchanged, as at D-98.

  Any other change stops the run.
- The authenticated IAM simulation of the new rows, the lifecycle scenarios and the pre-pin check on X4.
- The rc.4 authorization records, tag, publication, provenance verification, digest record, O-3, go/no-go and C1.

## 7. Addendum: D-99 validation findings (2026-12-15)

The D-99 validation at X4 (`6278f15`) asked whether the audit can declare `audited-clean` while campaign IAM roles remain, **including** when the state fails or is inconsistent:

| Case | At X4 | After this addendum |
|---|---|---|
| State unreadable, corrupt or another version | the destroy or verify fails (fail-closed) | unchanged |
| A role left in the state | residual (0.8-70) | unchanged |
| **State missing, stale or inconsistent, with a live role** | **not seen**: the inventory lists no IAM | the independent audit lists the roles from IAM itself and fails, and the reconcile demotes `audited-clean` (0.8-73) |
| IAM listing refused or failing | — | listing error, audit unclean (fail-closed) |

The fix lives in `tools/lifecycle/campaign.py`. It needs no change to IAM (the audit role's `ReadOnly` already has `iam:ListRoles`; authenticated simulation: allowed), to any workflow, or to `lifecycle/`, the watchdog package, so the guardrails apply at X4 stays valid.

**Limit:** `cleanup.yml` has no audit-role job; its verify reads the roles from the state (0.8-70). The campaign's independent audit is the backstop for the campaign path.

Checks:
- 1 IAM matrix row (479 rows, 0 mismatches);
- 2 tests (one moto);
- 3 lease mutations, all detected;
- register `audit-roles`;
- campaign suite 64 OK and lifecycle suites 29 OK.

**Cost guard (D-99 item 5, confirmed by code inspection and computed with the code):**
- The guard compares the projected spend with 90 % of the **campaign allocation** (USD 3, so USD 2.70), not with the candidate cap (USD 2.73, whose 90 % would be USD 2.457).
- It projects from the start of the current execution, at USD 0.413 an hour: the USD 2.48 estimate is for the **two** planned executions, 6 h.
- Cycle 1 (3 h budgeted) projects USD 1.24, and the guard would trip only at 6.54 h, after the window.
- The candidate cap is enforced at admission: estimate USD 2.48 ≤ cap USD 2.73.

**Conclusion:** no premature stop, and no conflict for cycle 1. No limit or threshold changed. **0.8-74:** the second-execution gate is not cumulative across candidates; to fix before any cycle 2 authorization.
