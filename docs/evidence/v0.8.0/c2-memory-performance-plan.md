# C2: plan for memory (0.8-101) and performance gates (0.8-102)

2026-12-24. **Planning only: nothing is implemented or authorized.** No AWS call, USD 0.00. The first section uses measurements that upstream had already published in its CI; the rest is a proposal.

## 1. What is already measured

Upstream ran its scale benchmark at 1x, 10x and 30x on GitHub runners (4 processors, 16 GB). Two runs hold the v3.10.0 pipeline: 48686588858 (branch; differs from the tag only in documents) and
48691853409 (same files as the tag). Three hold v3.9.0's (48185198152, 48188423545, 48193697041); their only
pipeline difference from the tag is the number of DuckLake commit retries, 10 instead of 100.

**Peak memory of the dbt process, decimal GB, the larger of build and rebuild**

| Factor | v3.9.0, three runs | v3.10.0, two runs | Reading |
|---|---|---|---|
| 1x | 2.44, 2.54, 2.62 | 2.91, 2.99 | higher, as found before |
| 10x | 5.59, 5.66, 6.00 | 5.69, 5.96 | same range |
| 30x | 9.56, 10.01, 10.27 | 10.19, **10.54** | slightly higher; the ranges overlap |

- **The 20 % increase does not carry over to 30x.** The estimate of 11.6 GB (R-22) is not confirmed: 10.2 to 10.5 GB was measured.
- **One of the two v3.10.0 runs passed the 10.5 GB trigger**, by 0.04 GB. DuckDB's own limit was 10.99 to 11.19 GB. The margin at 30x is small.
- The whole machine, databases and system included, used at most 9.8 GB (largest total minus lowest available). It is less than the process peak because the peak also counts file pages that can be freed.

**Time: the new check of FHIR references is the cause of a slowdown that grows with the volume**

| Same processor model (Xeon 6975P-C) | v3.9.0 | v3.10.0 | Change |
|---|---:|---:|---:|
| 1x, whole benchmark | 82.3 s | 93.0 s | +13 % |
| 10x | 199.5 and 204.6 s | 250.7 s | +24 % |
| 30x | 495.1 s | 603.8 s | **+22 %** |
| 30x, `assert_fhir_references_resolve` alone, in the rebuild | 19.0 s | 111.9 s | about 6 times |

- That test took 16.5 to 26.9 s at 30x in the three v3.9.0 runs, and 112 and 119 s in the two of v3.10.0. It runs beside other models, so its seconds do not add directly to the total.
- That it also causes the extra memory at 1x stays a hypothesis.
- Limits: one run per version and factor on that processor (two for v3.9.0 at 10x); GitHub runners, not Fargate; local disk and databases, not S3 and RDS.

## 2. Effect on the C2 budget

The [C2 design](../../28-c2-technical-design.md#12-cost) plans the run times from v3.6.0. With the v3.10.0 times and the same allowance of five times (estimate):

| Basis | 1x | 10x | 30x | Total, USD | With the USD 1.00 reserve | Within the 11.00 cap? |
|---|---:|---:|---:|---:|---:|---|
| Design, v3.6.0 | 1.96 | 2.69 | 4.41 | 9.06 | 10.06 | yes |
| v3.10.0, faster run | 2.02 | 2.73 | 4.82 | 9.57 | 10.57 | yes |
| v3.10.0, mean of the two | 2.15 | 2.88 | 5.04 | 10.07 | 11.07 | **no, by 0.07** |
| v3.10.0, slower run | 2.28 | 3.03 | 5.27 | 10.58 | 11.58 | **no** |

**So the cost gate could refuse phase 30x even if nothing goes wrong.** The allowance of five times is an assumption, and phase 1x will replace it with a measurement. Options for the owner, before C2: accept that risk;
two repetitions at 30x instead of three; leave out the control at 1x. A higher cap is not proposed.

## 3. Plan for 0.8-101, memory

| Step | Question | How | Where, cost |
|---|---|---|---|
| M1 | Growth with the volume | **largely answered** by section 1 | done, 0.00 |
| M2 | Is 10.54 GB usual at 30x? | three more runs of v3.10.0 at 30x, and at least one at 10x | GitHub runners, about 15 min per run at 30x, 0.00 |
| M3 | Memory of the whole task | the pipeline image in a container with a memory limit: record `memory.current`, `memory.peak` and `memory.stat`, with file pages apart | GitHub runners, 0.00 |
| M4 | Where does it fail? | the same container at 30x with 14, 12 and 11 GiB, and DuckDB at 70 % **of the container limit** | GitHub runners, 0.00 |
| M5 | Is the new check the cause? | 1x and 30x with and without that single test, on one machine | GitHub runners, 0.00 |
| M6 | What DuckDB assumes inside Fargate | read in the first 1x run of C2; until then the limit is set explicitly (C2-04) | AWS, inside C2 |

A runner has 16 GB, so M3 and M4 cannot reproduce a full 16 GiB task: they show the need, not the margin.

**Size of the task**

| | 4 vCPU, 16 GiB | 4 vCPU, 20 GiB |
|---|---|---|
| For | baseline approved (D-49); enough in all five runs | more room at 30x |
| Against | the trigger was passed once | about USD 0.09 more; DuckDB's limit follows the memory, so the peak may rise too |

**Recommendation:** keep 16 GiB as the plan and decide after M2 and M4. Move to 20 GiB, for **all** factors, if the median of the 30x runs passes 10.5 GB or if the container fails at 14 GiB.

## 4. Plan for 0.8-102, gates

The main weakness of regression method 2 is the machine: GitHub gives different processors, and total times moved from 86 to 140 s for that reason alone. **Proposal: compare the two versions in pairs on the same machine**,
alternating which one runs first, and judge the ratio inside each pair.

1. Calibrate first with pairs of the same version (A against A). They give the noise, and the limits below are confirmed or corrected **before** any version is judged.
2. Then v3.9.0 against v3.10.0: five pairs at 1x, three at 10x, three at 30x.

| Gate | Pass | Owner decides | Blocks |
|---|---|---|---|
| **Time**, median ratio of the pairs | up to 1.10 | over 1.10, up to 1.50 | over 1.50, or a step over its limit |
| **Memory**, process peak | up to 10.5 GB | over 10.5, up to 12 GB | over 12 GB, or out of memory |
| **Capacity**, whole task | up to 80 % of the limit; temporary disk up to 50 % | above those values | task killed, or disk over 80 % |
| **Cost** | the gate of the C2 design, with v3.10.0 times | | spent + next phase + 1.00 over 11.00 |

- The limits are **proposals to calibrate**, not measured requirements.
- A result that cannot be judged is *inconclusive*, never a pass, and blocks the next phase of C2.
- By this scale the slowdown of v3.10.0 (+13 to +24 %) needs the owner's decision. Recommendation: accept it for C2, with a bound and the cause recorded, because it buys a stronger check. Upstream is not changed.
- On AWS there is no pair and no choice of processor: the model is recorded, and the three runs give median, minimum and maximum.

## 5. Order, and what it needs

| Order | Work | Needs |
|---|---|---|
| 1 | Decide sections 2 to 4 | owner |
| 2 | Paired runner and container measurements (M2 to M5) | code and a workflow: **only after rc.8 is closed**, because they would change `main` |
| 3 | Calibration, then the comparison | free runners |
| 4 | Fix the limits, the task size and the C2 budget | owner's approval, before C2 |

M2 alone could run earlier with upstream's own benchmark, but it means starting a workflow in the upstream repository. That was not done and would need its own authorization.

The raw data and the scripts are kept, with checksums, outside the repository.
