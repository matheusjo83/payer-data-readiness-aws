# v0.8.0-rc.6: consolidated authorization package (proposal)

Prepared 2026-12-22, offline. **Nothing here is authorized or has run.** The candidate's commit is **X6**, the merge commit of #113.
rc.6 is `proposed` in `release-gates.json`. Equivalence stays **NOT SHOWN EQUIVALENT**. Steps follow the
[rc.5 package](rc5-authorization-package.md); only what differs is repeated here.

## 1. What changes from rc.5

| Area | Change |
|---|---|
| Workload | 0.8-24 (inputs through S3), 0.8-91 (provider keys), 0.8-92 (dbt's summary): [review](c1-contract-review.md) |
| Tools | the mutation runner (#111) and urllib3 2.8.1 (#110, security fixes) |
| IAM, guardrails | **no change, no apply**. `lifecycle/` and the guardrails root are the ones applied from `6f98ba2` |
| Workflows | no change; templates and active copies keep their SHA-256 |
| Database | no change: PostgreSQL 16, AWS's default minor version |

## 2. Admission

| # | Condition | State |
|---|---|---|
| A1 | The review and the contract run approved by the owner, #113 merged | pending |
| A2 | Required CI green on X6 | after the merge |
| A3 | `images` on X6 (amd64, arm64): build, smoke, SBOM, no blocking Critical | after the merge; run once on the branch before it |
| A4 | The four lifecycle simulations on X6 | after the merge (fake cloud, no AWS) |
| A5 | `prepin.py --version v0.8.0-rc.6`: may be pinned | after A2 to A4 |

## 3. Finance (estimates, gross list prices, no credit deducted)

| Item | USD |
|---|---|
| Global budget, reserve | 50, 15 (unchanged) |
| C1 cap | 4.00 (unchanged) |
| Booked, rc.1 to rc.5 | 0.68, estimates; billing of rc.5 pending |
| **rc.6 cap** | **3.32** |
| Run budget of the execution (cap less the 0.30 reserve) | **3.02**; the guard stops new work at **2.72** |
| The execution, planned 3 h | 1.08 |
| Expected, if it runs whole in 1 to 1.5 h of infrastructure at USD 0.413 an hour | 0.41 to 0.62 (hypothesis: rc.5 was active 0.376 h and stopped at the third task) |
| Balance after it, at 1.08 | 2.24 |
| Worst case of the jobs' limits, 3 h 40 min | about 1.51 |
| The inputs: 226 MB in S3 for hours, nine uploads | under 0.01 |

An execution 2 would still fit (budget 1.94 after a first at 1.08), but it is **not** part of this package.

## 4. Steps, each only if the one before succeeds

| Step | Action | Who | Success |
|---|---|---|---|
| 1 | Pin: records pull request with rc.6 `authorized` at X6, both manifests and the decision row | Claude prepares, owner merges | CI green, `candidate.py` passes |
| 2 | IAM | nobody | nothing to apply; the read-only plan must say `No changes` |
| 3 | Tag `v0.8.0-rc.6` on X6 | owner, or Claude if authorized | the tag points at X6 |
| 4 | `publish.yml`, pipeline image | dispatch by Claude, `aws-publish` approved by the owner | no Critical, reproducible image ID, SBOM, provenance attested and verified |
| 5 | Digest records pull request | Claude prepares, owner merges | equals the publish run |
| 6 | Go/no-go, read-only: `candidate.py --from-tag --images`; guardrails `No changes`; watchdog `DISABLED`; registry all `audited-clean`; no resource left; **RDS default for 16 below 16.15**; finance | Claude | every criterion yes |
| 7 | `campaign.yml`, C1-smoke, **execution 1, once** | dispatch by Claude, `aws-campaign` approved by the owner | deploy, smoke, export, destroy, audit |
| 8 | Evidence: download, checksums, sanitization | Claude | all match |
| 9 | Independent audit in the owner's read-only session | Claude | nothing left; `audited-clean`; lease released |

**Database:** inside step 7, the deploy checks the version RDS created before any processing (0.8-93); 16.15 or later stops the run
and the destroy follows. No security control is relaxed for it.
**Stop:** any failure ends the sequence. No retry. Export, destroy and audit still run.
**Contingency:** if the audit is not clean, `cleanup.yml` plan, then execute, for this deployment only, under the conditions
of D-104: a valid plan, its own resources, a free or expired lease, no other cleanup running.
**Presence:** the dispatch only with the owner available until the audit ends.

Never in this package: execution 2, C2, C3, the watchdog, schedules, automatic retries.

## 5. Time (estimates, from rc.5's runs)

| | Minutes |
|---|---|
| CI, `images` and lifecycle on X6, in parallel | 15 to 30 |
| Records and tag | 15 |
| Publication and digest records | 30 to 45 |
| Go/no-go | 10 |
| C1 | 60 to 100 |
