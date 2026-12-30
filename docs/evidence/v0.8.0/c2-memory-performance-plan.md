# C2: plan for memory (0.8-101) and performance gates (0.8-102)

2026-12-24. **Planning only: nothing is implemented or authorized.** No AWS call, USD 0.00. The first section uses measurements that upstream had already published in its CI; the rest is a proposal.

## 1. What is already measured

Revision 2 (D-121). Source: upstream's scale benchmark in its public CI, GitHub runners with 4 processors and 16 GB. **24 runs of each factor:** 22 from the commits of 8 and 9 December that led to v3.9.0 (called *before*) and 2 with v3.10.0's pipeline.
Compared with v3.9.0, 21 of the 22 differ only in the dbt profile (DuckLake commit retries) and, in most, the image file of the legacy database. The oldest (45109b2) also lacks a later change of the consent revocations; without it the medians do not change. Revision 1 used only three of the 22 and read one memory figure wrongly: see 1.1.

### 1.1 Memory: no change at 10x and 30x

Peak of the dbt process, decimal GB, the larger of build and rebuild:

| Factor | Before, 22 runs: median [range] | v3.10.0, 2 runs | Reading |
|---|---|---|---|
| 1x | 2.7 [2.4 to 2.9] | 2.91, 2.99 | slightly higher |
| 10x | 5.7 [5.3 to 6.3] | 5.69, 5.96 | **inside the range** |
| 30x | 10.1 [9.6 to 11.9] | 10.19, 10.54 | **inside the range** |

- The estimate of 11.6 GB for v3.10.0 (R-22) is not confirmed, and the 20 % increase of 1x does not carry over.
- **Correction:** passing the 10.5 GB trigger is not a sign of v3.10.0. **4 of the 22 earlier runs passed it too**, up to 11.9 GB. One run over the trigger is ordinary variation at 30x; the median is what should decide.
- Memory depends little on the processor: the variation between runs is about 4 to 5 % at every factor (coefficient of variation).

### 1.2 Time: the processor explains most of the variation

| Whole benchmark | Variation, all processors | Variation, one processor model (Xeon 6975P-C) |
|---|---:|---:|
| 1x | 15.6 % | 2.6 % (12 runs) |
| 10x | 18.0 % | 1.7 % (14 runs) |
| 30x | 18.3 % | 1.8 % (7 runs) |

At 30x the same code took a median of 456 s on the fastest processor and 700 s on the slowest. **Times are only comparable on the same processor**; there, a change of 10 % is visible.

| Xeon 6975P-C | Before, median | v3.10.0, one run | Change |
|---|---:|---:|---:|
| 1x, whole benchmark | 85.0 s | 93.0 s | +9 % |
| 10x | 205.1 s | 250.7 s | +22 % |
| 30x | 487.1 s | 603.8 s | **+24 %** |

These differences are many times the variation on that processor. The size of the slowdown still rests on one run per factor.

### 1.3 The check of FHIR references: from about 18 s to 112 s

`assert_fhir_references_resolve` at 30x on that processor: median 18.3 s before, 111.9 s in v3.10.0. In the other v3.10.0 run, on another processor, 118.7 s.

| Possible cause | Verdict | Evidence |
|---|---|---|
| Variation of the environment | **excluded** | 12 to 38 s in all 22 earlier runs; its share of the summed time of all models and tests went from about 3 % to 14 and 16 % in the two v3.10.0 runs, on two processors |
| More functional coverage | **yes, the main cause** | the test was rewritten; see the next table |
| Loss of efficiency | **possible, not measured** | the time grew about 6 times, the references checked about 2.4 times (estimate) |
| Defect in the results | **no sign** | the test passes, and it now checks more |

| | v3.9.0 | v3.10.0 |
|---|---|---|
| Resources | claims, prior authorizations, coverage | also the second (Basis) copy of the claims, patients, organizations, consents, revocations and attribution groups |
| Destinations | one mixed list | Patient Access and Provider Access, each complete: four models are checked twice |
| Lists inside a resource | first item only | every item |
| What is wrong | target does not exist | also wrong type, duplicate target, malformed or unexpected reference, required reference missing, wrong profile, wrong or repeated identity |
| References at 30x | about 4 million (estimate, from the row counts) | 9.7 million (upstream's local campaign) |
| Work per resource | reads four known paths | also searches the whole JSON document for references it does not know |

**Why it costs elapsed time:** in both v3.10.0 runs this test was the last to finish. It ran alone for 45 and 55 s at the end of the rebuild. Before, it finished in the middle of the build. The other models together also took 8 % more, probably
from sharing the processors (hypothesis).

**Classification:** an expected cost of a stronger check, with a possible inefficiency. It is **not a functional regression**. From reading the SQL only, three candidates for a gain without less coverage: the resources are read and
parsed again in several parts of the query; the four shared models are checked twice; the test starts late. They would be proposals to upstream, after a measurement. This project does not change or skip the test.

## 2. Effect on the C2 budget

**Decided (D-121):** cap USD 11.00 and reserve USD 1.00 kept; the 1x control kept; three repetitions at 30x kept for now; the cost gate may still refuse phase 30x. The final decision follows new measurements.

Totals in USD, 30 % contingency included, before the reserve. **To pass, a total must be at most 10.00.** All include the six runs of phase 1x, control included. Estimates.

| Run times, with the design's allowance of 5 times | 3 runs at 30x | 2 runs at 30x |
|---|---:|---:|
| Design, v3.6.0 | 9.06 | 8.51 |
| v3.10.0, the faster of its two runs | 9.57 | 8.88 |
| v3.10.0, mean of the two | **10.08: refused** | 9.31 |
| v3.10.0 on the slowest processor seen (extrapolated) | **11.11: refused** | **10.12: refused** |

**The allowance matters more than the number of repetitions.** The design multiplies the runner's times by five for network, storage and start. In rc.7, on AWS at 1x, the dbt task ran for 69 s; upstream's runners
took 35 and 48 s for the first dbt build on v3.10.0: **about 1.4 to 2.0 times**. That is one step, one run, at 1x, on v3.9.0 and with smaller databases, so it is an indication only.

| v3.10.0, mean of the two | 3 runs at 30x | 2 runs at 30x |
|---|---:|---:|
| Allowance 5 | 10.08 | 9.31 |
| Allowance 3 | 8.47 | 8.01 |
| Allowance 2 | 7.67 | 7.36 |

- With an allowance of 3, even the slowest processor fits with three repetitions (9.09).
- One repetition fewer at 30x saves USD 0.55 to 1.00. It costs the median: two runs give only a range.

### Savings that keep every experiment

| Opportunity | Saving, estimate | Effect on the experiment | Recommendation |
|---|---:|---|---|
| **Replace the allowance by phase 1x's own ratio** | up to about 2.40 in the plan; nothing in the real bill | none | **yes**: the gate already scales by the measured ratio |
| **Smaller catalog database** (db.t4g.medium for db.m7g.large) | about 0.90 to 1.25 | the catalog used at most 57 MB in the 24 runs, and a mean of up to 13 % of one processor in the dbt steps (short peaks to 27 % in the initial load), in containers on the runners. Burstable: it must stay within its baseline | **study**; the same size in every phase; owner's decision |
| Shorter fixed windows, from rc.7's measured times | not priced | none | revisit after phase 1x; larger databases may take longer |
| Fewer S3 requests in the estimate | not priced | none | revisit after phase 1x |
| One deployment instead of three | 1.59 | loses isolation | no: already decided |

The smaller catalog alone brings three repetitions at 30x to about USD 9.00 with the allowance of 5 (mean of the two runs); on the slowest processor, to 9.85.

**Fallback, declared in advance and approved (section 6):** three repetitions at 30x; two if the gate refuses three but accepts two; none if it refuses two.

## 3. Plan for 0.8-101, memory

| Step | Question | How | Where, cost |
|---|---|---|---|
| M1 | Growth with the volume | **answered**: 2.7, 5.7 and 10.1 GB; v3.10.0 in the same range at 10x and 30x | done, 0.00 |
| M2 | Confirm v3.10.0 with more than two runs | part of measurement A in section 4 | GitHub runners, 0.00 |
| M3 | Memory of the whole task | the pipeline image in a container with a memory limit: record `memory.current`, `memory.peak` and `memory.stat`, with file pages apart | GitHub runners, 0.00 |
| M4 | Where does it fail? | the same container at 30x with 14, 12 and 11 GiB, and DuckDB at 70 % **of the container limit** | GitHub runners, 0.00 |
| M5 | What DuckDB assumes inside Fargate | read in the first 1x run of C2; until then the limit is set explicitly (C2-04) | AWS, inside C2 |

A runner has 16 GB, so M3 and M4 cannot reproduce a full 16 GiB task: they show the need, not the margin.

**Size of the task**

| | 4 vCPU, 16 GiB | 4 vCPU, 20 GiB |
|---|---|---|
| For | baseline approved (D-49); enough in all 24 runs | more room at 30x |
| Against | peaks up to 11.9 GB were seen | about USD 0.09 more; DuckDB's limit follows the memory, so the peak may rise too |

**Recommendation:** keep 16 GiB as the plan and decide after M2 and M4. Move to 20 GiB, for **all** factors, if the median of the 30x runs passes 10.5 GB, if any run passes 12 GB, or if the container fails at 14 GiB.

## 4. Plan for 0.8-102, gates

The main weakness of regression method 2 is the machine: GitHub gives different processors, and total times at 1x moved from 86 to 140 s, mostly for that reason. **Proposal: compare the two versions in pairs on the same machine**,
alternating which one runs first, and judge the ratio inside each pair.

**New free measurements proposed. None was started; each needs an authorization, and the code they need only after rc.8 is closed.**

| | Measurement | Answers | Size | Machine time (estimate) |
|---|---|---|---|---|
| **A** | v3.9.0 and v3.10.0 in turns on the same machine: first the same version twice (A against A), then the two versions | the noise of the method; the size of the slowdown; memory of v3.10.0 | same version: 3 pairs at 10x; versions: 3 pairs at 1x, 10x and 30x | about 5 h, in parallel jobs of 20 to 45 min |
| **B** | The reference test alone, on one finished 30x lakehouse: v3.9.0's SQL, v3.10.0's SQL, and v3.10.0's for each destination, with DuckDB's own profile | how much is coverage and how much is inefficiency | 1 job, 3 repetitions of each | about 45 min |
| **C** | Memory of the whole task (M3 and M4) | size of the task | 4 jobs at 30x | about 1 h 30 min |

Order: A, then B, then C. If A shows less than 10 % at 30x, B is not needed. Pairs matter more than many runs: on one processor the variation is about 2 %, against 18 % between processors.

**Approved as a starting point for calibration, not as acceptance criteria (D-121):**

| Gate | Pass | Owner decides | Blocks |
|---|---|---|---|
| **Time**, median ratio of the pairs | up to 1.10 | over 1.10, up to 1.50 | over 1.50, or a step over its limit |
| **Memory**, process peak | up to 10.5 GB | over 10.5, up to 12 GB | over 12 GB, or out of memory |
| **Capacity**, whole task | up to 80 % of the limit; temporary disk up to 50 % | above those values | task killed, or disk over 80 % |
| **Cost** | the gate of the C2 design, with v3.10.0 times | | spent + next phase + 1.00 over 11.00 |

- The limits are confirmed or corrected after measurement A. The memory limit is judged on the **median**, because single earlier runs passed 10.5 GB without any change.
- A result that cannot be judged is *inconclusive*, never a pass, and blocks the next phase of C2.
- By this scale the slowdown of v3.10.0 (+9 to +24 %) needs the owner's decision. Recommendation: accept it for C2, with a bound and the cause recorded, because it buys a stronger check. Upstream is not changed.
- On AWS there is no pair and no choice of processor: the model is recorded, and the three runs give median, minimum and maximum.

## 5. Order, and what it needs

| Order | Work | Needs |
|---|---|---|
| 1 | Close rc.8 | the owner's authorization of rc.8 |
| 2 | Measurements A, B and C | their own authorization; code and a workflow of this repository |
| 3 | Fix the limits, the task size, the catalog's size and the C2 budget | owner's approval, before C2 |

Starting upstream's own workflow would need less code, but it writes runs in the upstream repository. It is not proposed.

The raw data and the scripts are kept, with checksums, outside the repository.

## 6. Owner's decisions, complement to D-121 (2026-12-24)

To be carried out **only after rc.8 is closed**. None of them authorizes an execution, or a change of code or infrastructure.

1. **Measurement A approved:** v3.9.0 against v3.10.0 on the same machine, under controlled conditions, at no additional cost. B and C remain proposals.
2. **Study of a smaller catalog database approved.** It must show that coverage, isolation, capacity and experimental validity are not compromised before any implementation is proposed.
3. **30x:** three repetitions are the preferred scenario. If the cost gate refuses three but allows two, run two, under the operational authorization of C2, and report the individual values and the observed range, without undue statistical inference. If two also exceed the budget, phase 30x does not run.
4. **Allowance of 5 times:** not reduced to 3 on the 1x measurements alone. It is calibrated per scale, considering the behaviour observed on AWS.
5. The 1x control, the C2 cap of USD 11.00 and the operational reserve of USD 1.00 are kept.
6. The efficiency of the FHIR reference check stays in the backlog (with 0.8-102), separating wider functional coverage from a possible loss of computational efficiency.
7. Recordings of answers from terminology servers are not published while the licence conditions are not clear (0.8-09).
