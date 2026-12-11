# 22. Campaign controller (`tools/lifecycle/campaign.py`)

Status: **implemented offline (D-80, 2026-12-11); never run against AWS.** The workflow that
calls it, `infra/github/templates/campaign.yml`, cannot run (D-38). The controller is C1 gate 7
of [document 19, section 8](19-cleanup-workflow-design.md) (the campaign side
of the lease). Decisions A-77 to A-80 below are **open**. The code follows each recommendation,
so that it can be reviewed. AWS spend: USD 0.00.

Figures are labelled measured (tests in this repository), estimate (cost model) or hypothesis.

## 1. Stages and roles

| Stage (job) | Role | What it does | Writes in AWS |
|---|---|---|---|
| preflight | none (account ID secret only) | controller spec, lease coverage of the run jobs, estimate within allocation, release gate, account and region | nothing |
| deploy | `pdr-github-deploy` | identity; images pinned by digest; unique deployment ID; **lease acquired** (create with `If-None-Match`); registry entry (conditional write; refused while another deployment is active); campaign record and variables; `terraform plan`, plan checked, `terraform apply` of that saved plan under the heartbeat | lease, registry, `campaigns/<id>.*`, the campaign's resources |
| smoke | `pdr-github-run` | registry entry active and unexpired; the workload's state machines exist; each execution started and waited for, under the cost guard; on cancellation or deadline its executions are stopped | Step Functions executions (and the ECS tasks they start) |
| benchmark | `pdr-github-run` | nothing for C1; refused for any campaign with benchmark work until A-80 and R4 | nothing |
| export | `pdr-github-run` | stage records packaged and sanitized, uploaded to the evidence bucket, downloaded again and verified outside AWS | evidence objects |
| destroy | `pdr-github-cleanup` | **lease adopted** with the owner ID of the campaign record; Terraform lock present means stop (never `force-unlock`); work stopped; `terraform destroy` under the heartbeat; the tag-scoped sweep with the emergency cleanup's executor (intent write before each deletion); asynchronous deletions waited for; registry status; **lease released** | deletions, registry status, lease |
| audit | `pdr-github-audit` | independent residual check by tag; registry status `audited-clean` and lease `released` must agree with it | nothing |
| report | none | the final record from every stage record: clean only when destroy and audit both succeeded | nothing |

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

## 3. Lease across jobs (A-77, open)

**Problem.** The run role (smoke, benchmark, export) can neither read nor write leases (planned
policy, M-pre of 2026-12-11, recorded in pull request #13). The jobs run on different
runners, so no process lives from deploy to destroy.

**Alternatives:**
- (a) one campaign lease whose TTL covers the run jobs. The deploy job acquires and renews it; the
  destroy job adopts, renews and releases it.
- (b) grant the run role `GetObject` and `PutObject` on `leases/*` (an IAM change) and renew in
  every job.
- (c) release after deploy and acquire again in destroy (leaves an unprotected gap).

**Recommended for C1: (a).** It needs no IAM change and keeps one holder from deploy to release.

| Parameter | Value | Why |
|---|---|---|
| TTL | 7,200 s | the smoke (30 min) and export (55 min) job timeouts plus 35 min of queueing |
| Safety | 600 s | the local deadline ends 10 min before the expiry the others see |
| Heartbeat | 300 s | during apply and destroy |
| Minimum validity at an intent | 300 s | no call starts with less |
| `max_runtime_s` | seconds to the registry expiry + 900 | no takeover by elapsed time inside the campaign's window. Before the expiry, only the run's terminal state (GitHub) proves the holder gone (A-72) |

**Cost of (a):** after a dead run, the emergency cleanup waits for the lease's expiry, up to 2 h
after the deploy's last renewal. Until then the watchdog's cost cap is the protection (document
21).

**Residual risk:** none of the run jobs mutates infrastructure through Terraform, but smoke starts
executions and tasks without a lease check. A cleanup cannot take over during that time anyway:
the lease is unexpired.

## 4. Not relying on `if: always()`

If export, destroy or audit never run (a lost runner, a double cancellation, GitHub unavailable):

1. **The registry entry** exists before any resource, with its expiry (at most 24 h, C1: 6 h from
   the cost model).
2. **The lease** expires at most 2 h after the last renewal. With the run terminal, the emergency
   cleanup can take it over.
3. **The watchdog** caps the hourly cost of an abandoned deployment (document 21; not active yet,
   a C1 gate).
4. **`cleanup.yml`** removes it under the owner's control (document 19).
5. **The report** is never clean without both the destroy and the audit records.

## 5. Decisions (open)

| ID | Decision | Recommendation |
|---|---|---|
| A-77 | Lease across campaign jobs (section 3) | (a) for C1 |
| A-78 | Who writes `audited-clean`. The audit role cannot write the registry or the lease | the destroy job (cleanup role) after its own residual check; the audit job is the independent second check, and a disagreement makes the campaign unclean and goes to the emergency cleanup |
| A-79 | The C1 workload run by smoke | one `lakehouse-full-refresh` execution (hypothesis, to be confirmed against the C1 scope of document 16 and the images of 0.8-07) |
| A-80 | Run-role lease renewal for campaigns with benchmark work (C2) | grant `GetObject`/`PutObject` on `leases/*` to the run role before C2, with the A-74 apply or later; refused by preflight until then |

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

None. The controller lives in `tools/lifecycle/`, outside the watchdog package
(`archive_file` of `lifecycle/`). The plan of 2026-12-11 (`6334336`) stays valid with this change.
