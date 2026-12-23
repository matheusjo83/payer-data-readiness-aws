# C2: technical design

Status: **proposed, 2026-12-23. Nothing here is implemented or approved.** Authorized scope: offline design (D-110). No AWS call, IAM change, cap change or
campaign follows from this document. Estimates are gross list prices from [the cost model](../cost/cost-model.json). AWS cost: USD 0.00.

## 1. Recommendation in short

1. Run C2 as **three separate deployments**: 1×, then 10×, then 30×. Remove everything and audit between them.
2. Split the benchmark job into short **observer** jobs. Each gets a fresh one-hour session. No longer session, no trust change.
3. Size the **lease per phase** instead of granting the run role access to leases. No IAM change.
4. Use a free, account-level **external-access analyzer**, as a permanent resource with its own approval.
5. Estimated cost: **USD 7.45**, against USD 9.83 for one 11-hour deployment. The cap stays at USD 11.

## 2. Three different experiments

They share a deployment, but not a conclusion.

| | Experiment | Question | Design | What it cannot show |
|---|---|---|---|---|
| E1 | **Benchmark** (baseline) | How long does the pipeline take on this architecture, at what cost? | one configuration, 3 runs per factor | nothing about other architectures |
| E2 | **Scalability test** | How do time, memory and cost change from 1× to 30×? | the same configuration at 1×, 10×, 30× | behavior between or beyond these factors |
| E3 | **Control** | What does the managed database change, at 1×? | RDS against PostgreSQL in the task, 3 runs each | the effect at 10× or 30× |

Three runs per case give the median, minimum and maximum. No significance is claimed.

**Limitation: FHIR publication at scale is not in C2.** C2 measures ingestion, CDC, dbt and identity resolution. Upstream published 30× FHIR results on one local
machine (initial publication 6,696 s, final audit 2,624 s). Those are not AWS results, and leaving this out is **not** evidence of equivalence. NOT SHOWN EQUIVALENT stays.

## 3. Phases and gates

| | Phase 1× | Phase 10× | Phase 30× |
|---|---|---|---|
| Runs | 3 on RDS, 3 with the database in the task | 3 on RDS | 3 on RDS |
| Planned window (estimate) | 1.4 h | 1.7 h | 2.8 h |
| Estimate, with 30 % contingency | USD 1.26 | USD 2.17 | USD 4.02 |
| Cumulative | USD 1.26 | USD 3.43 | USD 7.45 |

The windows allow five times upstream's v3.6.0 benchmark medians (84, 239 and 483 s), plus deployment and data preparation. If **every run takes twice the planned
time**, the total is USD 11.00: exactly the cap, with no room left. The cost gate below stops the campaign before that point.

**Each gate is checked twice:** between runs (stop the phase) and between phases (do not start the next). A failed gate is a result. It is recorded and not retried.

| Gate | Condition to continue |
|---|---|
| **Quality** | every mandatory dbt test passes; CDC reconciliation shows no difference; row counts and dataset fingerprint equal in the 3 runs. The identity gates are compared with upstream's published figures: they fail there at 10× and 30×, so a failure is expected and reported, never hidden or relaxed |
| **Performance** | the run ended inside its limit; no out-of-memory; the slowest run is under 2 times the fastest, or the cause is examined first |
| **Security** | no access from outside the account, no secret in logs, only expected network paths, no denied call left unexplained |
| **Cost** | spent so far + estimate of the next phase, scaled by the measured ratio, + USD 0.50 held for cleanup, is at most USD 11.00 |
| **Cleanup** | destroy and independent audit agree: nothing left; evidence package sealed and verified outside AWS |

The scaled ratio matters: if phase 1× takes twice its plan, phases 10× and 30× are priced at twice theirs before they are allowed.

**Should the infrastructure be removed between phases?** Yes.

| | Remove between phases | Keep one deployment |
|---|---|---|
| Cost (estimate) | USD 7.45 | USD 9.83 for 11 h |
| Overhead | about 14 min each time (measured on rc.7, smaller databases) | none |
| Waiting for review between phases | free | about USD 0.47 per hour |
| Failure | contained in one phase | can lose all phases |
| Evidence | complete and sealed per phase | one package at the end |
| Weakness | another host or zone may serve each phase: recorded, and a confounder of E2 | state may carry over between runs |

## 4. Controller

- `SPECS` gains `C2-1x`, `C2-10x` and `C2-30x`: profile `benchmark`, a list of runs (`factor`, `variant`, `repetition`), one cost allocation shared by the three.
- `stage_benchmark` stops refusing only for these specs, and only when the preconditions of section 11 are met.
- One Step Functions execution per run, with a fixed name: deployment, factor, variant, repetition. For a standard workflow, starting the same name and input
  while it runs returns the same execution, and a closed name is refused. So a restarted job can neither start a run twice nor lose one.
- Each run has a time limit of twice its plan (15, 41 and 82 min at 1×, 10× and 30×), instead of today's single 10 h.
- Runs are sequential. Within phase 1× the two variants alternate (RDS, task, RDS, task…), so a drift over time does not fall on one variant only.
- The in-run cost guard keeps its limit at 90 % of the phase budget and is checked by every observer, not only at the start.

## 5. Sessions longer than one hour

The run role's session is limited to 3,600 s, and stays so.

| Alternative | Effect | Decision |
|---|---|---|
| a. **Observer jobs** of at most 50 min, one after another, each with its own OIDC session | same role, same environment, no IAM change; the work runs in AWS, not in the job | **recommended** |
| b. Raise the role's limit to several hours | one line of IAM, but a stolen session lives longer | no |
| c. Renew inside the job | needs the OIDC request token during the whole job; harder to test | no |

**How it works.** A matrix with `max-parallel: 1` and `fail-fast: true` gives a fixed number of slots. Each slot reads the state from Step Functions, starts the next
run if none is active, watches it, evaluates the gate and hands over. When the plan is complete, the remaining slots end at once. A 30× run is planned at 41 min; if it
goes past a slot, the next slot goes on watching the same execution.

| | 1× | 10× | 30× |
|---|---:|---:|---:|
| Slots of 50 min | 3 | 3 | 5 |

## 6. Lease

The campaign lease must outlive the jobs that cannot renew it. Today it lasts 2 h 25 min.

| | Mechanism | IAM change | Exposure if the whole workflow dies |
|---|---|---|---|
| a | **Lifetime set per phase:** slots + export (55 min) + margin (35 min) = 4 h for 1× and 10×, 5 h 40 min for 30× | none | up to USD 1.90 (4 h) or 2.70 (5 h 40 min) before the emergency cleanup may take over |
| b | A-80: the run role renews | `s3:GetObject` and `s3:PutObject` on `leases/*` | up to about USD 1.15 |

**Recommendation: (a).** This **changes the recommendation of [document 25](25-decisions-a77-a80-w4.md)**, which preferred A-80. That text assumed one 10-hour job and
a 12-hour lease. Three shorter phases remove most of the reason.

- When a run fails or is cancelled, the destroy job still runs and takes over the lease at once. The exposure needs a second failure: the workflow itself dying.
- A-80 would let the run role, which executes the workload, write the lease of *any* deployment.

If the owner prefers (b), the minimum is one statement with the two actions on `leases/*`, no list and no delete. Conditional writes and the ban on deletion are already
enforced by the shared guardrails. The order would be: Terraform change, plan, policy simulation, negative tests (unconditional write, delete, another prefix),
real validation, apply authorization.

## 7. External access (0.8-08)

| Alternative | Cost | Limits |
|---|---|---|
| a. **Account analyzer for external access** | none ([AWS pricing](https://aws.amazon.com/iam/access-analyzer/pricing/)) | permanent resource; findings can take about 30 minutes |
| b. Custom policy checks per call | USD 0.002 per call in AWS's example | checks the policies we submit, not what is deployed |
| c. Only our offline policy evaluation | none | does not look at the account |

**Recommendation: (a), and keep (c) as today.** One regional analyzer in the guardrails stack. The audit role gets read-only access to its findings.

- The gate reads findings after the last run and at least 30 minutes after deployment. No answer means **inconclusive**, and that blocks the next phase.
- Expected findings: the GitHub OIDC roles, which outside identities may assume by design. They are listed one by one with a reason. Anything else blocks.
- It looks at resource policies only. It does not replace the network and secret checks.

## 8. Incremental CDC

C1 proved the initial load on RDS, never the incremental one. The `scale` step already contains it: change batch, incremental sync, incremental dbt, rebuild, reconciliation.

| Check | Evidence |
|---|---|
| The changes come through the slot | the slot exists, is logical, uses `wal2json`, and its confirmed position moves forward |
| Nothing lost or repeated | events applied equal events generated; `cdc_reconcile.json` shows no difference |
| Same final state | `assert_cdc_current_state_matches_full` passes |
| Nothing accumulates | slot lag returns to near zero; no slot is left before the databases are removed |

It must pass in the **first 1× run**. If it does not, the campaign stops there, before the expensive phases. Before every deployment, the default RDS version is checked,
because PostgreSQL 16.15 and later refuse `wal2json` by default (0.8-93).

## 9. Memory, CPU and threads

- **Baseline, equal in every phase:** 4 vCPU, 16 GiB, 100 GB; DuckDB limit 70 % of the reported memory, 4 DuckDB threads, 4 dbt threads. These are upstream's
  defaults. Changing them by factor would mix two causes in E2.
- **Known risk (R-22):** upstream's 30× build peaked at 9.7 GB on v3.6.0. Its 30× FHIR run on v3.10.0 ran out of DuckDB memory once, with a 35 % limit.
- **The limit is read, not assumed.** Each run records the container limit, DuckDB's limit and the process peak, apart.
- **If 30× runs out of memory:** that is the result of the baseline. One run may follow with one dbt thread and a 50 % limit. It is reported as another
  configuration and never averaged with the baseline.
- **Triggers for 4 vCPU and 20 GiB:** peak above 10.5 GB, or a DuckDB limit under 11 GB. The change applies to a new, complete series.
- **Implementation:** upstream's script already accepts `--memory-limit` and `--duckdb-threads`, but `make scale` does not pass them, and dbt workers have no option.
  The adapter calls upstream's `write_profile` and `benchmark` functions with explicit values. No upstream patch.

## 10. Control with PostgreSQL in the task

- Two extra containers in the pipeline task: the legacy source and the catalog, from the existing `legacy-db` image (PostgreSQL 16 with `wal2json`).
- They listen on loopback only, have their own temporary volume, and must be healthy before the pipeline starts. Passwords come from the same secret mechanism.
- Same image digest, inputs, task size and region as the RDS runs. The RDS databases stay idle meanwhile, so the control's cost is reported without them.

**Confounder, stated with every result:** in the control, the databases share 4 vCPU and 16 GiB with the pipeline. The comparison measures *managed and separate*
against *local and shared*. It does not isolate the network or RDS itself.

The task-storage control (Parquet on the task disk, 3 runs at 1×) is in the methodology but was never priced. It adds about USD 0.30: total USD 7.75. It is **not**
included in the recommendation.

## 11. Evidence and cleanup, per phase

1. Export, sanitize, seal and download the package. Verify it outside AWS **before** destroy may delete the bucket.
2. Destroy, search by tag, then the independent audit. The next phase reads that audit.
3. One EEF package per phase, each complete on its own. A consolidated C2 report is built offline from the three.
4. Each run keeps upstream's own evidence package, the step times, memory facts and its estimated cost.

**Preconditions for phase 1×:** C1 repeated on v3.10.0 (or the owner's waiver); adoption merged; sections 4 to 10 implemented and simulated against the fake cloud; the
candidate, pipeline and legacy-db images published; the analyzer active; 0.8-05 and 0.8-93 checked. The watchdog and schedules stay off.

## 12. Cost

`python cost/estimate.py --set C2-benchmark.PARAM=…`, committed prices, 30 % contingency included:

| Plan | 1× | 10× | 30× | Total | Against USD 11 |
|---|---:|---:|---:|---:|---|
| **Three deployments (recommended)** | 1.26 | 2.17 | 4.02 | **7.45** | 3.55 free |
| The same, with the task-storage control | 1.56 | 2.17 | 4.02 | 7.75 | 3.25 free |
| Three deployments, every run twice as long | 2.28 | 3.01 | 5.71 | 11.00 | none free |
| One deployment, 11 h (the committed model) | | | | 9.83 | 1.17 free |
| One deployment, 16 h | | | | 12.17 | **over** |

- An extra idle hour costs USD 0.47, mostly the two databases. This is the strongest reason to remove them between phases.
- Requests, logs and other small items are shared between phases by size (10, 30 and 60 %). That split is an assumption.
- The window per phase is an estimate, not a measurement. Phase 1× gives the first measured value, and the other phases are priced again with it.
- `docs/16-execution-plan.md` listed USD 12 for C2. The allocation has been USD 11 since D-102.
- Nothing here asks for a higher cap.

## 13. Work to do, offline

| Item | Content | Proof |
|---|---|---|
| C2-01 | Controller specs, run plan, named executions, gates | unit tests, fake cloud |
| C2-02 | Observer slots in `campaign.yml` | `actionlint`, simulation: slot lost, slot cancelled, run longer than a slot. **Needs a push with permission to change workflows** |
| C2-03 | Lease lifetime per phase | tests of takeover and expiry |
| C2-04 | Adapter call with explicit memory, threads and workers | unit tests; 1× equivalence |
| C2-05 | Control with the databases in the task | contract run in containers, `terraform test` |
| C2-06 | CDC checks and slot facts | integration tests with PostgreSQL |
| C2-07 | Analyzer in the guardrails stack, findings in the audit | offline tests; separate plan and apply authorization |
| C2-08 | Evidence per phase, consolidated report | collector tests on simulated packages |
| C2-09 | Cost model with three phases | estimate tests |

## 14. Decisions for the owner

| | Decision | Recommendation |
|---|---|---|
| Q1 | Three deployments, or one | three |
| Q2 | Lease: lifetime per phase, or A-80 | lifetime per phase |
| Q3 | Observer jobs for the sessions | yes |
| Q4 | Permanent external-access analyzer | yes; apply authorized separately |
| Q5 | 30× out of memory: one extra run in another configuration | yes, reported apart |
| Q6 | Task-storage control in C2 | no: leave it for a later, separate experiment |
| Q7 | C1 repetition required before C2 | yes |

Implementation, publication, each deployment and each phase remain separate authorizations.
