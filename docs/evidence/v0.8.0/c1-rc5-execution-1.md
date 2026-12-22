# C1 rc.5 execution 1: Synthea input missing, clean teardown (EEF 1.0.0 record)

Recorded 2026-12-22. A new experimental attempt; the rc.1 to rc.4 records are unchanged. **Not a functional success;
equivalence stays NOT SHOWN EQUIVALENT.** Sanitized facts only. The original artifacts, container logs and state machine
history are kept in an owner-only folder.

## 1. Identity

| Item | Value |
|---|---|
| Candidate | v0.8.0-rc.5, X5 `7b035126f7f3`, digest `sha256:c7471d88…6bed` (D-104) |
| Campaign run | [51160080592](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/51160080592) on `main` `d1e455e`, one dispatch at 20:19Z on the owner's authorization; `aws-campaign` approved through GitHub |
| Go/no-go | revalidated the same day: admitted with `--head`, guardrails `No changes`, account clean, registry 4 `audited-clean`, watchdog `DISABLED` |
| Deployment | `smoke-12222021-6aad`, run budget USD 3.18 in the registry |

## 2. What happened (measured)

| Stage | Result |
|---|---|
| preflight | success |
| deploy | **success**: 130 of 130 created, plan 4.8 s, apply 443 s |
| smoke | **failure**: state machine `prepare`, 389 s. `Seed` and `Pbm` succeeded; `Synthea` failed three times (one run and the two retries of the state machine's own `Retry`), each exit 1 with `curl: command not found` |
| export | success, 38 of 38 checksums |
| destroy | **success**: 130 of 130 destroyed; evidence verified, then its bucket deleted (0.8-77 fix proven inside a campaign) |
| audit | **success**: 0 residual, registry `audited-clean`, lease released |
| reconcile, benchmark | not needed; not run |
| report | failure, as designed: the account is clean but the required evidence is incomplete |

Not reached: Synthea generation, `lakehouse-full-refresh` (loads, CDC, dbt) and the SMART key writer. They stay unproven in AWS.

## 3. Root cause

- `PDR_INPUTS` is not set by Terraform, the state machines or the controller, and nothing uploads the staged inputs to the
  input bucket. The live task definition had no such variable (measured). `pdr-step` then leaves the input to upstream's
  script, which downloads the Synthea jar with `curl`; the image has no `curl`.
- **The gap was known and misjudged.** Backlog 0.8-24 and [C1 readiness](c1-readiness.md) called it "not blocking for a smoke",
  assuming the download would work. It is blocking.
- **The local validation hid it.** [R-1](r1-readonly-dbt.md) mounted the staged inputs and set `PDR_INPUTS`, so it did not run
  under the deployed task's environment. Its "10 of 10 steps" does not hold for that part of the contract.

**Classification:** a known integration gap (0.8-24, recorded before rc.1) that the local validation did not detect. It is not
a new defect, an AWS fault or an upstream fault.

## 4. Proven in AWS by this run

- The read-only root filesystem with `/scratch` (0.8-76, 0.8-83), for `seed` and `pbm`.
- Schema creation and seeding of the managed database; the publication of `pbm`'s artifacts to S3.
- Export, evidence verification, destroy and audit in one run, with no recovery.

## 5. Independent audit (owner's read-only session, outside the workflow)

- No RDS instance, subnet group or manual snapshot; no non-default VPC, NAT gateway, endpoint, Elastic IP or ENI; no load
  balancer, secret, state machine, active cluster or campaign log group. Only the state bucket is left. IAM: the seven
  permanent `pdr` roles. Watchdog `DISABLED`.
- The tagging API still listed deleted items (eventual consistency). Each was read directly: 13 gone, 8 task definitions at
  `DELETE_IN_PROGRESS`, 5 `STOPPED` task records, 1 `INACTIVE` cluster.
- Registry: 5 deployments, all `audited-clean`. Lease `released`, generation 1. No contingency cleanup was needed.

## 6. Data, performance and EEF

| Item | Value | Class |
|---|---|---|
| Seed | 5,094 member rows, 25,000 claims, 62,795 claim lines; 2.73 s; peak 74.2 MB | measured |
| PBM | 3,269 cardholders, 5,275 claims; 4 files, 859,326 bytes; 1.01 s; peak 50.8 MB | measured |
| Task startup | 32 to 48 s, of which image pull 14 to 29 s (5 tasks) | measured |
| Infrastructure active | 0.376 h | measured |
| Whole run | 20:19:38Z to about 20:45Z, about 26 min | measured |
| Teardown | 394 s | measured |
| Required C1 indicators | **57 of 58** (rc.4: 51); gap `smart.key_writer` | measured |
| dbt results, FHIR resource counts, database metrics | not available | — |

57 of 58 measures how much was recorded, not success: `quality.functional` counts as satisfied with the value `false`, and
dbt and FHIR counts are complementary, so a run that never reached the lakehouse still scores high.

## 7. Finance

| Item | Value |
|---|---|
| Execution estimate | about **USD 0.16** (0.376 h × USD 0.413/h, the cost model's rate). The report's USD 1.08 is the planned 3 h |
| Run budget | USD 3.18, stop at 2.86; projected USD 0.05 at the guard's check: never near the limit |
| Billing | pending (0.8-05). USD 0.16 recorded as an estimate and rc.5 retired (D-105): C1 booked USD 0.68, balance USD 3.32, subject to reconciliation |

## 8. Consequences

- 0.8-24 becomes blocking for C1. Recommended: upload the lock-verified inputs that C1 needs (`synthea`, `icd10cm`, `ndc`) to the
  input bucket after the apply, and set `PDR_INPUTS` in the task definition. Adding `curl` to the image would be
  smaller, but keeps run-time downloads, one of them unpinned (NDC), against ADR 0004.
- Before another candidate: repeat R-1 with the environment taken from the rendered task definition and nothing added by
  hand, and a test that each step's required inputs are supplied by the deployment.
- rc.5 cannot be reused for a fix (the code changes after the pin). Execution 2, C2 and C3 stay blocked.
