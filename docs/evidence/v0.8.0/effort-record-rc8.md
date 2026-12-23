# Effort record: preparation of rc.8 (D-118 to D-120)

EEF effort record, 2026-12-23, UTC. Labels: **measured** (git, GitHub, logs), **estimate**, **not measured**. Wall-clock times include waiting for CI and for the owner.

| Item | Value | Label |
|---|---|---|
| Reference commit merged | 21:11 | measured |
| Its CI, seven required checks | 7 min 52 s | measured |
| First version of the package written | 21:21 | measured |
| Draft pull request #125 opened | 21:27 | measured |
| Review of D-119 written | 21:37 | measured |
| Machine time: local build of the image, uncached layers | 1 min 43 s | measured |
| Machine time: lifecycle simulation tests, 9 in parallel | 1 min 24 s | measured |
| `images` run, amd64 and arm64 in parallel | 5 min 9 s and 6 min 35 s | measured |
| Machine time: two builds from zero, in parallel | 2 min 31 s | measured |
| Owner's decisions in this preparation | 3 (D-118 to D-120); D-119 was sent twice, the first time incomplete | measured |
| Engineering time and AI time | not separated | not measured |
| AWS cost | USD 0.00 | measured: no AWS call |

**Rework:** one group of tests did not run at first, because its output file had the name of a folder; one test module passed a time limit set by the session and was run again in parts; the first local
build did not start, because the upstream copy must be inside `.build/`; the requirements entry of rc.8 was missing and was found by the admission check.

**Not repeated:** the equivalence matrix, the regression and the double local run of C1. Nothing they depend on changed.

**Found by the preparation:** the unpinned Python packages, the checks that the gate of execution 2 does not make, and the two runs that would not fit the balance at the limits of their jobs.
