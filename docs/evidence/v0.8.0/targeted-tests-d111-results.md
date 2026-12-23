# Targeted tests of D-111: every result

Runs 51371001007 (interrupted export) and 51371032093 (CARIN, arm64), one dispatch each at `c79b1cd`, no retry. What they show and do not show: [summary](equivalence-method-2.md).

## 1. Interrupted FHIR export: 38 scenarios, x86_64

"Reached" is where the interruption really fell, from the server's jobs and the gateway's own record, not from the plan. "natural": timed as upstream's check does.

| Proxy | Planned point | No. | Reached | Export jobs on the server | Address recorded | Completed after the restart | Most files seen | Files left at the end | Watched, s |
|---|---|---:|---|---:|---|---|---:|---:|---:|
| without | before | 1 | before | 0 | no | yes | 0 | 0 | 46 |
| without | between | 1 | between | 1 | no | yes | 2 | 2 | 150 |
| without | after | 1 | after | 1 | yes | yes | 0 | 0 | 47 |
| without | before | 2 | before | 0 | no | yes | 0 | 0 | 47 |
| without | between | 2 | between | 1 | no | yes | 2 | 2 | 152 |
| without | after | 2 | after | 1 | yes | yes | 2 | 0 | 47 |
| without | before | 3 | before | 0 | no | yes | 0 | 0 | 46 |
| without | between | 3 | between | 1 | no | yes | 2 | 2 | 152 |
| without | after | 3 | after | 1 | yes | yes | 0 | 0 | 48 |
| without | natural | 1 | before | 0 | no | yes | 0 | 0 | 46 |
| without | natural | 2 | before | 0 | no | yes | 0 | 0 | 48 |
| without | natural | 3 | before | 0 | no | yes | 0 | 0 | 48 |
| without | natural | 4 | before | 0 | no | yes | 0 | 0 | 48 |
| without | natural | 5 | before | 0 | no | yes | 0 | 0 | 48 |
| without | natural | 6 | before | 0 | no | yes | 0 | 0 | 46 |
| without | natural | 7 | before | 0 | no | yes | 0 | 0 | 48 |
| without | natural | 8 | before | 0 | no | yes | 0 | 0 | 48 |
| without | natural | 9 | before | 0 | no | yes | 0 | 0 | 46 |
| without | natural | 10 | before | 0 | no | yes | 0 | 0 | 47 |
| with | before | 1 | before | 0 | no | yes | 0 | 0 | 47 |
| with | between | 1 | between | 1 | no | yes | 2 | 2 | 150 |
| with | after | 1 | after | 1 | yes | yes | 0 | 0 | 46 |
| with | before | 2 | before | 0 | no | yes | 0 | 0 | 48 |
| with | between | 2 | between | 1 | no | yes | 2 | 2 | 151 |
| with | after | 2 | after | 1 | yes | yes | 0 | 0 | 48 |
| with | before | 3 | before | 0 | no | yes | 0 | 0 | 48 |
| with | between | 3 | between | 1 | no | yes | 2 | 2 | 152 |
| with | after | 3 | after | 1 | yes | yes | 0 | 0 | 46 |
| with | natural | 1 | before | 0 | no | yes | 0 | 0 | 48 |
| with | natural | 2 | before | 0 | no | yes | 0 | 0 | 48 |
| with | natural | 3 | before | 0 | no | yes | 0 | 0 | 48 |
| with | natural | 4 | before | 0 | no | yes | 0 | 0 | 46 |
| with | natural | 5 | after | 1 | yes | yes | 0 | 0 | 46 |
| with | natural | 6 | before | 0 | no | yes | 0 | 0 | 48 |
| with | natural | 7 | before | 0 | no | yes | 0 | 0 | 48 |
| with | natural | 8 | before | 0 | no | yes | 0 | 0 | 48 |
| with | natural | 9 | before | 0 | no | yes | 0 | 0 | 48 |
| with | natural | 10 | before | 0 | no | yes | 0 | 0 | 47 |

**Influence of the proxy, as observed**

- **None on the mechanism:** in the critical interval, two files stayed in 3 of 3 cases with it and 3 of 3 without it. No file stayed at the other two controlled points.
- **On the moment of natural interruptions, not known:** 10 of 10 fell before the export started without the proxy; 9 of 10 with it, and 1 after the address was recorded. One case of difference in ten is no evidence.
- No natural interruption fell in the critical interval, on either path: this test does not measure how often it happens.

## 2. CARIN validation on arm64: 27 repetitions

All on the same 1,600 input files (one SHA-256), validator 6.10.4, Temurin 17.0.21.1. The time limit (600 s) was never reached.

| Machine | Repetition | Result | Seconds | Peak memory of the step, MB | Lowest memory available, MB |
|---:|---:|---|---:|---:|---:|
| 1 | 1 | PASSED | 120 | 1594 | 9645 |
| 1 | 2 | PASSED | 102 | 2404 | 8836 |
| 1 | 3 | PASSED | 102 | 2014 | 9183 |
| 1 | 4 | PASSED | 106 | 2072 | 9138 |
| 1 | 5 | PASSED | 102 | 1841 | 9343 |
| 1 | 6 | PASSED | 96 | 1787 | 9395 |
| 1 | 7 | PASSED | 103 | 1975 | 9217 |
| 1 | 8 | PASSED | 96 | 1874 | 9317 |
| 1 | 9 | PASSED | 102 | 2007 | 9197 |
| 2 | 1 | PASSED | 162 | 1835 | 9513 |
| 2 | 2 | PASSED | 174 | 1890 | 9442 |
| 2 | 3 | PASSED | 161 | 1780 | 9514 |
| 2 | 4 | PASSED | 161 | 2034 | 9298 |
| 2 | 5 | PASSED | 153 | 2008 | 9283 |
| 2 | 6 | PASSED | 167 | 1714 | 9597 |
| 2 | 7 | PASSED | 155 | 2065 | 9287 |
| 2 | 8 | PASSED | 164 | 1969 | 9335 |
| 2 | 9 | PASSED | 148 | 1652 | 9667 |
| 3 | 1 | PASSED | 169 | 2210 | 9478 |
| 3 | 2 | PASSED | 162 | 1943 | 9725 |
| 3 | 3 | PASSED | 159 | 1776 | 9886 |
| 3 | 4 | PASSED | 161 | 1805 | 9840 |
| 3 | 5 | PASSED | 159 | 1972 | 9681 |
| 3 | 6 | PASSED | 165 | 1956 | 9694 |
| 3 | 7 | PASSED | 171 | 2021 | 9637 |
| 3 | 8 | PASSED | 164 | 2025 | 9623 |
| 3 | 9 | PASSED | 164 | 1932 | 9712 |

27 of 27 passed. The failure of run 51335162343 was not reproduced, and its cause stays unknown.
