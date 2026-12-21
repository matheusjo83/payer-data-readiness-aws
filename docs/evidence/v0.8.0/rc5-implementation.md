# v0.8.0-rc.5: offline implementation of 0.8-76, 0.8-77 and 0.8-83

Recorded 2026-12-21, branch `rc5-fixes`, on the owner's instruction of the same day to go on offline with rc.5 as
proposed ([design](rc5-design.md), option A in sections 2 and 3). Nothing is applied, tagged or published. **NOT SHOWN
EQUIVALENT unchanged.** The open decisions of the design's section 6 (items 3 and 4) are still open.

## 1. Changes

| Defect | Change |
|---|---|
| 0.8-76, 0.8-83 | `pdr-step` runs each step in a fresh working copy (`PDR_WORK_DIR`). The copy is made writable, mount points are linked and never copied. An existing directory that is not an earlier copy is refused and kept |
| 0.8-76, 0.8-83 | pipeline image: `/scratch` owned by 10001, mode 0700; `VOLUME` for `/scratch` and both key directories; `PDR_WORK_DIR=/scratch/upstream`, `PDR_RESULTS_DIR=/scratch/results`. API image: `VOLUME` for its key directories |
| 0.8-83 | an unwritable result directory now fails with exit 2 and a message, not a traceback |
| 0.8-77 | cleanup role: `EvidenceVersionReads`, `s3:GetObjectVersion` on `pdr-<env>-*-ev-*/evidence/*` only. Inline policy size checked by the module test (limit 10,240) |
| 0.8-84 | both mutation runners refuse an `--only` name that matches nothing (exit 2). Found here: the first run of the new mutations reported "0 of 0 detected" with exit 0 |

## 2. Tests

| Test | Result (measured, agent's machine) |
|---|---|
| Unit suite | OK; the two `expectedFailure` contracts of 0.8-76 and 0.8-77 now pass as plain tests, and their reproductions are removed |
| New contracts | steps in a working copy under a writable mount; volumes declared and owned by 10001 |
| `pdr-step` working copy | 7 new tests: read-only source untouched, retry, refusal, overlap, mount links, unwritable `/scratch` |
| IAM | matrix 485 rows, 0 mismatches; `terraform test` 28 of 28 in the module; snapshot re-rendered |
| New IAM mutations | 4 of 4 detected (removed, any campaign object, any key, deploy role) |
| `tools/terraform/check.sh` | exit 0 (Checkov 128 passed, 0 failed) |
| Integrity | 36 registers, 0 problems: lease 164, IAM 81, unittest 590, terraform 77 |

**Simulation with the read-only root** (`bwrap`: root read-only, only `/scratch` writable, uid 10001, the pinned and
patched upstream). It is a simulation, neither the image nor Fargate:

| Case | Result |
|---|---|
| `synthea`, staged inputs, population 3 | exit 0, `/scratch/results/synthea.json` |
| `views` (writes `dbt/macros`) | exit 0; the source tree unchanged |
| `/scratch` not writable | exit 2: "working copy not made ... result not written", no traceback |
| `dbt` | not proven: needs PostgreSQL (the earlier `dbt parse` in a copy passed) |

**The built images** (`images` run 50897166850, dispatched on this branch at `75c8635`, amd64 and arm64): every smoke
check passed on both architectures, including the two new ones. With a read-only root, `pdr-step views` ran in the working
copy under `/scratch` (owned by 10001, mode 700, from the declared volume). With a root-owned `/scratch`, the step exited 2.
The run failed afterwards only in Grype, on perl (0.8-81), as expected. Measured on GitHub-hosted runners with Docker. On
Fargate the volume ownership is still the documented behaviour, not measured.

## 3. Financial reconciliation, read only (2026-12-21)

Only free calls were made: `budgets:DescribeBudgets`, `budgets:DescribeBudgetPerformanceHistory` and
`freetier:GetFreeTierUsage`, with the owner's session. No Cost Explorer query (paid; 0.8-05).

| Source | Figure | Class |
|---|---|---|
| Both budgets (USD 50 a month), December | actual **USD 0.00**, forecast USD 0.715 | measured, **net**: the budgets include credits, refunds and discounts |
| Free tier | only "Always Free" usage listed (Lambda, Step Functions, KMS, SNS, SQS, CloudWatch, Glue), all far below the limits | measured |
| Project records | rc.1 0.01, rc.2 0.01, rc.3 0.25, rc.4 0.25 (booked); C1 balance about USD 2.48 | estimate |

Reading: a net USD 0.00 after four campaign attempts with RDS and Fargate points to credits covering the charges.
**Hypothesis**, not checked. Under the project rules credits are never assumed: the records keep the gross estimates. The
gross amounts per service are on the Bills page of the Billing console, free, but they need the owner's console session.
Until then the C1 balance stays about USD 2.48 against a USD 2.48 estimate. **No margin; the owner's decision is still
needed** (design, section 6, item 4).

## 4. Still needed before rc.5

1. Merge of this work after #92, through the pull request's CI.
2. The `images` workflow green on the tagged commit (today it fails only on 0.8-81).
3. 0.8-81 (perl): the owner's choice.
4. The C1 allocation or the gross billed amounts.
5. The operational package, under authorization: guardrails plan and apply, IAM simulation, rc.5 records, tag,
   publication. Then O-3, go/no-go and C1.
