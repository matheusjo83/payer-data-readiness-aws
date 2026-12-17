# C1 go/no-go for v0.8.0-rc.4 (D-99) and O-3

Recorded 2026-12-16 on `main` `3fae87b` (merge of #84). Read-only checks; evidence already valid was reused and not
repeated (builds, publication, provenance, IAM simulation, lifecycle, pre-pin). Figures are measured unless marked.

## 1. O-3

`campaign.yml`, `cleanup.yml`, `publish.yml` and `lifecycle.yml` are `active`. `approved-campaign.json` names
`v0.8.0-rc.4` at `505032b`; `check_repo.py` (byte-for-byte copies, manifests, no account data): 0 findings. No action needed.

## 2. The 17 criteria ([checklist](c1-go-no-go.md#1-go-no-go-checklist-automatable-checks-marked))

| # | Criterion | Result | Source |
|---|---|---|---|
| 1 | Candidate authorized | `candidate.py --from-tag --head 3fae87b --images`: **admitted**, 20 of 20 | run now |
| 2 | Tag at X4', protected | `v0.8.0-rc.4` → `505032b`; `protect-release-tags` active on `refs/tags/v*` (deletion, update), no bypass | read now |
| 3 | Digest validated | `images/digests.json` rc.4 at `505032b`; `--images` passes | #84 |
| 4 | Image present, immutable | `sha256:692a35f9…2c366`, `IMMUTABLE`, scan Critical 0 | [rc.4 publication](rc4-publication.md) |
| 5 | Reproducible | rebuild without cache, same image ID (run 49695437989) | rc.4 publication |
| 6 | CI green on X4' | run 49682305895, mapped required tests | `candidate.py` |
| 7 | Infrastructure and permissions | guardrails applied from X4 (0/3/0); X4' plan no changes; IAM simulation 447/0 | [rc.4 authorization](rc4-authorization.md); no material change since |
| 8 | Approved workflows | copies and manifests for rc.4; `check_repo.py` 0 findings | read now |
| 9 | No concurrent campaign | no run in progress or queued; no live campaign resource (ECS, RDS, VPC, Step Functions, secrets, endpoints, addresses, NAT: 0) | read now |
| 10 | Registry and leases intact | 3 deployments, all `audited-clean`; 7 leases, all `released` | read now |
| 11–13 | Evidence Collector, contract and EEF K1–K9, export offline | CI on X4' | `candidate.py` |
| 14 | Budget | cap USD 2.73 (balance, provisional); C1 cumulative 3; reserve 15; global 50. AWS Budgets: actual USD 0.00 (billing delay), forecast USD 0.26 | read now |
| 15 | Cleanup and audit ready | `cleanup.yml` active; RDS-secret and SNS-probe fixes (#75, #76) and the roles-left audit (#81) on X4' | records |
| 16 | Watchdog | schedule `pdr-watchdog-hourly` `DISABLED`; environment only `PDR_REGISTRY_URI` (dry-run by default) | read now |
| 17 | Owner's operational approval | `aws-campaign` and `aws-publish`: required reviewer the owner, branch `main`, admin bypass off. See §3 | read now |

**Independent IAM audit (D-99, #81):** IAM read directly. Only the seven permanent roles exist
(`pdr-github-{audit,cleanup,deploy,publish,run}`, `pdr-watchdog`, `pdr-watchdog-scheduler`); no campaign role is
left. The tag index holds 11 guardrail resources and one stale entry, the `INACTIVE` ECS cluster of `smoke-12150119-3eff`.

## 3. Finding after the account transition

The environments `aws-campaign` and `aws-publish` now have **prevent self-review on** (it was off in O-2). GitHub
then refuses the approval of a deployment by the user who triggered the run. If the owner dispatches `campaign.yml`
and is the only reviewer, the `aws-campaign` job cannot be approved, and the run waits. The wait costs nothing because
no credential has been issued, but the cycle cannot start. Consistent options, each the owner's choice:
(a) the dispatch is made by another identity (`payer-readiness-bot`) and the owner approves;
(b) the owner turns prevent self-review off again. The agent changes no setting.

## 4. EEF: CI occurrence on #84 (external infrastructure)

| Item | Value | Class |
|---|---|---|
| Failure | `adapters`, step "Start PostgreSQL 16": Docker Hub refused the anonymous pull of `postgres:16@sha256:ce811508…` (`toomanyrequests`) | measured |
| Classification | **external infrastructure**: shared-runner IP limit at the registry. Not functional, not a regression: no test ran; the image, digest and code were unchanged; the same job passed on a later attempt | measured |
| Attempts | 3 (20:29Z and 20:53Z failed; 21:25–21:36Z passed); no change to code or workflow; the other five jobs green on attempt 1 | measured |
| Delay | about 1 h 10 min from the first failure to green, including a pause for the account transition | measured, wall clock |
| Follow-up | consolidated pipeline review, 0.8-75 (first development task after the next C1 attempt and its recovery). A pull-retry patch (same digest) is kept for it, not applied | — |

## 5. Decision

**GO**, provided the dispatch path of §3 is settled. The dispatch is the owner's (cycle 1 only; no cycle 2,
C2 or C3). Equivalence stays **NOT SHOWN EQUIVALENT**.
