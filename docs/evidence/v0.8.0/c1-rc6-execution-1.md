# C1 rc.6 execution 1: refused by the permissions boundary, clean teardown (EEF 1.0.0 record)

Recorded 2026-12-22. A new experimental attempt; earlier records are unchanged. **Not a functional success; equivalence stays
NOT SHOWN EQUIVALENT.** Sanitized facts only. The original artifacts and the state machine history are kept in an owner-only
folder.

## 1. Identity

| Item | Value |
|---|---|
| Candidate | v0.8.0-rc.6, X6 `727e1de259b6`, digest `sha256:552f4c06…0a31` (D-106) |
| Campaign run | [51185400363](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/51185400363) on `main` `0aa3190`, one dispatch at 22:22Z; `aws-campaign` approved by the owner through GitHub |
| Go/no-go | the same day: admitted, guardrails `No changes`, RDS default 16.13, registry 5 `audited-clean`, no resource left, watchdog `DISABLED` |
| Deployment | `smoke-12222223-e258`, run budget USD 3.02 |

## 2. What happened (measured)

| Stage | Result |
|---|---|
| deploy | **success**: 130 of 130 created, 443 s; both databases read back as PostgreSQL 16.13, parameters `in-sync`; 8 inputs (226 MB) uploaded |
| smoke, `prepare` | **success**, 298 s: `Seed`, `Pbm`, `Synthea`, no retry |
| smoke, `lakehouse-full-refresh` | **failure**, 121 s, in the first state, `OneRunAtATime`: three calls (one and two retries) refused with "no permissions boundary allows the states:ListExecutions action". No task started |
| export | success, 40 of 40 checksums |
| destroy | **success**: 130 of 130, with the inputs in their bucket |
| audit | **success**: 0 residual, registry `audited-clean`, lease released |
| report | failure, as designed: clean, but the required evidence is incomplete |

Not reached: CDC, the loads, dbt and the SMART key writer. They stay unproven in AWS.

## 3. Root cause (0.8-95)

- The state machine first lists its own running executions. The states role allows `states:ListExecutions`; the permissions
  boundary `pdr-boundary` did not. IAM needs both.
- **The preventive review missed it.** The contract run applied the boundary to the tasks' calls, not to the calls a state
  machine makes itself, and `requirements.py` read the role's policy without the boundary. The review's "no IAM change
  needed" was wrong.
- The boundary was the only gap: every action and resource of the 22 campaign roles was then evaluated against it offline.

**Classification:** a defect of this project's IAM configuration, not an AWS or upstream fault.

## 4. Proven in AWS by this run

- The inputs path (0.8-24): lock, upload, check on S3, delivery to the task; `synthea` with 27 artifacts, 1.21 GB.
- The read of the provisioned database version before processing (0.8-93). The plugin itself is still unproven.
- Destroy with the inputs in place.

## 5. Independent audit (owner's read-only session, outside the workflow)

No RDS instance, subnet group or snapshot; no non-default VPC, NAT gateway, endpoint, Elastic IP or ENI; no load balancer,
secret, state machine, active cluster, function, schedule, log group, role or key alias of the campaign. The tagging API still
listed deleted items; each was read directly: 10 gone, 8 task definitions `DELETE_IN_PROGRESS`, 3 `STOPPED` task records,
1 `INACTIVE` cluster. Registry: 6 deployments, all `audited-clean`. No contingency cleanup was needed.

## 6. Data and performance

| Item | Value | Class |
|---|---|---|
| Peak memory | seed 74.3 MB, pbm 50.7 MB, synthea 4,098.6 MB | measured |
| Synthea task | 137 s, 1,206,495,303 bytes published | measured |
| Infrastructure active | 0.325 h | measured |
| Required C1 indicators | 57 of 58; gap `smart.key_writer`. It measures what was recorded, not success | measured |

## 7. Finance

About **USD 0.14** (0.325 h at the model's USD 0.413 an hour), an estimate; billing pending. rc.6 is retired (D-107): C1 booked
USD 0.82, balance USD 3.18, subject to reconciliation.
