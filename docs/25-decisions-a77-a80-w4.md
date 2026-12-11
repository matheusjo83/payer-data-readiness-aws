# 25. Decisions A-77 to A-80 and the W4 proposal

Status: **for the owner's decision, 2026-12-11. None is approved.** W4 is not authorized, and W3
stays deferred.

Base commit: `52005fc` (`main` after pull request #16). The controller described here is the one
merged in pull request #15 ([document 22](22-campaign-controller.md)). Figures are labelled
measured, estimate or hypothesis.

Effect on the guardrails plan (D-80 section 7 asks for this):

| Decision | Changes the guardrails plan? |
|---|---|
| A-77 | no: campaign workflow and controller only |
| A-78 | no: controller only |
| A-79 | no: controller, campaign profile and execution plan |
| A-80 | **yes**, if approved and implemented before the plan: one more statement on the run role |
| W4 | **yes**, if approved and implemented before the plan: role and/or bucket policy statements |

## A-77 — Lease across the campaign's jobs

**Problem.** The campaign runs as separate GitHub jobs on separate runners: deploy, smoke,
benchmark, export, destroy, audit. No single process lives from the first mutation to the
release, yet the lease must exclude the cleanup and the watchdog throughout. The run role
(smoke, benchmark, export) has no access to `leases/*` (planned policy, M-pre of 2026-12-11).

**Alternatives:**

| | Mechanism | IAM change |
|---|---|---|
| a | One campaign lease, acquired by deploy with a TTL covering the run jobs (7,200 s), adopted, renewed and released by destroy | none |
| b | The run role reads and writes `leases/*` and renews in every job | yes (run role) |
| c | Release after deploy, acquire again in destroy | none |

**Recommendation: (a) for C1.**

**Justification:**
- (a) keeps one holder from the first mutation to the release, without new permissions.
- (b) widens the run role, which also starts work, for no C1 gain: C1's run jobs fit within the
  TTL (smoke 30 min + export 55 min + 35 min of queueing = 2 h).
- (c) leaves an unprotected window in which the cleanup or the watchdog could act while the
  smoke runs.

**Impacts:**

| Kind | Impact |
|---|---|
| Financial | none directly. After a lost runner the emergency cleanup waits up to 2 h for the expiry: at about USD 0.10 an hour (estimate, C1 idle), at most about USD 0.20 more |
| Operational | a dead campaign is not cleaned automatically for up to 2 h; `cleanup.yml` and break-glass refuse until expiry plus the runtime proof |
| Security | no new permission; one lease object, one holder; the run jobs act without a lease check (they cannot mutate the stack's resources, but they start work) |

**Dependencies:**
- the template passes the deployment ID between jobs (#15, done);
- the lease protocol (A-71, done).

**Residual risks:**
- a run job queued beyond 35 min outlives the TTL. The cleanup could then take over during the
  smoke: its runtime proof is `max_runtime_s` = time to the registry expiry + 900 s, so in
  practice it cannot before the expiry;
- smoke work started without a lease check.

**Acceptance criteria:**
1. the TTL is at least the sum of the run jobs' timeouts plus the queue margin (a preflight
   guard, present);
2. destroy adopts with the recorded owner ID, never takes over (tested);
3. a campaign with benchmark work is refused until A-80 (tested).

## A-78 — Who records `audited-clean`

**Problem.** The registry status `audited-clean` ends the watchdog's interest in a deployment and
closes the campaign. The audit role is read only (it cannot write the registry or the lease), so
the job that audits cannot record the result.

**Alternatives:**

| | Writer | IAM change |
|---|---|---|
| a | The destroy job (cleanup role) after its own residual check (`wait_gone`); the audit job checks independently and a disagreement makes the campaign unclean | none |
| b | The audit role gains a registry write | yes (audit role becomes a writer) |
| c | No automatic `audited-clean`; the owner writes it after reviewing both records | none; a manual step |

**Recommendation: (a).**

**Justification:**
- it keeps the audit role read only;
- the decision still needs two independent checks to agree before the campaign report says clean;
- (c) adds a manual step to every campaign without adding a check.

**Impacts:**

| Kind | Impact |
|---|---|
| Financial | none |
| Operational | the registry may say `audited-clean` while the independent audit then finds a residual: the report is unclean and the owner runs `cleanup.yml`; the watchdog would no longer watch that deployment |
| Security | no new write permission; the writer is the same role that removed the resources |

**Dependencies:** none beyond #15.

**Residual risk:** a residual the cleanup role cannot see but the audit role can; the
registry is then wrong until the owner corrects it. Mitigation (proposed with A-78): if audit
disagrees, the report says `recovery` and names the deployment, and the owner sets the registry
back to `destroyed` through break-glass.

**Acceptance criteria:**
1. `audited-clean` is written only when the destroy's residual check is empty and the evidence
   bucket is gone (tested);
2. the report is clean only when destroy and audit agree (tested);
3. a disagreement produces `recovery` (tested for the report).

## A-79 — The C1 workload

**Problem.** The controller's C1 spec runs one `lakehouse-full-refresh` execution. The execution
plan ([document 16](16-execution-plan.md)) asks more of C1:
- live OIDC and IAM controls;
- PostgreSQL and wal2json versions;
- CDC slot behaviour;
- S3 access from the task role;
- SMART key delivery;
- Patient and Provider Access persistence after HAPI restarts;
- recovery paths.

The smoke profile deploys only the `pipeline` and `utility` families, with no load balancer and
no API service. So HAPI does not run in C1 as configured, and the Patient and Provider Access
checks cannot run.

**Alternatives:**

| | C1 workload | Images | Estimate |
|---|---|---|---|
| a | Lifecycle twice + one `lakehouse-full-refresh` (it includes `CdcSync`, the FHIR, PBM and terminology loads and dbt), PostgreSQL and wal2json versions from the run; HAPI checks moved to C3 | `pdr-pipeline` | USD 2.16 (model) |
| b | (a) plus the SMART writer step `fhir-clients` (key generation and storage in Secrets Manager; it needs no HAPI) | `pdr-pipeline` | about USD 2.2 (hypothesis: one more short task) |
| c | Document 16 in full: (b) plus the API service (HAPI) and its restart checks | `pdr-pipeline`, `pdr-api` | above the model: an API service and a profile change; to be estimated, likely beyond USD 3 with two lifecycles |

**Recommendation: (b).**

**Justification:**
- it exercises everything C1 must prove about the platform (IAM, network, RDS, CDC, S3, Step
  Functions, SMART key delivery with least privilege, cleanup);
- it uses one image and stays within the model;
- the HAPI persistence checks belong with the API workloads of C3, whose scope already includes
  the APIs and authorization.

Document 16's C1 paragraph would be amended accordingly, a documentation change with the
decision.

**Impacts:**

| Kind | Impact |
|---|---|
| Financial | (b) within USD 3 (estimate); (c) needs a new estimate and probably a larger allocation |
| Operational | one more step in the spec (`fhir-clients`), one more state-machine or task call |
| Security | C1 then exercises the writer's least-privilege path (write, never read the secrets: A-58) |

**Dependencies:**
- A-81 (the pipeline image, published);
- the spec change in `campaign.py` (offline, after approval);
- the amendment to document 16.

**Residual risk:** Patient and Provider Access persistence on AWS is first shown in C3; C1 passing
does not imply it.

**Acceptance criteria:**
1. the spec lists exactly the approved workload;
2. its images are only `pdr-pipeline`;
3. the cost model's C1 parameters cover it;
4. document 16 and the controller agree.

## A-80 — Run-role lease renewal before C2

**Problem.** C2's benchmark job runs for up to 10 hours, far beyond the campaign lease's 2-hour
TTL (A-77). Without renewal, the lease would expire mid-benchmark and the cleanup or the
watchdog could take over a working campaign. The controller refuses any campaign with benchmark
work for this reason.

**Alternatives:**

| | Mechanism | IAM change |
|---|---|---|
| a | Grant the run role `s3:GetObject` and `s3:PutObject` on `leases/*`; the benchmark job adopts and renews the campaign lease (heartbeat) | yes (run role) |
| b | A TTL long enough for C2 (about 12 h) | none |
| c | Split the benchmark into jobs short enough for the TTL, with deploy-like renewal between them | none, but a workflow redesign (relates to 0.8-06) |

**Recommendation: (a), implemented before C2 (not needed for C1).**

**Justification:**
- (b) makes a dead C2 run unrecoverable for 12 h, at C2's hourly cost: about USD 0.5 to 1 an
  hour with the benchmark profile (estimate);
- (c) is the larger change and is already open as 0.8-06 for credential refresh; it can follow
  later;
- (a) is two actions on one object prefix, with conditional writes (W4 would enforce them).

**Impacts:**

| Kind | Impact |
|---|---|
| Financial | none directly; it shortens the unprotected recovery window of C2 |
| Operational | the benchmark job renews; a renewal failure interrupts it (the supervisor) |
| Security | the run role gains a write on `leases/*`; it could break another deployment's lease (mitigated by conditional writes, W4, and by tag checks in the controller) |

**Dependencies:**
- a guardrails apply. If approved now, it joins the next plan; if deferred, the next plan is not
  affected and C1 is unaffected;
- 0.8-06 (benchmark credentials).

**Residual risk:** a compromised run session could overwrite leases. Without W4 the write need
not be conditional.

**Acceptance criteria:**
1. run-role statement limited to `leases/*`, Get and Put only (terraform test);
2. a level-M row;
3. the controller's benchmark refusal lifted only with A-80 applied;
4. a renewal failure interrupts the benchmark (test).

## W4 — Conditional writes required by IAM for leases

**Problem.** The lease protocol relies on S3 conditional writes (`If-None-Match: *` to create,
`If-Match: <etag>` to update). IAM grants `s3:PutObject` on `leases/*` to the deploy, cleanup
and watchdog roles, and an unconditional `PutObject` would be accepted. A bug, a mistaken manual
command or a compromised session could overwrite a lease without the race protection
([document 21, section 6.3](21-watchdog-lease-integration.md)).

**Facts:** the Service Authorization Reference (machine-readable form, S3 entry modified
2026-12-08, read 2026-12-11) lists the condition keys `s3:if-match` and `s3:if-none-match` on
`s3:PutObject`, and `s3:if-match` on `s3:DeleteObject`.

**Proposed changes:**
1. In the shared guardrails policy (every GitHub role), add `DenyUnconditionalLeaseWrites`:
   - Deny `s3:PutObject` on `leases/*`;
   - when **both** `s3:if-match` and `s3:if-none-match` are absent
     (`Null = { "s3:if-match" = "true", "s3:if-none-match" = "true" }`; the two keys are ANDed).
2. Add the same statement to the watchdog's own policy (the shared policy is not attached to it).
3. Deny `s3:DeleteObject` on `leases/*` to every role: no role deletes a lease (A-71); explicit
   instead of implicit.
4. **Option:** a bucket policy statement on the state bucket with the same Deny for every
   principal. This would also bind the owner's break-glass session, which IAM role
   policies do not.

**Permissions needed:** none added; the change only denies.

**Dependencies:**
- the guardrails plan and apply;
- a level-A1 test on the real bucket: does S3 populate the keys as the reference says, for
  `If-None-Match: *` and for `If-Match`? The simulator cannot show it.

**Risks:**
- if S3 did not populate a key as expected, every lease write would be denied and the campaign,
  the cleanup and the watchdog could not acquire leases. That fails closed: nothing is destroyed,
  but nothing runs either until the statement is removed;
- the bucket policy option touches a permanent resource. A wrong statement there could also block
  Terraform state writes if it were scoped wrongly: it must name `leases/*` only.

**Costs:** none (IAM and bucket policies are free; an A1 test costs a few S3 requests, below
USD 0.01).

**Alternatives:**

| | |
|---|---|
| keep as is | conditional writes enforced only by the code (tested offline, 61 mutations) |
| role policies only (1–3) | covers GitHub roles and the watchdog; not break-glass |
| role policies + bucket policy (1–4) | covers every principal |

**Recommendation:**
- role policies only (1 to 3), applied together with a level-A1 test before C1, after the owner
  authorizes both;
- the bucket policy (4) later, if break-glass use is ever automated.

**Acceptance criteria:**
1. `terraform test`: the deny exists on every GitHub role (shared policy) and on the watchdog,
   scoped to `leases/*`;
2. a mutation removing either key or widening the resource is detected;
3. level A1 on the real bucket:
   - an unconditional `PutObject` on `leases/test-*` is denied;
   - `If-None-Match: *` and `If-Match` succeed;
   - state writes (`guardrails/`, `campaigns/`) are unaffected;
4. level M rows for each role.

## W3 — still deferred

Stopping a running Step Functions execution from the watchdog stays deferred (document 21,
section 7). The watchdog treats a running execution as activity and alerts.
