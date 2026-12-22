# v0.8.0-rc.5: admission checklist and the consolidated authorization package (proposal)

Prepared 2026-12-22 for the owner's single authorization. **Nothing here has been run in AWS**, and no tag, image or
campaign exists. The rc.5 commit is not fixed yet: it is the merge of the rc.5 preparation pull request (code identity
**X5**). Equivalence stays **NOT SHOWN EQUIVALENT**.

## 1. Admission checklist (all must hold before step 1 of section 5)

| # | Condition | State on 2026-12-22 |
|---|---|---|
| A1 | #104 (0.8-74, the cumulative second-execution gate) merged | ready, awaiting the owner's merge |
| A2 | The rc.5 preparation pull request merged (0.8-86, R-1 fix, 0.8-81 removal), the owner's workflow commit included | draft until A1 |
| A3 | Required CI on X5: 7 of 7 checks green, on `main` too | pending |
| A4 | `images` workflow on X5 (amd64 and arm64): build, smoke, SBOM, Grype **pass, no blocking Critical** | local amd64 pass; both architectures run by dispatch on the branch before the merge |
| A5 | 0.8-81 resolution (removal) approved by the owner (D-103) | proposed ([record](perl-0.8-81-resolution.md)) |
| A6 | No change to `infra/terraform` or `lifecycle/` since the applied guardrails (6f98ba2): no apply needed | true for this branch (`git diff` empty) |
| A7 | Watchdog `DISABLED`, schedules none, registry with no deployment other than `audited-clean` | true at D-101 (2026-12-21); checked again in step 4 |
| A8 | C1 cumulative cap USD 4.00 (D-102); rc.1 to rc.4 retired, recorded 0.52 | true |

## 2. Contract validation matrix

| Contract | Evidence | Class |
|---|---|---|
| Read-only root, `/scratch` (0.8-76, 0.8-83) | `images/smoke.sh` read-only checks; **R-1**: the C1 workload, 10 of 10 steps ([R-1](r1-readonly-dbt.md)) | measured locally |
| dbt against PostgreSQL under the read-only root (R-1) | R-1 `dbt-build` and `dbt-coverage` exit 0 | measured locally |
| DSNs from parts inside upstream's SQL | R-1 defect, fixed and tested | measured locally, tests |
| Artifacts between tasks (B2) | R-1 through `/lake`; rc.4 in AWS | local and AWS |
| Evidence export and verified deletion (0.8-77) | D-101 in AWS | measured in AWS |
| Cleanup, lease, independent audit | D-101: clean, lease generation 3, `audited-clean` | measured in AWS |
| IAM of the campaign roles | guardrails from 6f98ba2, simulation 454 rows, 0 mismatches | simulation |
| Second-execution gate (0.8-74) | #104: tests and 5 mutations | offline |
| In-run cost guard (0.8-86) | this pull request: tests, 8 mutations, required register | offline |
| Images without blocking Critical (0.8-81) | local scan of all four; the `images` workflow on both architectures | local, CI |

## 3. Financial projection (estimates, gross list prices; no credit deducted)

| Item | USD | Class |
|---|---|---|
| Global budget / protected reserve | 50 / 15 | limits (D-102) |
| C1 allocation | 4.00 | limit (D-102) |
| Earlier C1 candidates (rc.1 to rc.4) | 0.52 booked; billed 0.41 for rc.3 and rc.4, so the booked figure counts | recorded |
| Project operations outside campaigns | 0.09 | billed (gross) |
| **rc.5 cap** (4.00 − 0.52) | **3.48** | limit, to record in `release-gates.json` |
| rc.5 run budget, execution 1 (3.48 − 0.30 reserve) | **3.18**; the in-run guard stops at **2.86** | computed by `run_budget` |
| Execution 1 at 3 h | about 1.08 | estimate (cost model) |
| Execution 2, if authorized later | budget 3.48 − E1 − 0.30 (2.10 when E1 = 1.08); the cumulative gate decides | computed |
| C2 margin (for its own authorization later) | allocation 11.00, estimate 9.83, margin 1.17; the v3.5.0 sensitivity line is 14.29 | to review before C2 |

## 4. Go/no-go criteria (checked mechanically in step 4; any "no" stops)

| Criterion | How it is checked |
|---|---|
| Candidate admitted | `candidate.py v0.8.0-rc.5 --from-tag --campaign C1-smoke`: all checks pass |
| Pre-pin | `prepin.py --version v0.8.0-rc.5`: may be pinned |
| Image | the published pipeline digest equals `images/digests.json`; ECR scan Critical 0; SBOM and provenance attestation present and verified; rebuild without cache gives the same image ID |
| Guardrails | read-only plan `No changes`; watchdog `DISABLED`; Lambda code hash equals the archive |
| Registry and account | no deployment other than `audited-clean`; no tagged resource of the project left |
| Finance | preflight: run budget ≥ USD 1.08, cumulative conditions pass (computed in the workflow) |

## 5. Steps of the consolidated authorization, with stop criteria

| Step | Action (who) | Success | Stop, and what follows |
|---|---|---|---|
| 1 | Records pull request: rc.5 `authorized` at X5, cap 3.48; `approved-campaign.json` and `approved-publish.json` name rc.5 at X5; D-103 row (Claude prepares, owner merges) | records CI green; `candidate.py` passes locally | any check fails: fix the records only |
| 2 | Tag `v0.8.0-rc.5` → X5 (owner, manually) | tag points at X5 | wrong commit: delete the tag before any publication |
| 3 | `publish.yml`, image `pipeline`, release rc.5 (owner dispatch) | build, scan (no Critical), reproducible ID, push, SBOM and provenance attestation, digest recorded | any Critical, an ID mismatch or a failed attestation: no campaign; the candidate stays unpublished |
| 3b | Records pull request: `images/digests.json` for rc.5 (Claude prepares, owner merges) | equals the publish run's output | a mismatch: stop |
| 4 | Go/no-go (section 4) in the owner's read-only session and locally | every criterion yes | any no: stop, no dispatch |
| 5 | `campaign.yml`, C1-smoke, execution 1, rc.5 (owner dispatch) | preflight, deploy, smoke (prepare, lakehouse-full-refresh, smart-key-writer), export, destroy, audit, reconcile succeed | any failure: the workflow's own cleanup path runs (destroy is never gated by the budget); **no retry and no execution 2** |
| 6 | Evidence export (in the run) and download of the `campaign-report` artifact | SHA256SUMS verified, sanitized | a mismatch: the evidence bucket is kept (0.8-77) |
| 7 | Independent audit from the owner's read-only session | 0 tagged resources, no project RDS, VPC, NAT or endpoint; registry `audited-clean` | anything left: recovery is evaluated at once; contingency `cleanup.yml` plan, then execute, under D-104 only if the plan is valid, the resources are the deployment's own, the lease is free or expired and no other cleanup runs (never a concurrent cleanup, never a forced lease takeover); otherwise the owner is told at once |
| 8 | Billing reconciliation once the bill arrives (1 to 3 days later) | ledger updated, gross basis | — |

A step that meets its success condition goes on to the next without a new request. A stop ends the sequence, and what
comes next goes back to the owner. Execution 2, C2, C3, schedules and automatic retries stay outside this package.

## 6. Publication strategy and provenance

- Only the pipeline image is published for C1 (`Spec.images`). The api image waits for the campaign that needs it.
- `publish.yml` already:
  - builds the candidate's commit from the tag;
  - rebuilds without cache and requires the same image ID;
  - scans before the push;
  - records the digest, the SBOM (syft pinned by digest) and the attestation.
- The deploy resolves the image by digest only.
- The images are built from the Debian base pinned by digest, without the perl packages. The SBOM shows the removal.

## 7. EEF evidence export

The campaign's export job writes the EEF 1.0.0 package:
- identity and cost entries (`provisional_observation` during the run, `billed_gross` after billing);
- the sanitized results.

The download is checked against SHA256SUMS and sanitized again before it enters the repository.

## 8. Timing (estimates)

| | Minutes |
|---|---|
| CI of the preparation pull request and the `images` dispatch | 30 to 40, in parallel |
| Records pull request, its CI, the tag | 15 to 25 |
| `publish.yml` (pipeline) | 30 to 45 |
| Go/no-go | 10 |
| C1 execution 1 (deploy, workload, export, destroy, audit) | 90 to 180 |

The owner's merges and dispatches come in between.

## 9. A night execution with the watchdog disabled (added with D-104)

| Risk | Bound or control |
|---|---|
| The run itself | Every job has a timeout. The deployment lives at most through deploy 55 min, smoke 55, export 55 and destroy 55: **3 h 40 min, about USD 1.51 at USD 0.413/h** (estimate). The run budget is USD 3.18, and the guard stops new work at 2.86 |
| A failure or cancellation in the middle | `export`, `destroy`, `audit` and `report` run on `always()` once a deployment ID exists; `reconcile` runs when the audit does not succeed |
| Destroy fails and the watchdog is off | Nothing would remove what is left before morning: **about USD 0.41 an hour**, so 8 h would add about USD 3.30 and pass the rc.5 cap (estimate). Control: the owner stays available until the `audit` job ends (normally 1.5 to 2.5 h after the dispatch). If it is not `success`, `cleanup.yml` plan, then execute for this deployment, under the same authorization (the D-101 procedure) |
| The GitHub runner or the network fails | the lease expires (2 h 25 min) and the run's jobs stop; the same control applies: the `audit` result, or its absence, decides the cleanup |
| No one available until the audit ends | **do not dispatch**; start in the morning instead |
