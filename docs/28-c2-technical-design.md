# C2: technical design

Status: **proposed, 2026-12-23, revision 2. Nothing here is implemented.** The owner keeps three independent deployments; the rest awaits decisions. Authorized scope: offline design (D-110). No AWS call, IAM change, cap change or
campaign follows from this document. Estimates are gross list prices from [the cost model](../cost/cost-model.json). AWS cost: USD 0.00.

## 1. Recommendation in short

1. Run C2 as **three separate deployments**: 1×, then 10×, then 30×. Remove everything and audit between them.
2. Split the benchmark job into short **observer** jobs. Each gets a fresh one-hour session. No longer session, no trust change.
3. Size the **lease per phase** instead of granting the run role access to leases. No IAM change.
4. Use a free, account-level **external-access analyzer**, as a permanent resource with its own approval.
5. Estimated cost: **USD 9.06**, inside the unchanged cap of USD 11, with **USD 1.00 held back** for stopping and cleanup.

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
| Planned window (estimate) | 1.80 h | 2.00 h | 3.02 h |
| Estimate, with 30 % contingency | USD 1.96 | USD 2.69 | USD 4.41 |
| Cumulative | USD 1.96 | USD 4.65 | USD 9.06 |

Run times allow five times upstream's v3.6.0 benchmark medians (84, 239 and 483 s). Section 12 gives the rest of each window. If every run takes **twice** the
planned time, the three phases would cost USD 12.04, over the cap. The cost gate then stops the campaign **before** phase 30×.

**Each gate is checked twice:** between runs (stop the phase) and between phases (do not start the next). A failed gate is a result. It is recorded and not retried.

| Gate | Condition to continue |
|---|---|
| **Quality** | every mandatory dbt test passes; CDC reconciliation shows no difference; row counts and dataset fingerprint equal in the 3 runs. The identity gates are compared with upstream's published figures: they fail there at 10× and 30×, so a failure is expected and reported, never hidden or relaxed |
| **Performance** | the run ended inside its limit; no out-of-memory; the slowest run is under 2 times the fastest, or the cause is examined first |
| **Security** | no access from outside the account, no secret in logs, only expected network paths, no denied call left unexplained |
| **Cost** | spent so far + estimate of the next phase, scaled by the measured ratio, + USD 1.00 held back, is at most USD 11.00 |
| **Cleanup** | destroy and independent audit agree: nothing left; evidence package sealed and verified outside AWS |

The performance gate above is provisional. The gates for time, memory, capacity and cost are the subject of 0.8-102, required before C2: regression method 2 hardly sees
slowdowns under two times, and its inconclusive measurements are no evidence of equal performance (D-113).

The scaled ratio matters: if phase 1× takes twice its plan, phases 10× and 30× are priced at twice theirs before they are allowed.

**The infrastructure is removed between phases** (owner's decision).

| | Three deployments | One deployment |
|---|---|---|
| Cost on the same basis (estimate) | USD 9.06 | USD 7.47 |
| Waiting for review between phases | free | about USD 0.47 per hour |
| Failure | contained in one phase | can lose all phases |
| Evidence | complete and sealed per phase | one package at the end |
| Weakness | another host or zone may serve each phase: recorded, and a confounder of E2 | state may carry over between runs |

**Correction of revision 1.** It said that three deployments were cheaper (USD 7.45 against 9.83). That compared tight windows with an 11-hour window that has
hours of slack, and left out part of the costs that every deployment repeats. On the same basis three deployments cost **more**. The reasons to choose them are
isolation, sealed evidence, and time to review a gate without paying for idle databases.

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
- **Open before C2 (0.8-101):** v3.10.0 raised the peak memory of `dbt build` by about 20 % at 1×. D-114 accepts it for C1 only. Its growth at 10× and 30×, and the memory
  of the whole task, must be evaluated first. The baseline above is a proposal until then.
- **Known risk (R-22):** upstream's 30× build peaked at 9.7 GB on v3.6.0. Its 30× FHIR run on v3.10.0 ran out of DuckDB memory once, with a 35 % limit.
- **The limit is read, not assumed.** Each run records the container limit, DuckDB's limit and the process peak, apart.
- **If 30× runs out of memory:** that is the result of the baseline. One run may follow with one dbt thread and a 50 % limit. It is reported as another
  configuration and never averaged with the baseline.
- **Triggers for 4 vCPU and 20 GiB:** peak above 10.5 GB, or a DuckDB limit under 11 GB. The change applies to a new, complete series.
- **Implementation:** upstream's script already accepts `--memory-limit` and `--duckdb-threads`, but `make scale` does not pass them, and dbt workers have no option.
  The adapter calls upstream's `write_profile` and `benchmark` functions with explicit values. No upstream patch.

## 10. Control with PostgreSQL in the task

- Two extra containers in the pipeline task: the legacy source and the catalog, PostgreSQL 16 with `wal2json`.
- They listen on loopback only, have their own temporary volume, and must be healthy before the pipeline starts. Passwords come from the same secret mechanism.
- Same image digest, inputs, task size and region as the RDS runs. The RDS databases stay idle meanwhile, so the control's cost is reported without them.

**An image of its own, `pdr-control-db`.** The existing `legacy-db` image is not used. Its 4 Critical findings are accepted only because it stands in for RDS and is
never deployed.

| Topic | Design |
|---|---|
| Base | the official PostgreSQL 16 image, pinned by digest in this repository, apart from upstream's `legacy-db` |
| Version | the same minor version as RDS in that phase, if its scan passes. If not, the nearest version that passes, and the difference is reported with the result |
| Content | `wal2json` 2.7 at a pinned version; from 16.15 on, the server setting that allows it. Nothing of upstream's data |
| Removed | `gosu`, which carries 3 of the 4 Critical findings: the container starts as the `postgres` user and does not need it. Perl, as in the other images |
| Remaining risk | `libxml2` (the fourth): PostgreSQL is linked to it and Debian marks it as not to be fixed |
| At run time | no root, read-only root filesystem, loopback only, no public port, temporary volume, passwords from the secret mechanism |
| Scan | its own scope, `image:control-db`. A waiver names one scope, so those of `legacy-db` **cannot** apply. No waiver is written in advance |
| If a Critical finding remains | publication stops and the owner decides on that finding: a new, dated waiver written for a deployed image, or no control in C2 |
| Smoke test | logical slot with `wal2json`, TLS, not root, on the campaign's architecture |

Without the control, phase 1× keeps its 3 RDS runs. Experiment E3 is then reported as **not run**.

**Confounder, stated with every result:** in the control, the databases share 4 vCPU and 16 GiB with the pipeline. The comparison measures *managed and separate*
against *local and shared*. It does not isolate the network or RDS itself.

The task-storage control (Parquet on the task disk, 3 runs at 1×) is in the methodology but was never priced. It would add about USD 0.35. It is **not** included.

## 11. Evidence and cleanup, per phase

1. Export, sanitize, seal and download the package. Verify it outside AWS **before** destroy may delete the bucket.
2. Destroy, search by tag, then the independent audit. The next phase reads that audit.
3. One EEF package per phase, each complete on its own. A consolidated C2 report is built offline from the three.
4. Each run keeps upstream's own evidence package, the step times, memory facts and its estimated cost.

**Preconditions for phase 1×:** C1 repeated on v3.10.0 (or the owner's waiver); the memory evaluation (0.8-101) and the performance gates (0.8-102) approved; the publication
barrier in place (D-117); sections 4 to 10 implemented and simulated against the fake cloud; the
candidate, pipeline and control images published; the analyzer active; 0.8-05 and 0.8-93 checked. The watchdog and schedules stay off.

## 12. Cost

Committed prices and quantities of `cost/cost-model.json`, computed with `cost/estimate.py`. Gross list prices.

**What every deployment repeats** (53 min and about USD 0.85 each, USD 2.57 for the three):

| Part | Minutes | Basis |
|---|---:|---|
| Provisioning | 15 | rc.7 measured 7.9 with smaller databases |
| Job starts and handover | 8 | rc.7 measured about 2; more jobs here |
| Evidence export | 10 | rc.7 measured 0.3; larger packages here |
| Cleanup | 10 | rc.7 measured 3.2; more data here |
| Margin | 10 | assumption |

Also repeated: secrets and their requests, a utility task, state transitions, download of the evidence. The final audit runs after the databases are gone and adds
almost nothing. Task start and data generation are inside the run times. Each run adds 2 min of gate checks.

| Phase | Window | Before contingency | Contingency 30 % | Total | Cumulative |
|---|---:|---:|---:|---:|---:|
| 1× (6 runs) | 1.80 h | 1.51 | 0.45 | 1.96 | 1.96 |
| 10× (3 runs) | 2.00 h | 2.07 | 0.62 | 2.69 | 4.65 |
| 30× (3 runs) | 3.02 h | 3.39 | 1.02 | 4.41 | **9.06** |

| Use of the cap | USD |
|---|---:|
| Three phases, contingency included | 9.06 |
| **Reserve, never used to start work:** about two hours of the whole infrastructure (0.47 per hour) to stop, clean up and audit | 1.00 |
| Unassigned | 0.94 |
| **Cap** | **11.00** |

| If every run is slower than planned | 1× | 10× | 30× | Total | Effect of the gate |
|---|---:|---:|---:|---:|---|
| as planned | 1.96 | 2.69 | 4.41 | 9.06 | all phases may run |
| 1.5 times | 2.24 | 3.09 | 5.22 | 10.55 | 30× refused: 0.45 left, below the reserve |
| 2 times | 2.52 | 3.50 | 6.02 | 12.04 | 30× refused |

- A refused phase is reported as **not run for cost**. Running it with fewer repetitions, or with a higher cap, is the owner's decision at that point.
- The time per run is the main uncertainty. Phase 1× gives the first measurement on AWS.
- A failed phase is not repeated inside this budget. A repetition needs its own authorization.

## 13. Work to do, offline

| Item | Content | Proof |
|---|---|---|
| C2-01 | Controller specs, run plan, named executions, gates | unit tests, fake cloud |
| C2-02 | Observer slots in `campaign.yml` | `actionlint`, simulation: slot lost, slot cancelled, run longer than a slot. **Needs a push with permission to change workflows** |
| C2-03 | Lease lifetime per phase | tests of takeover and expiry |
| C2-04 | Adapter call with explicit memory, threads and workers | unit tests; 1× equivalence |
| C2-05 | Image `pdr-control-db`, and the control with the databases in the task | build, smoke test and scan without publication; contract run in containers; `terraform test` |
| C2-06 | CDC checks and slot facts | integration tests with PostgreSQL |
| C2-07 | Analyzer in the guardrails stack, findings in the audit | offline tests; separate plan and apply authorization |
| C2-08 | Evidence per phase, consolidated report | collector tests on simulated packages |
| C2-09 | Cost model with three phases | estimate tests |
| C2-10 | Memory at 1×, 10× and 30× (0.8-101); gates for time, memory, capacity and cost (0.8-102) | own records, approved by the owner before C2 |

## 14. Decisions for the owner

| | Decision | Recommendation |
|---|---|---|
| Q1 | Three deployments, or one | three (**decided**, 2026-12-23) |
| Q2 | Lease: lifetime per phase, or A-80 | lifetime per phase |
| Q3 | Observer jobs for the sessions | yes |
| Q4 | Permanent external-access analyzer | yes; apply authorized separately |
| Q5 | 30× out of memory: one extra run in another configuration | yes, reported apart |
| Q6 | Task-storage control in C2 | no: leave it for a later, separate experiment |
| Q7 | C1 repetition required before C2 | yes |
| Q8 | Control image: a Critical finding without a fix | decide on the scan result, before publication |
| Q9 | Reserve inside the cap | USD 1.00 |

Implementation, publication, each deployment and each phase remain separate authorizations.
