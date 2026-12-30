# v0.8.0-rc.8: consolidated authorization package (proposal)

> **Superseded: rc.8 was retired on 2026-12-24 without a tag** (D-124, [record](rc8-retirement.md)). D-122 was not granted and the text in section 6.4 must not be used. Kept as history.

Prepared 2026-12-23, offline (D-118), revised with the owner's decisions (D-119, D-120). AWS cost USD 0.00. **Nothing here is authorized or has run.** rc.8 is `proposed` in `release-gates.json`: a definition, refused by
the admission check. No tag and no image exist. Equivalence on AWS stays **NOT SHOWN EQUIVALENT**. Figures are labelled measured, estimate or hypothesis.

**What is asked for later:** one candidate, on upstream v3.10.0, and two independent C1-smoke executions of it, following the
[repeatability plan](../../27-c1-repeatability-plan.md). This document adds the evidence, the checks, the money and the stop rules.

| Term | Meaning |
|---|---|
| Reference commit | `17f49f61e74a`, `main` after #124. Its [CI run](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/51439155485) passed all seven required checks |
| X8 | the candidate's commit: the merge commit of this pull request. It adds records, the `proposed` entry and the fixed Python versions of the pipeline image, with their test |
| Baseline | `tools/contract/c1-expected.json`: 534 exact values, approved (D-116) |

## 1. Technical integrity

### 1.1 Validations of v3.10.0 and what changed after them

| Validation | Commit | Result |
|---|---|---|
| [Equivalence, method 2](final-validation-776a493.md) (run 51392927533) | `776a493` | passed, 6 of 6 cases |
| [Regression, method 2](regression-51410989139.md) (run 51410989139) | `947f6bf` | passed, 0 regressions; dbt memory accepted for C1 (D-114); 79 measurements inconclusive |
| [C1 twice in local containers](c1-local-51414317898.md) (run 51414317898) | `af30e64` | passed, exact values equal; simulated, not AWS evidence |

Compared with `git diff` from each commit to the reference commit, without documents and tests:

| Part | Changed since the validations? |
|---|---|
| `upstream.lock`, `patches/`, `adapters/`, `infra/`, `lifecycle/`, `tools/inputs/` | **no** |
| `images/` | **only the way the Python versions are fixed** (0.8-106, D-120). The packages are the same: see below |
| Regression method and its workflow | since `776a493` only, and before the regression ran |
| Evidence collector, campaign controller, sanitizer, publication barrier, comparison, baseline | yes. They read or publish the results. None is copied into an image |

**Conclusion:** no later change invalidates the three validations, so none needs to be repeated. The changed tools have their own tests and mutations, and were run
on the preserved rc.7 evidence.

**The Python packages are now fixed.** pip used to take the newest indirect dependencies, and `botocore` had moved from 1.45.7 to 1.45.8. The 72 validated versions are now in `images/pipeline/constraints.txt`,
and the build fails if a package is missing, extra or at another version. [Proof](rc8-security-review.md#8-the-fixed-versions-applied-d-120), at `7f137459e3f9`, for amd64 and arm64:

- the 191 packages of the software list are equal to the validated ones, Python and Debian included, with `botocore` 1.45.7;
- 54 image checks pass (non-root user, read-only root, steps, keys); the scan has no Critical and no new High;
- two builds from zero give the same image, and a clean checkout gives the image that GitHub built.

So the functional components did not change, and equivalence, regression and the double local run are not repeated.

### 1.2 Open items

| Item | Before rc.8? | Why |
|---|---|---|
| 0.8-104 comparison, 0.8-105 barrier | done, merged | they blocked rc.8 (D-117) |
| 0.8-93 RDS version and `wal2json` | **checked in steps 6 and 8** | the default can change at any time (section 2.1) |
| 0.8-106 Python versions not pinned | **done** (D-120), and checked again in step 5 | checksums of the files stay for the work before C2 |
| 0.8-107 automation of the manual checks | no | the owner accepted them as manual for rc.8 (D-119) |
| 0.8-108 new base images, second security review | no | **mandatory before C2** |
| Billing of rc.5 to rc.7 | **step 1** | the balance depends on it |
| 0.8-08 external-access check in the audit | no | best effort in C1, mandatory for C2 |
| 0.8-09 FHIR validation and a public terminology server | no | the C1 workload does not run that validation |
| 0.8-11 watchdog reservation | no | the watchdog stays disabled |
| 0.8-101 memory by volume, 0.8-102 performance gates | no | **mandatory before C2** |

**D-114** applies to C1 only. The memory bound for this pair is in section 3.3. The size of the tasks does not change.

### 1.3 Images and vulnerabilities

Source: the `images` run 51436154733 at `20f8175`, both architectures, 2026-12-23. Nothing in the images changed between it and the reference commit.

| Image | Critical | High | Gate |
|---|---|---|---|
| **pipeline**, the only one C1 publishes | **0** | 112 | passed, no waiver |
| api | 0 | 94 | passed, no waiver; not used by C1 |
| dashboard, legacy-db | 12 and 4, all waived | 160 and 168 | passed; never deployed |

- The gate blocks Critical findings only (D-37). The 112 High findings of the pipeline are all in Debian packages: 33 have a fix, 79 have none or Debian will not fix them.
- **The 33 fixable findings are 12 CVEs, reviewed [one by one](rc8-security-review.md).** None is in CISA's list of known exploited vulnerabilities. Ten are not reachable in C1; two need code already running in
  the task or control of its environment. **Accepted temporarily** for the two executions of rc.8 (D-120, [record](rc8-accepted-vulnerabilities.md)); the base images are renewed before C2.
- The other 79 High findings receive no exception. Their detailed review, and the inspection of the embedded copies of OpenSSL, are required before C2.
- **NO-GO** for any Critical, or any High with known exploitation that applies. Checked again before the publication and before each execution.
- Perl (0.8-81): Debian still lists CVE-2026-151128 without a fixed version ([tracker](https://security-tracker.debian.org/tracker/CVE-2026-151128), read 2026-12-23). The images
  do not contain perl, and the scan finds none.
- `publish.yml` scans again before the push. A new Critical stops the publication. ECR's own scan counts differently (17 High for rc.7's image).

## 2. Operational preparation

### 2.1 PostgreSQL on RDS and `wal2json`

| Fact | Source |
|---|---|
| PostgreSQL 16.15 allows by default only `pgoutput` and `test_decoding`; others need `output_plugin_libraries` | [PostgreSQL 16.15 notes](https://www.postgresql.org/docs/16/release-16-15.html) |
| RDS offers 16.15 since 2026-08-25 and 16.16 since 2026-11-26 | [RDS calendar](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html) |
| With only the major version given, RDS picks "a recent release"; the page names no version | [RDS versions](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-versions.html) |
| The default in us-east-1 was 16.13, and rc.7 ran on it | measured 2026-12-22 |
| Whether RDS allows `wal2json` on 16.15 or later | **not found in the AWS pages read; not tested** |

| When | Check | Refusal |
|---|---|---|
| Steps 6 and 8, before each dispatch | read-only query of the default version: `describe-db-engine-versions`, engine `postgres`, version `16`, default only | 16.15 or later: no dispatch |
| In the deploy, after creation and **before any processing** | the controller reads the version RDS really created (0.8-93, implemented) | 16.15 or later: the run stops and the destroy follows |
| Before execution 2 | the default is the version execution 1 recorded | a different version: no dispatch; the pair would not run under equal conditions |

**If the default is 16.15 or later: NO-GO** until compatibility with `wal2json` is proven (D-119). No parameter, version or infrastructure is changed without authorization.

### 2.2 IAM, guardrails and contracts, reviewed offline

| Check | Result |
|---|---|
| Policies, boundary, Terraform modules, state machines and `lifecycle/` since rc.7's commit | **no change**. In `infra/`, only two approval records and a list of key sets changed |
| `tools/contract/requirements.py` on the rendered contract, with the boundary | 11 steps, 0 missing; 8 task definitions, 5 state machines, 22 role policies |
| Terraform job of the reference commit: format, validation, tests, TFLint, Checkov, IAM tests | passed |
| Last authenticated check (2026-12-22, for rc.7) | 0 mismatches |

**No IAM or infrastructure change is needed or proposed.** This review is offline: it cannot see a change made in the account. Step 6 covers that with a read-only plan, which must say `No changes`.

### 2.3 Nothing left, nothing concurrent

| Before **each** execution | How |
|---|---|
| Every registry entry is `audited-clean` | read-only; the deploy also refuses otherwise |
| No active lease | read-only; the lease is also taken with a conditional write |
| No campaign or cleanup running | GitHub runs; the `campaign` concurrency group |
| No resource with the project's tags besides the permanent ones | read-only listing |
| Watchdog `DISABLED`; `schedules_enabled = false` | read-only; the profiles in the repository |

## 3. Evidence and security

### 3.1 Collection, barrier and comparison

- The smoke stage records the exact values. `tools/contract/compare_aws.py` compares them with the 534 approved values, and the two executions with each other.
- **Tried offline on rc.7's records:** through collection, barrier and comparison they are complete, and refused only for the known reasons (upstream v3.9.0, 525 macros instead of 528).
- **Also tried in this review:** the gate of execution 2 on rc.7's records *after* the barrier. It accepts them. With the audit records withheld it refuses.
- **Not yet proven:** the new collection has never run in AWS. Execution 1 is its first real proof.
- **EEF:** all 58 required indicators, the sealed package and its checksums. A missing required indicator makes the run a failure, even if the workload passed.

### 3.2 Failures of collection or publication

| Failure | Effect on evidence | Effect on destroy, cleanup and audit |
|---|---|---|
| The collection of a record fails | recorded as an error; the comparison is inconclusive | none |
| The barrier cannot sanitize or check a stage's records | withheld, with a notice; only the job records the cleanup needs are kept | none (ADR 0016; tests `d117`) |
| The export fails | evidence incomplete, the run is not a success; the evidence bucket is kept | destroy and audit still run |

Originals: downloaded to an owner-only folder outside the repository, with checksums, and sealed. Only sanitized content is published.

### 3.3 Result of each execution

| Result | When | Execution 2 |
|---|---|---|
| **Approved** | every stage passed; 58 of 58 indicators; `audited-clean`; comparison `equal`; memory within the bound | may be considered |
| **Rejected** | the workload failed, a value is `different`, or the memory bound is exceeded | **no** |
| **Inconclusive** | the run did not finish, evidence is missing or withheld, a task was retried, or a fixed condition changed | **no** |

- **Memory bound (D-114):** `dbt-build` at most 1.5 times rc.7's 2,574.5 MB, that is 3,861 MB. The local runs reached 2,883 and 3,036 MB. The task has 16 GiB. An out-of-memory kill is a rejection.
- **The pair:** *repeatable* if both are approved and equal to each other; *not repeatable* if both finished with complete evidence and a value differs; otherwise *inconclusive*.
- Times, memory within the bound, CPU and file sizes are reported and never required to be equal.
- Two equal executions show repeatability of this smoke profile. They do not show equivalence at scale, performance or production readiness.

## 4. Finance

Gross list prices; no credit is deducted. No cap changes.

| Item | USD |
|---|---:|
| Global budget; global reserve; C2 cap (all unchanged) | 50.00; 15.00; 11.00 |
| C1 cap | 4.00 |
| Booked, rc.1 to rc.7 (estimates; rc.5 to rc.7 not yet billed) | 1.02 |
| **Balance, and the proposed cap of rc.8** | **2.98** |
| Operational reserve, never used to start work | 0.30 |
| Budget of execution 1; new work stops at | 2.68; 2.41 |
| Budget of execution 2 if execution 1 is booked at 1.08; new work stops at | 1.60; 1.44 |

### 4.1 Estimate for v3.10.0

The cost follows the hours the databases and endpoints exist, not the workload. The task sizes, databases and inputs are the same as rc.7's. rc.7 took 0.461 h, of which its three state machines
took 846 s. Even if `dbt-build` took twice as long, it would add about 2 minutes, or USD 0.02. The rate is USD 0.413 an hour, contingency included.

| Scenario | Hours of each execution | Both, USD | With the reserve | Within 2.98? |
|---|---|---:|---:|---|
| **Expected** (hypothesis: like rc.7, up to 0.6 h) | 0.46 to 0.60 | 0.38 to 0.50 | 0.68 to 0.80 | yes |
| **Conservative** (the controller's planning figure) | 3 h, USD 1.08 each | 2.16 | 2.46 | yes |
| **Failure** of execution 1 at the limits of its jobs; no execution 2 | 3 h 40 min | 1.51 | 1.81 | yes |
| Execution 1 at the proposed 2 h, then execution 2 at the limits of its jobs | 2 h, then 3 h 40 min | 2.34 | 2.64 | yes |
| Both at the limits of their jobs | 3 h 40 min each | 3.03 | 3.33 | **no** |

**The last line is why a stricter limit is proposed.** The controller lets execution 1 last up to 5 h and books it at USD 1.08 plus 0.10 for each hour over three, which is lower than the full rate.
**Approved (D-119): no execution 2 if execution 1 took more than 2 h** from the start of the deploy to the end of the destroy (four times rc.7). The cumulative gate stays: what was spent, the conservative cost of
the next execution and the USD 0.30 reserve must fit the balance. For that sum, execution 1 counts as the highest of the controller's figure, USD 0.413 an hour and the bill, if known.

### 4.2 Bill of rc.5 to rc.7

1. **When:** at least 24 hours after the last run (rc.7 ended on 2026-12-22, about 21:00 Brasília time); 48 hours is safer.
2. **How:** the owner opens *Billing and Cost Management, Bills*, December 2026, charges by service, and reads the gross amounts. This page is free. **Cost Explorer is not opened or queried.**
3. **Calculation:** subtract the [reading of 2026-12-21](billing-2026-12-21.md) (RDS USD 0.37 for 10.478 instance-hours, Secrets Manager 0.03, Fargate 0.01, S3 0.01). About 2.3 new instance-hours are expected (estimate).
   The Identity Center key is outside the project (D-100).
4. **Record:** one group, rc.5 to rc.7, in `cost/campaign-ledger.json`, provisional until the month closes. The bill cannot separate the three.
   **Corrected on 2026-12-24:** the entry waits until rc.8 is closed, because a ledger change after X8 refuses the candidate. The [preliminary reading](billing-2026-12-24.md) is recorded there: USD 0.15 billed against 0.50 booked; cap unchanged.
5. **Effect:** they are booked at USD 0.50. A lower bill changes nothing: the booked figure stays. A higher one reduces the balance and the cap of rc.8 before step 2.

## 5. The experiment

- One candidate, one image digest, the same inputs, settings and contract. Two deployments, each created, removed and audited on its own.
- **No additional attempt, automatic or manual, without authorization** (D-118, D-119). A lost execution is not compensated by another one.
- **Repetition inside a run:** the state machines repeat a failed task up to two times, as in rc.1 to rc.7 (rc.7 used none). Kept without change (D-119). A run that used it is **inconclusive** for
  repeatability, and execution 2 does not start.
- The two results are compared with each other and with the baseline. Repeatability observed in two runs is neither general equivalence nor statistical significance.

### 5.1 Gate before execution 2

"Controller" means the preflight refuses by itself. "Manual" means Claude checks and presents it, and the owner decides (accepted in D-119; automation in backlog 0.8-107).

| # | Condition (all required, D-119) | Checked by |
|---|---|---|
| 1 | Execution 1 fully successful | controller |
| 2 | No task repeated | **manual** (the comparison refuses it) |
| 3 | All 534 baseline values equal; `dbt-build` memory within the bound | **manual** |
| 4 | RDS version recorded by execution 1 compatible, and still the default | **manual**; the deploy checks the created version again |
| 5 | Required evidence complete, checksums match, nothing withheld, no identifier published | controller for completeness; **manual** for the rest |
| 6 | Destroy, audit and the independent read-only audit clean | controller; **manual** for the independent audit |
| 7 | Registry `audited-clean`; lease released; no other campaign or cleanup | controller and **manual** |
| 8 | Execution 1 took at most 2 h | **manual** (the controller allows 5 h) |
| 9 | Balance covers the conservative cost of execution 2 and the USD 0.30 reserve | controller, and **manual** with the higher figure |
| 10 | No new security block: no Critical, no High with known exploitation that applies | **manual** |
| 11 | Same commit, digest, inputs and settings; guardrails `No changes` | **manual** |
| 12 | The owner's specific authorization for execution 2 | owner |

Any "no" ends the sequence. A correction means a new candidate, and the pair starts again.

### 5.2 Steps, each only if the one before succeeds

| Step | Action | Who |
|---|---|---|
| 1 | Read the bill of rc.5 to rc.7 (section 4.2) | owner reads, Claude records |
| 2 | Merge this pull request (X8). On X8: seven checks, the four lifecycle simulations (fake cloud), `prepin.py` | owner merges, Claude checks |
| 3 | Records pull request: rc.8 `authorized` at X8, cap, both manifests, the decision row | Claude prepares, owner merges |
| 4 | Tag `v0.8.0-rc.8` on X8; `publish.yml` once, pipeline image | the tag by the owner, or Claude if authorized; `aws-publish` approved by the owner |
| 5 | Digest records; security [revalidation](rc8-accepted-vulnerabilities.md#3-revalidation) before the publication; no Critical, SBOM and provenance verified; **packages compared with the validated image** and DuckDB extensions with the recorded ones: any difference goes back to the owner | Claude prepares, owner merges |
| 6 | Go/no-go, read-only: sections 2.1, 2.2 and 2.3, admission, finance, security revalidation | Claude, in the owner's read-only session |
| 7 | **Execution 1**, dispatched once; evidence; comparison; independent audit | dispatch by Claude, `aws-campaign` approved by the owner |
| 8 | Gate (section 5.1), presented to the owner | Claude presents, owner authorizes execution 2 or stops |
| 9 | **Execution 2**, dispatched once with the run of execution 1; evidence; audit | as in step 7 |
| 10 | Comparison of the pair, sealed originals, report; the bill when it arrives; rc.8 `consumed` | Claude |

Between the executions, no change is merged into `main`.

### 5.3 Stop rules

| Event | What happens |
|---|---|
| Any check, scan, admission or go/no-go fails | no dispatch |
| Any failure in an execution | export, destroy and audit still run; no new attempt; no execution 2 |
| Projected cost at 90 % of the run's budget | the controller starts no new work and removes everything |
| The audit is not clean | `cleanup.yml`, plan and then execute, only for that deployment and under the conditions of D-104; otherwise the owner decides |
| A secret or identifier in something published | everything stops; the owner is told at once, without the value |

**Presence:** each dispatch only with the owner available until its audit ends.

**Never in this package:** a third execution, C2, C3, release v0.8.0, IAM or infrastructure changes, the watchdog, schedules, paid billing queries, higher caps.

## 6. Consolidated operational authorization (proposal)

### 6.1 Fewer interventions, same gates

One authorization covers steps 2 to 8. Execution 2 keeps its own. Claude goes from one step to the next without a new request while every success condition holds, and stops at the first that does not.

| Kept, always the owner's | What no longer needs a separate request |
|---|---|
| Every merge: this pull request, records, digest, final report | preparing the next records after a success |
| Environment approvals: `aws-publish` once, `aws-campaign` once for each execution | the tag on X8, if delegated in the authorization |
| Opening the read-only session | the read-only checks of the go/no-go and the independent audit |
| The authorization of execution 2 | dispatching the simulations, the publication and execution 1 |

### 6.2 Time

Estimates. Bases: rc.7's publication (13 min) and campaign (31 min), CI (8 min) and the simulations (5 min), all measured in GitHub. They assume that the owner answers at once.

| Step | Expected, min | Owner |
|---|---:|---|
| 1. Bill of rc.5 to rc.7 | 10 | **present**: reads the console |
| 2. Merge, CI, simulations, pre-pin check | 12 | **merge** |
| 3. Records of the authorization | 12 | **merge** |
| 4. Tag and publication | 17 | **approves** `aws-publish` |
| 5. Package comparison and digest records | 12 | **merge** |
| 6. Go/no-go | 12 | **opens** the read-only session |
| 7. Execution 1 | 31 | **approves** `aws-campaign`; reachable until the audit ends |
| 7. Evidence, comparison, independent audit | 15 | reachable |
| 8. Gate | 10 | **decides** on execution 2 |
| 9. Execution 2 | 31 | **approves** `aws-campaign`; reachable until the audit ends |
| 9 and 10. Evidence, comparison of the pair, report | 40 | **merge** of the report |
| **Total** | **about 3 h 20 min** | 10 short actions |

- **Plan for 5 h**, with room for waits. Each execution can last up to 3 h 40 min at the limits of its jobs; the 2 h rule then prevents execution 2.
- The AWS part is about 1 h of the total. Steps 1 to 5 can be done on an earlier day.

### 6.3 Where it is safe to stop

| Moment | Safe to pause? |
|---|---|
| After any of steps 1 to 6 | **yes**, nothing is running. The go/no-go is repeated when the work resumes |
| During an execution | **no pause.** To stop, cancel the run in GitHub: export, destroy and audit still run. Wait for the clean audit |
| Between execution 1 and execution 2, after the clean audit | **yes**. Conditions 4, 7, 10 and 11 of the gate are checked again on resuming |
| The owner has to leave during an execution | Claude starts nothing new; the run ends and cleans up by itself; the gate waits |

### 6.4 Text of the authorization (draft, not in force)

Revised on 2026-12-24. **Nothing here is authorized until the owner sends it.** The contingency cleanup was approved as part of this proposal (D-121), and so was the reuse of the four simulations. The operational authorization will be D-122.

> I authorize candidate v0.8.0-rc.8 for C1-smoke at commit `d4efbfed37ab443639313e5402805e25d7c2a6e1`, with a cap of USD 2.98, valid until [DATE]:
>
> 1. the records pull request, which I merge;
> 2. the tag v0.8.0-rc.8 on that commit, created by Claude after the merge;
> 3. **one** publication of the pipeline image, with the security revalidation before it and the comparison of the packages after it;
> 4. the read-only AWS checks of the go/no-go, in the session I open;
> 5. **execution 1, once**, with me available until its audit ends; then its evidence, comparison and independent read-only audit;
> 6. only if the audit is not clean: `cleanup.yml` for this deployment alone, plan and then execute, under the conditions of D-104: a valid plan, only the deployment's own resources, a free or expired lease (never taken by force), no other
>    cleanup or campaign running, and the independent audit afterwards. Otherwise Claude tells me at once and waits.
>
> Claude stops at the first condition that fails, including an RDS default of 16.15 or later. Execution 2 needs my specific authorization after the gate of section 5.1. No other attempt, no IAM or infrastructure
> change, no Cost Explorer query, no watchdog or schedule, no C2 or C3. NOT SHOWN EQUIVALENT stays.

| Changed in the review | Why |
|---|---|
| The full commit instead of "X8", and an end date | no ambiguity; an old authorization does not stay open |
| Who creates the tag | the earlier text did not say, and step 4 left two options |
| **The contingency cleanup** | it was in the stop rules (5.3) but not in the text. After a failed audit, Claude would have had to wait for a new authorization while resources cost money |
| The evidence and the independent audit after execution 1 | they are AWS reads too, and were only implied |
| A fixed cap instead of "or the lower balance" | the cap is part of the commit and cannot be lowered without a new one. The [preliminary bill](billing-2026-12-24.md) does not require it |

**Already done** ([record](rc8-early-simulations.md)): the four simulations on this commit, the pre-pin check and a rehearsal of the records. Steps 1 and 2 of section 5.2 are reduced to the second reading of the bill and one
repetition of `prepin.py`. In section 6.2 this saves about 10 minutes (estimate).

## 7. Decisions

**Decided (D-119):** the 2 h limit with the cumulative gate; the state machines unchanged, any repetition inconclusive; cap of USD 2.98 at most; the manual checks and the 12 conditions; NO-GO from RDS 16.15.

**Decided (D-120):** the fixed Python versions, applied; the temporary acceptance of the 12 CVEs, for the two executions of rc.8 only.

**Still needed, each a separate act of the owner:** the merge, the bill of rc.5 to rc.7, the operational authorization (section 6.4) and, after the gate, the authorization of execution 2.

The preparation effort is in the [effort record](effort-record-rc8.md).
