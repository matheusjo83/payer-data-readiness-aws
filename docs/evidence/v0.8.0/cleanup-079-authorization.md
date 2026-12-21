# Authorization package: cleanup role (0.8-77) and the retained evidence bucket (0.8-79)

Prepared 2026-12-21, offline, by the owner's instruction after #99, #100 and #101 were merged (D-100). **Nothing here has
been executed.** No AWS operation, rc.5, cycle 2, C2 or C3 without the owner's authorization. NOT SHOWN EQUIVALENT
unchanged. Labels: measured (repository, CI, records), estimate, hypothesis.

## 0. Summary

| # | Step | Who, where | AWS effect | Estimated cost |
|---|---|---|---|---|
| 1 | Minimal change of the cleanup role: guardrails plan, then apply of the saved plan | agent, owner's session, owner-only guardrails folder (as for D-99) | one inline policy gains one statement | about USD 0.00 |
| 2 | Authenticated policy validation | agent, owner's session, read only | none | USD 0.00 (IAM simulation is free) |
| 3 | Safe removal of the retained bucket: `cleanup.yml` plan, then execute with `evidence=delete-verified` | agent dispatches; owner approves the `aws-campaign-cleanup` environment | one bucket (39 object versions, about 0.27 MB) deleted after verification | under USD 0.01 |
| 4 | Independent audit | agent, owner's session, read only, outside the workflow | none | under USD 0.01 |
| 5 | Registry `audited-clean` | written by the cleanup verify only on a clean audit with no evidence left; confirmed by step 4 | one registry object | included in 3 |

**Total: under USD 0.01 gross (estimate).** It is operational project spend, not C1. Booked as USD 0.01, a ceiling.

**Timing (hypothesis, from S3 lifecycle rules):** the bucket's objects expire after 7 days. They were written during the
rc.4 run, 2026-12-16 22:09Z to 22:31Z, and S3 rounds to the next midnight UTC. So the current versions turn into delete
markers from **2026-12-23 21:00 BRT (2026-12-24 00:00 UTC)**. The noncurrent versions go one day later, from
**2026-12-24 21:00 BRT (2026-12-25 00:00 UTC)**. Lifecycle actions may run late, never early.
- **Preferred:** step 3 finishes before **2026-12-23 21:00 BRT**, while the bucket is exactly as exported.
- **Hard stop:** not after **2026-12-24 21:00 BRT**. After that the versions it verifies may be gone, so delete-verified
  would retain the bucket or find only delete markers. That case needs a new plan, not a retry.

## 1. Cleanup role: minimal change (0.8-77)

**Baseline (measured, offline).**
- The guardrails were last applied from X4 `6278f15` (D-99); the post-apply plan at X4' was `No changes`.
- From X4 to `main` (`14a4c0d`), the guardrails root and all modules changed only in `modules/iam-guardrails`:
  `main.tf`, `rendered-policies.json` and the test.
- `lifecycle/` is unchanged, so the watchdog Lambda's code hash should not change.
- `infra/terraform`, `lifecycle`, `tools/lifecycle` and `cleanup.yml` are identical between the merge of #99 (`7c168b8`)
  and `main`.

**The change (from the rendered snapshot).** One statement added to the cleanup role's inline policy, none removed:

```json
{"Sid": "EvidenceVersionReads", "Effect": "Allow", "Action": ["s3:GetObjectVersion"],
 "Resource": ["arn:aws:s3:::pdr-{local,smoke,standard,benchmark,ha}-*-ev-*/evidence/*"]}
```

The snapshot lists the five resources separately; the braces above only shorten them. Offline checks:
- terraform tests 28/28, including `rc5_evidence_version_reads`;
- 4 IAM mutations detected;
- IAM matrix 485 rows, 0 mismatches;
- `check.sh` exit 0 (CI of #99, 7/7).

**Procedure.**
1. In the owner-only guardrails folder, synchronize to `git archive` of the pinned commit and compare file by file.
   - Pin: `main` at execution, required to equal `7c168b8` in `infra/terraform` and `lifecycle`.
   - Same backend, Terraform 1.17.3 and variable values as the D-99 plan.
2. `terraform plan -out`, with the plan's SHA-256 recorded.
3. Check the saved plan's SHA-256 and that `main` has not moved.
4. Apply the saved plan, with no `-target`.
5. Run a post-apply plan.

**Expected:** **0 to add, 1 to change, 0 to destroy.** The one change is the cleanup role's inline policy, adding
`EvidenceVersionReads`. Post-apply: `No changes`. Watchdog `DISABLED`, environment unchanged, code hash unchanged.

**Stop if any of these happens:**
- the plan differs from 0/1/0;
- a change touches anything but that statement (OIDC, trust, boundaries, permanent policies, other roles, the Lambda);
- the SHA-256 differs;
- `main` moved in the paths above;
- the post-apply plan is not `No changes`.

There is no automatic rollback. Reverting the statement would be another IAM apply, under its own authorization.

## 2. Authenticated policy validation (read only)

- `tools/checks/iam_simulate.py` against the applied policies. **Expected: 0 mismatches.** The matrix has 485 rows: the 454
  asserted ones are simulated, and the 31 `not-required` rows are not. Corrected after execution: the first version said 485.
- Targeted `simulate-principal-policy` for `s3:GetObjectVersion`, without naming the bucket in any record:

  | Role | Object under `evidence/` of the retained bucket | Object outside `evidence/` | State bucket object |
  |---|---|---|---|
  | cleanup | **allowed** | implicit deny | implicit deny |
  | deploy, run, audit, publish | implicit deny | implicit deny | implicit deny |

- **Stop** on any mismatch: no step 3. The statement stays applied and the owner decides.

## 3. Safe removal of the retained bucket (0.8-79)

The deployment is `smoke-12162214-c469`, registry `destroyed`, and its evidence bucket is retained by design (S-1).

The reference is the rc.4 campaign run 49917263176. Its `campaign-evidence` artifact exists (measured 2026-12-21; expires
2027-03-16), and the bucket is byte-identical to it and to the owner's sealed copy (rc.4 record).

**Procedure.**
1. `cleanup.yml` `mode=plan`, `evidence=delete-verified`, `evidence_run_id=49917263176`.
   - **Expected:** only the evidence bucket eligible; 0 inconsistencies; registry readable; lease free; no campaign or
     cleanup run in progress.
2. `cleanup.yml` `mode=execute` with the same inputs and the confirmation. The owner approves the environment.
   - **Expected:**
     - `evidence_verification: "verified"` (every version under `evidence/` in `SHA256SUMS` with the same digest);
     - the bucket emptied and deleted;
     - Terraform destroy a no-op or skipped;
     - no failure;
     - verdict `clean`;
     - lease released by the verify.

**Stop if any of these happens:**
- the plan lists anything but the evidence bucket, or any inconsistency;
- the lease is held;
- any evidence verification problem: the code keeps the bucket, and **there is no retry**;
- `AccessDenied` anywhere;
- the hard-stop time has passed.

Never: `evidence=keep` as a fallback in the same authorization, a manual deletion, or a change to the bucket's lifecycle.

## 4. Independent audit (read only, owner's session, outside the workflow)

- The bucket is gone (`head-bucket` gives not found, not an error).
- 0 resources tagged with the deployment.
- The same resource sweep as the rc.4 audit: no RDS, ECS, VPC, NAT gateway, endpoint, EIP, ENI, load balancer, secret
  or state machine of the deployment.
- The registry entry reads `audited-clean`, and the lease is released.
- A guardrails plan gives `No changes`.
- Watchdog `DISABLED`.

**Stop and record** if the audit disagrees with the workflow. The registry is then corrected (`audit-failed`, A-78)
only under a separate authorization.

## 5. Registry `audited-clean`

The cleanup verify writes `audited-clean` only when its own audit is clean and no evidence bucket is left (ADR 0015 S-1,
`tools/lifecycle/cleanup.py`). Step 4 then confirms it independently.

Holding the write until after step 4 would need a code change to the lifecycle; it is not proposed. If step 4 disagrees,
the correction follows the stop in section 4.

## 6. Afterwards, records only (separate approval for `release-gates.json`)

- 0.8-77 and 0.8-79: done, with this package's run IDs; the bucket section of the rc.4 record is closed.
- `release-gates.json`: rc.4 retired, with its USD 0.25 recorded. It is still `authorized` there with 0. Proposed for the
  same approval as the C1 cap (D-100 item 4), not by this package.
- Not in this package: rc.5 pin, tag, image publication (blocked by 0.8-81), cycle 2 (blocked by 0.8-74), C2, C3.

## 7. Authorization requested (one decision, recorded as D-101 when given)

1. Step 1: guardrails plan and apply from the pinned commit, with the expected 0/1/0 and the stops in section 1.
2. Step 2: authenticated simulation, read only.
3. Step 3: `cleanup.yml` plan and execute with `delete-verified` and run 49917263176, and the owner's approval of the
   `aws-campaign-cleanup` environment, before the hard stop.
4. Step 4: the independent audit, read only.
5. Step 5: the registry `audited-clean` as written by the verify and confirmed by step 4.
6. Ceiling: USD 0.01 gross, project operations, outside C1.
