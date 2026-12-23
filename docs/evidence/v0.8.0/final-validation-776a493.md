# Consolidated validation at `776a493` (D-112)

2026-12-23. One dispatch each, no retry. No AWS call, USD 0.00.

| Validation | Run | Result |
|---|---|---|
| Equivalence matrix, method 2 | 51392927533 | **passed**: 6 of 6 cases EQUIVALENT |
| Regression, v3.9.0 to v3.10.0 | 51392932321 | **failed**: 0 regressions, 1 item pending on the reference side |

The condition of D-112 for `images` with `c1_contract=true` is **not met**.

## 1. Equivalence

| Case | x86_64 | arm64 |
|---|---|---|
| scale | EQUIVALENT | EQUIVALENT |
| ci-matched | EQUIVALENT | EQUIVALENT |
| ci (functional; its data comparison is diagnostic, D-48) | EQUIVALENT, functional PASS | EQUIVALENT, functional PASS |

- No unexplained difference. No difference accepted from the catalogue of earlier runs.
- **M1:** each side's own generation passed its check. `AllergyIntolerance` again came out in three versions over the 18 sides, and in `ci-matched` x86_64 the reference and the adapted
  side generated different ones: the kind of difference that failed run 51337719009. The two architectures differed only in `AllergyIntolerance` and `Patient`, as allowed.
- **M2:** one seed, 802114622; the same 437 changed rows on all six `ci` sides.
- **Looked at by hand:** in `ci`, one prior authorization request (`PA000000003010`) is approved in some runs and denied in others with the same seed. It also happens between two runs of
  unmodified upstream (x86_64), so the rule accepts it. Why it varies was not investigated.

What this does not show: that the leftover files of the interrupted export cannot come back (the interval still exists in upstream's code), or why the CARIN validation failed once.
The three earlier matrices stay failed. It compares the adapters with upstream **outside AWS**: on AWS the status stays **NOT SHOWN EQUIVALENT**.

## 2. Regression

- Adapted side: NO REGRESSION, 0 pending. Reference side: NOT SHOWN FREE OF REGRESSION, 0 regressions, 1 pending. Same input data on every run.
- **The item:** `scale / disk_mb / lakehouse_parquet`, the size of the Parquet files, with 140 files in every run.

| Run | v3.9.0 | v3.10.0 | Control, v3.10.0 again | Item |
|---|---:|---:|---:|---|
| 51337723295 | 269.5 MB | 269.3 MB | 268.8 MB | run-to-run variation |
| 51392932321 | 269.8 MB | 269.3 MB | 269.3 MB | **pending** |

- **Why it failed:** the item is registered as a measurement, accepted only if the control differs from the v3.10.0 run. There is one control, and this time it had the same rounded value.
- v3.10.0 alone has varied by 0.5 MB, the size of this difference. That points to the single control, not to the new version. It does not prove that the version has no
  effect, and why the size varies is not known.
- The five control runs of the adapted side are reported only: the same single reference control judges both sides.

**Later (D-113):** the size difference was investigated, and five judging controls are implemented as [regression method 2](regression-method-2.md). The verdict above does not change.

## 3. Runner minutes

| Run | Jobs | Elapsed | Job minutes |
|---|---:|---:|---:|
| 51392927533, equivalence | 22 | 44 min | 397 |
| 51392932321, regression | 12 | 7 min | 57 |

Evidence of both runs (artifacts, job logs, times, checksums) is preserved outside the repository.
