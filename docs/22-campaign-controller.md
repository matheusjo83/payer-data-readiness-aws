# 22. Campaign controller (`tools/lifecycle/campaign.py`)

Status: **implemented offline (D-80, 2026-12-11); never run against AWS.** The workflow that
calls it, `infra/github/templates/campaign.yml`, cannot run (D-38). The controller is C1 gate 7
of [document 19, section 8](19-cleanup-workflow-design.md) (the campaign side
of the lease).

Decisions (owner, 2026-12-11):
- **A-77 approved**;
- **A-78 approved with conditions**;
- **A-79 approved**;
- **A-80 deferred to before C2**.

The code implements A-77, A-78 and the second-execution gate (section 8). AWS spend: USD 0.00.

Figures are labelled measured (tests in this repository), estimate (cost model) or hypothesis.

## 1. Stages and roles

| Stage (job) | Role | What it does | Writes in AWS |
|---|---|---|---|
| preflight | none (account ID secret only) | controller spec, lease coverage of the run jobs, estimate within allocation, release gate, account and region | nothing |
| deploy | `pdr-github-deploy` | <ul><li>identity; images pinned by digest; unique deployment ID</li><li>a read-only registry check first, refused while another deployment is active or an earlier one is not audited clean (A-78)</li><li>**lease acquired** (create with `If-None-Match`)</li><li>registry entry (conditional write)</li><li>campaign record and variables</li><li>`terraform plan`, plan checked, `terraform apply` of that saved plan under the heartbeat</li><li>**lease renewed and its window handed to the run jobs** (A-77)</li></ul> | lease, registry, `campaigns/<id>.*`, the campaign's resources |
| smoke | `pdr-github-run` | registry entry active and unexpired; the workload's state machines exist; **inside the lease window** (A-77), each execution started and waited for, under the cost guard; on cancellation or deadline its executions are stopped | Step Functions executions (and the ECS tasks they start) |
| benchmark | `pdr-github-run` | nothing for C1; refused for any campaign with benchmark work until A-80 and R4 | nothing |
| export | `pdr-github-run` | **inside the lease window** (A-77, checked first and before every upload): stage records packaged and sanitized, uploaded to the evidence bucket, downloaded again and verified outside AWS | evidence objects |
| destroy | `pdr-github-cleanup` | **lease adopted** with the owner ID of the campaign record; Terraform lock present means stop (never `force-unlock`); work stopped; `terraform destroy` under the heartbeat; the tag-scoped sweep with the emergency cleanup's executor (intent write before each deletion); asynchronous deletions waited for; registry status; **lease released** | deletions, registry status, lease |
| audit | `pdr-github-audit` | independent residual check by tag; registry status `audited-clean` and lease `released` must agree with it | nothing |
| reconcile | `pdr-github-cleanup` | only when the audit job did not succeed (A-78): an `audited-clean` registry entry becomes `audit-failed`, with the transition in its history | registry status |
| report | none | the final record from every stage record: clean only when destroy and audit both succeeded, the audit agrees, and nothing was demoted; the execution's infrastructure hours and cost estimate | nothing |

Every stage writes its record (`<stage>.json`) whatever the outcome: `success`, `failure`,
`refused` (a guard said no before anything changed), `recovery` (the deployment needs the
emergency cleanup) or `cancelled`.

## 2. Requirements of D-80 and where they are met

| Requirement | Where | Test (`tests/test_campaign.py`) |
|---|---|---|
| Preflight, gates, budget | `stage_preflight`, `campaign_costs`, `stage_deploy` guards | `test_benchmark_campaigns_are_refused_without_a80`, `test_c1_costs_from_the_model` |
| Unique deployment ID | `new_deployment_id`: profile, UTC minute, random suffix; the lease create and the registry refuse a collision | `test_deployment_id_fits_every_constraint` |
| Registry before resources | `register` (conditional write) | `test_deploy_registers_leases_and_applies_the_checked_plan`, `test_deploy_refuses_while_another_deployment_is_active` |
| Lease before mutations; ownership checked | `lease.acquire` first; `lease.ensure` before plan; `lease.intent` before apply and destroy; the executor's intent before every deletion | `test_lease_lost_before_apply_means_no_apply`, `test_destroy_never_fights_another_holder` |
| Heartbeat and renewal | `supervised()` with `Heartbeat` during apply and destroy | `test_lease_loss_during_apply_interrupts_terraform` |
| Plan, controlled apply | `check_plan`: creations only, no forbidden type, tags and names of this deployment; apply of the saved plan only | `test_plan_check_accepts_only_creations_of_this_deployment`, `test_a_plan_that_deletes_is_never_applied` |
| Smoke and functional tests | `stage_smoke` (workload: A-79) | `test_smoke_refuses_...`, `test_smoke_cancelled_stops_its_execution` |
| Evidence export | `stage_export` | covered by the lifecycle simulation; the AWS variant is not tested end to end (section 6) |
| Destroy, audit | `stage_destroy`, `wait_gone`, `stage_audit` | `test_destroy_removes_everything_and_releases_the_lease`, `test_failed_export_keeps_the_evidence_bucket_and_the_deployment_unclean` |
| Logical release | `lease.release` (a conditional overwrite) after the registry status | same |
| Cost reconciliation | the report states it as pending: the billed cost comes from Cost Explorer (0.8-05) after the campaign | `test_report_is_clean_only_when_destroy_and_audit_agree` |
| Cancellation, timeout | signal handlers set `CANCEL`; internal deadline = job timeout − 10 min; `supervise()` interrupts | `test_cancellation_during_apply`, `test_deadline_and_cancellation_interrupt` |
| Runner lost | no code can run: the registry expiry, the lease's expiry with the run's terminal state, the watchdog and `cleanup.yml` remain (section 4) | — |
| Connectivity and authentication loss | `LeaseUnavailable` stops new steps; authentication errors become `recovery` with their code | lease tests (`tests/test_lease.py`) |
| Ownership loss | heartbeat → SIGINT, SIGTERM after 60 s, SIGKILL after 30 s more; operations potentially started recorded; state and evidence kept; never clean; `recovery` | `test_lease_loss_during_apply_interrupts_terraform`, `test_escalates_when_sigint_is_ignored` |
| Partial deploy, partial destroy | a failed or interrupted apply leaves the lease held for destroy; a residual destroy releases the lease with outcome `residual` and leaves the registry at `destroyed` | `test_a_failed_apply_goes_to_recovery_with_the_lease_held` |
| Asynchronous operations | `potentially_started` from Terraform's progress; `wait_gone` waits up to 15 min for `deleting` resources; still deleting means residual | `test_progress_parser` |
| Export and audit failure | evidence bucket kept, registry `destroyed`, report unclean | `test_failed_export_...`, `test_report_...` |
| Financial limits | `cost_guard`: projected spend at 90 % of the allocation stops new work (an estimate; an AWS budget alert is not a hard cap) | `test_cost_guard_stops_before_the_allocation` |
| No automatic `force-unlock` | destroy stops on a lock | `test_destroy_never_force_unlocks` |
| Not only `if: always()` | section 4 | — |

**Mutation run:** 15 mutations of the controller and the supervisor were added to
`tools/checks/lease_mutations.py`. All 43 mutations are detected (measured 2026-12-11, local, with
moto).

## 3. Lease across jobs (A-77, approved)

**Problem.** The run role (smoke, benchmark, export) can neither read nor write leases. A-80,
which would grant that, is deferred to before C2. The jobs run on different runners, so no
process lives from deploy to destroy.

**Approved design (a): one campaign lease from the first mutation to the release.**

| Step | Who | What |
|---|---|---|
| Acquisition | deploy | a read-only registry check first, so a refused deploy leaves no lease behind (a lease can never be deleted, W4); then create with `If-None-Match: *`; `owner_id` and `generation` recorded in `campaigns/<id>.campaign.json` |
| Heartbeat | deploy, destroy | every 300 s during `terraform apply` and `destroy`; a lost lease interrupts Terraform |
| Validation before mutating | deploy, destroy | an intent write (`If-Match`) with at least 300 s of validity before apply, destroy and every deletion |
| Handoff to the run jobs | deploy | the last renewal sets the TTL to 8,700 s (7,200 s before B2, D-89). The deploy job's output `lease_valid_until` is the expiry minus the 600 s safety margin |
| Validation in the run jobs | smoke, export | before every `StartExecution`, before the export and before every upload: inside the window, with at least 300 s left. The run role reads no lease, so it checks the window it inherited. Missing, invalid, past or too short means **refused**: nothing starts |
| Handoff to destroy | destroy | **adoption, not acquisition:** the object must still name the recorded owner ID and generation, with status `held`; the generation does not change. A lease taken over refuses the adoption, and the destroy stops in `recovery` |
| Release | destroy | a conditional overwrite with `status = released` and the outcome (`clean` or `residual`) |
| Cancellation | any job | a cancelled or failed job keeps the lease held. destroy and audit run whatever happened before; without them, section 4 applies |
| Mutual exclusion | cleanup, watchdog, break-glass | none can take a held lease before its expiry; after it, only with the proof that the campaign run has ended (its terminal state, or the registry expiry plus 900 s) |

| Parameter | Value | Why |
|---|---|---|
| TTL | 8,700 s | the smoke (55 min since B2, D-89; 30 min before) and export (55 min) job timeouts plus 35 min of queueing |
| Safety | 600 s | the local deadline, and the handed-over window, end 10 min before the expiry the others see |
| Heartbeat | 300 s | during apply and destroy |
| Minimum validity at an intent or a run-job step | 300 s | no call starts with less |
| `max_runtime_s` | seconds to the registry expiry + 900 | no takeover by elapsed time inside the campaign's window; before the expiry only the run's terminal state proves the holder gone (A-72) |

**Residual fencing risks (documented and tested):**
1. **The run jobs act on time, not on a fencing token.** They cannot read the lease, so they cannot
   see its generation. What protects them is the protocol: no takeover is possible inside the
   window, and none after it while the run has not ended.
   - Tested: `test_a77_no_other_holder_while_the_run_jobs_work` covers cleanup and watchdog
     holders, inside the window and after the expiry with the run still in progress.
   - A run job queued past the window refuses instead of acting (`test_a77_a_run_job_mutates_only_inside_the_window`).
2. **Clock skew between runners.** The window ends 600 s before the expiry. Other actors also
   allow 60 s of skew (`SKEW_S`) before they treat a lease as expired.
3. **Work already started outlives the window.** A Step Functions execution started inside the
   window may still run after it. The takeover rules above still exclude the others until the run
   ends.
4. **A paused process** between an intent write and a destructive call (the A-71 limit, document
   19, section 5.4): bounded by the 300 s minimum validity.

**Cost:** after a dead run, the emergency cleanup waits for the lease's expiry, up to 2 h 25 min after
the deploy's last renewal. Until then the watchdog's cost cap is the protection (document 21).

## 4. Not relying on `if: always()`

If export, destroy or audit never run (a lost runner, a double cancellation, GitHub unavailable):

1. **The registry entry** exists before any resource, with its expiry (at most 24 h, C1: 6 h from
   the cost model).
2. **The lease** expires at most 2 h 25 min after the last renewal (smoke 55 min since B2, D-89). With the run terminal, the emergency
   cleanup can take it over.
3. **The watchdog** caps the hourly cost of an abandoned deployment (document 21; not active yet,
   a C1 gate).
4. **`cleanup.yml`** removes it under the owner's control (document 19).
5. **The report** is never clean without both the destroy and the audit records.

## 5. Decisions (owner, 2026-12-11)

| ID | Decision | State |
|---|---|---|
| A-77 | Lease across campaign jobs (section 3) | **approved**; implemented offline |
| A-78 | Who writes `audited-clean` (section 9) | **approved with conditions**; implemented offline |
| A-79 | The C1 workload: the smoke profile, the pipeline and the SMART key writer; HAPI checks move to C3 | **approved**; documented in document 16 and the backlog |
| A-80 | Run-role lease renewal (`GetObject`/`PutObject` on `leases/*`) | **deferred to before C2.** Not granted, and nothing in A-77 or C1 depends on it (section 3: the run jobs check the inherited window; a test asserts the run role has no lease access). It is a **mandatory C2 gate**: IAM change, Terraform plan, simulation, real validation, negative tests and an apply authorization. Until then, preflight refuses any campaign with benchmark work |

## 6. Limits (what offline tests do not show)

- No real Terraform:
  - a fake program stands in for `init`, `plan`, `show`, `apply` and `destroy`;
  - the plan checks are tested on synthetic plans;
  - a real C1 plan may contain resources whose tags are known only after apply (`tags_all`
    unknown at plan time); those are not checked by `check_plan`.
- No real IAM:
  - moto does not enforce the planned policies;
  - the calls of each stage are matched to its role by reading (document 20, level S), not by
    simulation;
  - level C is C1.
- **Not tested end to end:**
  - the export stage's AWS path;
  - the tag query of the run role (moto's tagging API covers S3 tags; behaviour in AWS is a
    hypothesis);
  - the GitHub artifact handoff between jobs.
- **The cost guard is time × estimated rate,** not measured usage: the run role cannot list
  EC2 or RDS. It stops new work; it cannot stop spend already committed.
- **Signals:** SIGKILL of the runner cannot be handled. Neither can a power or network loss of
  the runner; section 4 applies.
- **Images:** they need `images/digests.json` from `publish.yml` (0.8-07, not built). Deploy
  refuses without it.

## 7. Files that affect the guardrails plan

The controller lives in `tools/lifecycle/`, outside the watchdog package (`archive_file` of
`lifecycle/`). But **A-78 changes `lifecycle/pdr_lifecycle/cleanup.py` and `watchdog.py`**, so the
watchdog's Lambda package changes. The next guardrails plan must be made after this change.

## 8. The second planned execution (owner's financial controls, 2026-12-11)

`preflight --execution 2 --previous-dir DIR`, where DIR holds execution 1's stage records. The
template downloads them from execution 1's run (`previous_run_id`). **Every condition must hold.
A missing record fails the condition (fail-closed).**

| Condition | From |
|---|---|
| Execution 1 passed: the workload, destroy and audit succeeded, and the report is clean | report, smoke |
| The independent audit completed and agrees | audit (`outcome`, `agreement`) |
| No residual, no listing error, no `audit-failed` demotion | audit, reconcile |
| At most 5 infrastructure hours, from the deploy stage's start to the destroy stage's end (an over-estimate) | deploy, destroy |
| `E1 + max(1.08, E1) + 0.30 ≤ 3.00` | E1, below |

**E1** is the larger of:
- the model's estimate at the measured hours (USD 1.08 at 3 h plus 0.10 per extra hour, rounded
  up to the cent; checked against `cost/estimate.py` from 0 to 8 h);
- the billed amount, when one is given. Billing never lowers E1; credits do not count.

Further rules:
- **A third execution** is a retry: preflight refuses `--execution` other than 1 or 2, and the
  template offers only 1 and 2. A retry needs a new authorization.
- **Deploy** also refuses while any earlier deployment is not audited clean.
- **The operations that stop charges** (destroy, `cleanup.yml`, the watchdog) are never gated by
  the budget.
- **The figures are estimates at list prices, never billed amounts.** The billed amount comes from
  the reconciliation (0.8-05).

## 9. `audited-clean` and the independent audit (A-78, approved with conditions)

- **The destroy job** writes `audited-clean` only after:
  - its residual check is empty (`wait_gone`: asynchronous deletions finished, not just deleting);
  - its listing had no error;
  - its journal has no failed deletion;
  - the evidence bucket was removed after verification.

  Otherwise it writes `destroyed`.
- **The audit job** is the independent second check. It uses another role (read only), lists every
  service by tag with full pagination (`teardown.audit`), and requires:
  - the registry to say `audited-clean`;
  - the lease to say `released`.

  Errors are fail-closed: a listing error is not clean.
- **If the audit does not succeed** (a residual, a disagreement, an error, or no audit at all), the
  `reconcile` job (cleanup role, since the audit role is read only) moves the entry from
  `audited-clean` to `audit-failed`:
  - the transition is appended to the entry's `history`, with time, writer and reason; earlier
    states are never erased;
  - the watchdog watches `audit-failed` deployments again;
  - `cleanup.yml` may act on them (its "audited-clean, yet resources exist" refusal no longer
    applies);
  - the cleanup's verify can move the entry on to `audited-clean` again.
- **The report is clean only when** destroy and audit both succeeded, the audit agrees, and
  nothing was demoted.
- **No new deployment** starts while any entry is not `audited-clean`. So the second execution
  waits for a satisfactory independent audit.
- **Watchdog.** It now skips only `audited-clean` entries; any other status, unknown ones
  included, is watched.

  That change is in `lifecycle/`, so the watchdog's Lambda package changes and the guardrails plan
  must be made after this change.

## 10. Tests and mutations of A-77, A-78 and the gate (measured, 2026-12-11, offline)

- **24 new tests:**
  - `tests/test_campaign.py`: the stage tests use moto, the gate tests are pure;
  - `tests/test_campaign_template.py`;
  - `tests/test_cleanup.py`;
  - `tests/test_watchdog_lease.py`;
  - `tests/test_lifecycle.py`.

  They are registered in `tools/checks/required/decisions-a77-a78.json`.
- **22 new mutations in `tools/checks/lease_mutations.py`.** Each was run alone, and **22 of 22
  were detected**. Two first survived and their tests were strengthened:
  - `a77-export-ignores-the-lease-window`: the check before each upload refused with the same
    message, so the test now also asserts that nothing was packaged;
  - `campaign-concurrent-deployments`: A-78's stricter refusal covered it, so the test now
    asserts the diagnosis ("another deployment is active", which means wait, not clean up).
- **Two earlier mutations re-anchored** because the code they mutate moved, and both are still
  detected: `campaign-concurrent-deployments` and `registry-status-moves-backwards`.

  The suite integrity check (`tools/checks/security_integrity.py`) found both, and one ambiguous
  anchor, before any run.
- **One paginated listing fixed:** the audit read RDS automated backups from the first page only.
  Mutation `a78-audit-reads-one-page` covers it.
- **Limits:**
  - moto does not run ECS tasks or Step Functions executions, and it does not enforce IAM;
  - asynchronous deletions are simulated;
  - the run jobs' window check is on the runner's clock (section 3, risk 2).
