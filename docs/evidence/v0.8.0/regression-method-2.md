# Regression method 2: measurements judged by five controls (D-113)

2026-12-23. Offline; no AWS call, USD 0.00. **The rule was fixed before its first run.** No recorded verdict changes: the regression 51392932321 stays failed.

## 1. What this shows

- The 0.5 MB of run 51392932321 is ordinary variation: both versions span the same sizes, and in the files that can be compared only the order of the rows differs (section 2).
- **Method 1 had hidden a real change.** In v3.10.0 the peak memory of `dbt build` is about 20% higher. It was accepted as "run-to-run variation" because the control varied (section 3).
- With method 2 the next regression will most probably be **blocked by that memory change**, until the owner decides on it.

## 2. The size of the Parquet files

| Version (reference side, x86_64) | Runs | Smallest, MB | Median, MB | Largest, MB |
|---|---:|---:|---:|---:|
| v3.9.0 | 7 | 268.9 | 269.5 | 270 |
| v3.10.0 | 14 | 268.8 | 269.3 | 270.1 |

Compared between the previous version, v3.10.0 and its control in run 51392932321 ([data](regression-method-2/parquet-comparison.json)):

| Checked | Result |
|---|---|
| Files per table, DuckLake metadata, whole lakehouse | equal; only `_quality_metrics` differs, in rows kept inside the catalog |
| Schemas, compression, encodings and row groups, 46 exported gold relations | equal |
| Row counts | equal, except `quality_history` |
| Logical content | equal in 41 relations. The other five hold times and quality readings: `cdc_latency`, `cdc_slot_lag`, `load_reliability`, `quality_history`, `quality_runs` |
| Order of the rows, in those 41 | differs in every relation whose file size differs, **also between two runs of v3.10.0** |
| The same rows written again in one order (26 relations over 20 kB) | **the same size to the byte**, in the three runs |

Compression depends on which rows are neighbours, so another order gives another size.

Limits: the lakehouse's own files were not kept. The comparison uses the gold relations as exported, about 36 of 269 MB, with the compression and row groups of the export. For the bronze and
silver files, the largest part, the same cause is likely and not shown. What makes the order vary (parallel execution is the likely reason) was not investigated.

## 3. The memory of `dbt build` in v3.10.0

Peak memory of the process, MB, preserved 1x runs:

| Step | Side | Version | Runs | Smallest | Median | Largest |
|---|---|---|---:|---:|---:|---:|
| `dbt_build` | reference | v3.9.0 | 7 | 2200.5 | 2318.4 | 2540.8 |
| `dbt_build` | reference | v3.10.0 | 14 | 2611.7 | 2843.7 | 3098.9 |
| `dbt_build` | adapted | v3.9.0 | 9 | 2328.9 | 2527.5 | 2973.8 |
| `dbt_build` | adapted | v3.10.0 | 22 | 2806.3 | 3015.85 | 3335.4 |
| `dbt_rebuild` | reference | v3.9.0 | 7 | 2307.5 | 2350.1 | 2538.2 |
| `dbt_rebuild` | reference | v3.10.0 | 14 | 2551.5 | 2858.8 | 3021.3 |
| `dbt_rebuild` | adapted | v3.9.0 | 9 | 2422.1 | 2514.3 | 2654.9 |
| `dbt_rebuild` | adapted | v3.10.0 | 22 | 2763.6 | 3082.85 | 3286 |

- For `dbt_rebuild`, and for `dbt_build` on the reference side, every run of v3.10.0 is above every run of v3.9.0. No other measurement common to both sides moves this consistently.
- **Likely cause, not proven:** the only files of upstream's dbt project that differ are the rewritten test `assert_fhir_references_resolve.sql` and its new macro `fhir_reference_contract.sql`.
  They check every reference of the FHIR resources per server. No experiment isolated them.
- **Effect here:** the pipeline task has 16 GB; the largest peak measured is 3.3 GB. How it grows with the volume was not measured, and matters for C2.

## 4. The rule

Only for the items registered as measurements in `tools/regression/explained.json`: times, memory, processor use and file sizes. Data, counts, quality, behaviour, the slot gate and the clock columns
keep their exact rules, and no result of this rule can excuse them (tested).

**Runs.** Each side has one run of v3.9.0, the evaluated run of v3.10.0 and five controls of v3.10.0, each on its own machine. Commit, workflow run, locks, inputs, architecture and number of processors must
be equal; two runs on one machine, or a run without a record, block. The processor model, system image, memory and Python patch version are recorded and reported, because GitHub chooses the machine.

**Distribution.** For the five controls: minimum, median, maximum, median absolute deviation and standard deviation.

**Gap.** How far the v3.9.0 run lies outside all six v3.10.0 runs, as a ratio, in units of the controls' own spread, log(maximum / minimum). Zero if it is inside their range.

| Class | Condition | Blocks |
|---|---|---|
| Natural variation | v3.9.0 is inside the observed range on every side | no |
| Measurable change, adverse | worse on both sides with gaps over 0.5; or on one side over 3 | **yes**, until the owner accepts it with a bound |
| Proven regression | worse on both sides, both gaps over 1: repeated on two independent sets of machines | **yes**, the same |
| Measurable change, favourable | the same conditions, better | no, reported |
| Inconclusive | outside the range, below those limits | no, listed; it is not a pass |
| Inconclusive, evidence missing | a run, a value or a condition is missing | **yes** |

- One control that differs decides nothing. One slow or fast evaluated run is not taken for the version, if the five controls do not show it.
- A ratio, because a difference fails: if everything becomes five times slower, the spread grows five times too and hides it.
- The container readings are polled about once a second and miss peaks: v3.9.0 gave 31 MB once and about 46 MB six times. There a change must also be over twice. A reading may be absent only
  if its step took under 5 s.
- "Proven" means repeated and larger than chance here. It does not name the cause.
- **An accepted change** needs an entry in `accepted_changes` with one metric, an upper bound and a decision number. It is reported as accepted, never as natural. The list is **empty**.

**A choice for the owner's review:** each side is measured against its own five controls. The adapted side's five already ran, for information only (D-53); now they judge measurements. Its times
cannot be compared with the reference's: the platforms differ. All other differences are still judged against reference control 1.

## 5. What the rule does, on preserved runs

36 runs of v3.10.0 (22 adapted, 14 reference), x86_64. Two thousand times, seven runs per side were drawn, one of them playing the previous version ([data](regression-method-2/calibration-pool.json),
[result](regression-method-2/calibration.json); `python tools/regression/measurements.py calibrate --pool FILE --draws 2000`).

**No change present:** 11% of the draws were blocked by chance, 1.6% with a "proven regression". On average 79 measurements were natural and 62 inconclusive.

**A worsening added to the six runs of v3.10.0: how often it was found**

| Measurement | +2% | +10% | +20% | +50% | x2 | x3 |
|---|---:|---:|---:|---:|---:|---:|
| Total time | 0% | 0% | 2% | 28% | 90% | 100% |
| Time of `dbt build` | 0% | 0% | 2% | 32% | 90% | 100% |
| CDC latency, p95 | 0% | 0% | 1% | 8% | 45% | 96% |
| Peak memory of `dbt build` | 0% | 10% | 73% | 100% | 100% | 100% |
| Free memory during `dbt build` | 4% | 100% | 100% | 100% | 100% | 100% |
| Size of the Parquet files | 100% | 100% | 100% | 100% | 100% | 100% |

**Limits of five controls**

- With one more run of the same version, chance alone puts it outside the range of six in 2 of 7 cases per side. That is why "outside the range" is inconclusive and not a change.
- Times on shared machines vary by half. **A slowdown under about two times is mostly not found.** Memory and file sizes are much sharper.
- v3.9.0 has one run per side. One unusual run of it can imitate or hide a change.
- About 140 measurements are judged together, and they are not independent: a slow machine moves many at once.
- The limits 0.5, 1, 3 and 2 were chosen with these same runs, so the real rate of false alarms can be higher.

**Rehearsal** with preserved runs of several workflow runs, not a verdict: 2 proven regressions, both the memory of section 3; 63 inconclusive, 4 favourable, 73 natural. With all pairs of preserved v3.9.0
and v3.10.0 runs, 90% of the draws are blocked, nearly always by that memory.

## 6. Tests

`tests/test_regression_measurements.py` (required in the CI): a threefold and a fivefold slowdown while the controls vary by half, which method 1 accepted; a regression of one side only; a change that starts
from zero; less free memory; a missing, negative or infinite value in each of the seven runs; four controls; a machine used twice; another commit; an entry over its bound, for another metric or without a decision.
Positive cases: the numbers of run 51392932321, equal values, one unusual evaluated run.

**History:** the four reports of runs 51337723295 and 51392932321 were computed again with the changed program and are identical, under method 1.

## 7. The equivalence matrix

Nothing it uses changed after `776a493`: the changes are in `tools/regression`, its workflow, tests and documents. It is not repeated.
