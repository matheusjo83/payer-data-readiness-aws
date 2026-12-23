# Targeted tests: results, and method 2 of the equivalence matrix (D-112)

Every result of both tests, scenario by scenario: [tables](targeted-tests-d111-results.md).

2026-12-23. No AWS call, USD 0.00. No recorded verdict changed; **NOT SHOWN EQUIVALENT** stays.

## 1. Interrupted FHIR export: run 51371001007, commit `c79b1cd`

One dispatch, no retry. 38 of 38 scenarios valid: each interruption happened where intended and each interrupted export completed after the restart.
The job is red because files were left over, as designed.

| The gateway stopped | Without the proxy | With the proxy |
|---|---|---|
| Before the server received the export | 0 files, 3 of 3 | 0 files, 3 of 3 |
| **After the export started, before its address was recorded** | **2 files, 3 of 3** | **2 files, 3 of 3** |
| After its address was recorded | 0 files, 3 of 3 | 0 files, 3 of 3 |
| Timed as upstream's check does | 10 of 10 before the export started | 9 before it started, 1 after the address was recorded; 0 files |

- **Shown:** on the real FHIR server, an interruption in that interval leaves two files, and they are still there after 150 s. Our proxy is not needed for it: the unmodified gateway code does it.
- **Not shown:** that this happened in run 51335162343. The number of files is the same; its logs were not kept. None of the 20 natural interruptions fell in the interval.
- **Open:** whether the proxy makes it more likely. 1 against 0 in 10 says nothing.
- In 19 of the 20 natural interruptions there was nothing to clean: upstream's check can pass without exercising the cleanup.

## 2. CARIN validation on arm64: run 51371032093, commit `c79b1cd`

One dispatch, no retry. **27 of 27 repetitions passed**, on three machines, with the same input files.

| Machine | Seconds per repetition | Peak memory of the validator, MB | Lowest memory available, MB |
|---|---|---|---|
| 1 | 96 to 120 | 1594 to 2404 | 8836 |
| 2 | 148 to 174 | 1653 to 2065 | 9283 |
| 3 | 159 to 171 | 1777 to 2210 | 9478 |

The failure did not come back, so its cause **stays unknown**. If the repetitions were independent, the rate would be under about 11% (95% bound); on one machine they are not fully so.
The machines had at least 8.8 GB free, so these runs say nothing about a lack of memory.

## 3. Method 2

`tools/equivalence/method.json` holds the versions. A run records its version; the comparison judges it by that version and refuses to mix them.

| | Change | Checked, and fails the case |
|---|---|---|
| M1 | Unmodified upstream generates the Synthea data once per architecture; the three sides use the same bytes | Each side still generates its own first. Every file must equal the shared one, except the two known to vary, which must have the same number of resources; what varied is recorded, by field. A missing record, a damaged archive or other files used also fail |
| M1 | The two architectures are compared apart | Only `Patient` and the two varying files may differ; `Patient` must have the same IDs |
| M2 | `ci` uses upstream's own change command with one seed per run, recorded | The rows changed in the database must be the same on every side: table, key, kind of change and new values. Timestamps are left out, because the changes keep the wall clock |
| M3 | Validator messages with equal counts are compared in one order | Content, counts, repetitions, severities and any other order are compared as before |

Limits: with M1 a problem in the *values* of the two varying files is reported and does not fail. A run across midnight UTC may fail M2, visibly. `ci` keeps its role: a
functional test whose data comparison is diagnostic (D-48).

### Evidence for the design

- 54 sides of the three matrices: per architecture, only `AllergyIntolerance` (five versions) and `CarePlan` (three over both architectures) vary, always with 700 and 1,699 resources.
- 18 `ci` sides: the 10 requests that earlier scenarios write before the changes are the same on every side, so a seed selects the same rows.

### Tests

- M1 with two real generations of upstream's own script: one of 700 allergies differed, in the severity of its reactions; recorded, and replaced by the shared bytes.
- M2 with PostgreSQL 16 and upstream's own generator and simulator: the same seed changed the same 460 rows although the timestamps before the changes differed; another seed changed others.
- Negative tests, required in the CI (`equivalence-method`): 13 broken conditions, each fails the case; a changed, missing or repeated resource; a damaged archive; every single value of a
  validator report changed; messages missing, added, repeated or replaced.
- **History:** the new program was run on the 18 recorded cases of the three matrices. All 18 verdicts are identical, under method 1. Asked to judge them as method 2, it refuses.

First matrix with method 2: [6 of 6 cases EQUIVALENT](final-validation-776a493.md).

## 4. Runner minutes and time

| Run | Jobs | Elapsed | Job minutes |
|---|---:|---:|---:|
| 51371001007, export | 3 | 29 min | 58 |
| 51371032093, CARIN | 4 | 40 min | 104 |

Runner minutes are machine time. Engineering time: the work log of the day keeps the times of the assistant's steps (D-111 from 11:54, dispatch at 12:37, Brasília); this is elapsed time, with
waits, **not hours worked**. The owner's hours and the assistant's cost were not measured.

Evidence of both runs (artifacts, job logs, times, checksums) is preserved outside the repository.
