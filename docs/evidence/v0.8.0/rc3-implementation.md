# rc.3 implementation package: ADR 0015 D-1 and S-1 (offline)

Offline only (D-97). Nothing was applied, tagged, published or run in AWS. Decision record: ADR 0015
(`docs/adr/0015-tag-on-create-control-tags.md`, PR #70). Cycle record and simulation: PR #71.

## 1. D-1: control tags allow tagging at creation

| Part | Change |
|---|---|
| `modules/iam-guardrails/main.tf` | `DenyControlTagRewrite` leaves the shared denies. New `deploy_tag_control`: one Deny per key of `control_tag_keys`. Each matches when `aws:TagKeys` has the key, `aws:ResourceTag/<key>` is not null, and it differs from `${aws:RequestTag/<key>, 'absent'}`. |
| `modules/iam-guardrails/github.tf` | New managed policy `pdr-github-deploy-tag-control`, attached to the deploy role only. **Apply order:** the shared policy update depends on the new attachment, and so does the deploy inline policy, so the deploy role is never without the control-tag denies. |
| `tests/iam-guardrails.tftest.hcl` | The shared policy has no `DenyControlTagRewrite*`. Four statements, their exact conditions, attachment to deploy, size under 6,144. |
| `rendered-policies.json`, `iam_render.py` | The snapshot carries `deploy_only.tag_control`. `iam_render --check` passes. |
| `iam_eval.py` | Policy variables `${key}` and `${key, 'default'}` in condition values. A missing value without a default matches nothing, which agrees with the simulator (7c). A multi-valued key raises. |
| `iam_matrix.py` | Creating calls of IAM, Logs, Secrets Manager, RDS, ECS and SNS (measured), and of Step Functions, ECR, Lambda, Scheduler and ELB (modelled, conservatively), carry `aws:ResourceTag/*` equal to the request tags (`ctx_create_tagged`). EC2 and S3 keep the measured context without them. New rows mirror the simulation. |
| Mutations (`iam_mutations.py`) | `adr0015-old-shared-deny-restored`, `-deny-any-tagged-resource`, `-variable-without-default`, `-attached-to-another-role`: all detected. The existing `g2-lifecycle-not-a-control-tag` is still detected. |

The applied shared policy shrinks: 5,200 characters with the placeholder account in the snapshot
(the applied one was 5,770). The new policy is 2,531.

## 2. S-1: effective evidence retention, status from the observation

| Part | Change |
|---|---|
| `campaign.py` `stage_destroy` | An **empty** evidence bucket is not kept (nothing to keep), so a deploy that failed early can end `audited-clean`, the case measured in cycle 1. A **non-empty** bucket that is not verified against the exported sums is kept for real: it leaves the Terraform state (`terraform state rm` of its addresses) before `terraform destroy`. If that fails, terraform destroy is skipped, and the tag-scoped sweep removes everything else and keeps the bucket. |
| `destroy_result` | The result follows the audit: **destroyed completely** → `audited-clean`. **Evidence retained** (a kept bucket observed present) → `destroyed`, lease released as `retained`. **Cleanup incomplete** (residual, listing error, failure) → `destroyed`. |
| `cleanup.py` (tool) | The same rules in `cleanup.yml` execute: an empty bucket is not kept, and a kept bucket leaves the state before terraform destroy (`C.terraform_retain_evidence`). **Verify never writes `audited-clean` while an evidence bucket exists** (D-97). Before, A-67 allowed it. Result recorded as above. |
| `pdr_lifecycle/cleanup.py` | `bucket_is_empty`, `bucket_exists` (only "not found" means gone), `evidence_addresses` and `terraform_retain_evidence`. `assess` accepts an evidence bucket that is absent from the state (it left on purpose). It still passes the ownership, account, region and name checks. |
| Collector | `cleanup.evidence_bucket` takes the retention decision when there is no verified export. Measured, not filled in. The EEF profile is unchanged. |
| Tests | Empty bucket (cycle 1 case); failed, partial (`cancelled`, `skipped`) and checksum-mismatch exports retained; state-removal failure; `destroy_result` table; cleanup closes a retained bucket outside the state with `delete-verified`, never `audited-clean` before. Existing expectations that depended on keeping an **empty** bucket were updated, with the reason in each test. |
| Mutations (`lease_mutations.py`) | `s1-empty-evidence-bucket-kept`, `s1-kept-bucket-stays-in-the-state`, `s1-status-from-the-intention`, `s1-cleanup-audited-clean-with-evidence`, `s1-cleanup-refuses-evidence-outside-the-state`, `s1-cleanup-empty-evidence-bucket-kept`: all detected. `campaign-clean-despite-kept-evidence` was re-anchored to the new code and is detected. |

### Scenarios required by D-97

| Scenario | Result |
|---|---|
| Export succeeded, integrity confirmed | bucket removed, `audited-clean` (existing test) |
| Export failed, empty bucket | bucket removed, `audited-clean`, no state change (new) |
| Export failed, evidence present | kept for real, `destroyed`, audit agrees (new) |
| Partial export | `cancelled` and `skipped`: kept (new) |
| Checksum verification failed | kept (new) |
| Interruption during the export | export result `cancelled`: kept (new) |
| Later recovery of the evidence | the bucket stays, out of the state, until `cleanup.yml` (new test 06b) |
| Final destruction after confirmed preservation | `cleanup.yml evidence=delete-verified` → removed, `audited-clean` (new test 06b) |

**Cost bound.** Objects expire after 7 days and noncurrent versions after 1 day (ADR 0008, s3
module). An empty bucket costs nothing. A deployment that is not `audited-clean` blocks the next
deploy, which forces the closing step. The watchdog never touches buckets.

**Closing after a failed export.** Within the 7 days, retrieve the evidence, then either run
`cleanup.yml` with `delete-verified` and a matching sums artifact, or run `keep` after the expiry,
when the empty bucket is then removed.

## 3. Targeted review (creation, tagging, export, destruction)

| Area | Finding | Action |
|---|---|---|
| Tagging at creation, all services in the campaign root | covered by D-1 and the matrix context | done |
| `iam:CreateRole` without control tags (0.8-65) | allowed. Today the provider's default tags add them | not in rc.3. A new Deny on creation would be a new failure mode in C1; proposed for after C1 |
| ELB `AddTags`, Lambda, Scheduler | not in the C1 profile. Modelled as tag-on-create | no change |
| Export after a failed deploy | refused (no lease window), by design. The deploy artifacts keep what exists | no change |
| Cleanup's own terraform destroy | **same S-1 defect** (`force_destroy` deleted a "kept" bucket) | fixed (section 2) |
| `assess` with a retained bucket outside the state | **would have refused the closing cleanup** | fixed (section 2) |
| Watchdog | acts on tasks, RDS, NAT, endpoints, load balancers and addresses only, never buckets | no change |

## 4. Contracts checked together before the pin

| Contract | Status |
|---|---|
| Terraform ↔ IAM | `terraform test` 27 passed. `iam_render --check` passes. Matrix 17 tests OK. 4 new IAM mutations plus 1 existing, all detected. |
| IAM ↔ AWS semantics | read-only simulation 34/34 (PR #71). Limit: the next C1 deploy is the proof. |
| Controller ↔ cleanup library | the same retention rules and address pattern (`C.evidence_addresses`). Campaign 61 tests and cleanup 38 tests OK. |
| Controller ↔ registry ↔ deploy guard | statuses unchanged (`active`, `destroyed`, `audited-clean`). `destroyed` blocks the next deploy. |
| Controller ↔ audit and reconcile | with a retained bucket, audit and destroy agree (`consistent`). Reconcile keeps the recovery path. |
| Controller ↔ collector ↔ EEF | `cleanup.evidence_bucket` filled from the record. Profile and indicator definitions unchanged. |
| Workflows | `campaign.yml` and `cleanup.yml` inputs unchanged. Templates unchanged. |
| Lease | outcome `retained` is informational. No reader interprets it. |

## 5. Candidate records in this package

- `release-gates.json`:
  - **rc.3** `proposed` and unpinned, with the required tests of rc.2 and a cap of **USD 2.98**,
    cumulative.
  - **rc.2** `retired`, with **USD 0.01 recorded**: the conservative maximum while billing is
    unavailable. Cycle 1 used 0.052 h of resources without an hourly list price (estimate), the
    same rule as rc.1. The controller's USD 1.08 is a floor of its execution formula, not a cost.
    Recording it would leave rc.3 USD 1.91, below the USD 2.47–2.49 projection. **The owner
    confirms this record in the operational package.**
- `tools/release/requirements.json`: the rc.3 entry, the same tests as rc.2.
- Candidate, pre-pin and gate tests: 65 OK. Campaign and templates: 102 OK. The pre-pin check
  itself is online and runs on X3.

## 6. Not done here (operational package, owner's authorization)

Guardrails plan and apply (expected: 1 policy and 1 attachment created, 1 shared policy and the
deploy inline policy order only); rc.3 candidate records (pin, tag, publication, O-3); C1.
