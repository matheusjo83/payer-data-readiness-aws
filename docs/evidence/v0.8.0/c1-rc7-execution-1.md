# C1 rc.7 execution 1: functional success, clean teardown (EEF 1.0.0 record)

Recorded 2026-12-22. **The first C1-smoke that completed its whole workload in AWS.** One execution of the smoke profile:
**equivalence stays NOT SHOWN EQUIVALENT**, and nothing here claims HIPAA, CMS or production readiness. Sanitized facts only;
the original artifacts, task logs and state machine histories are kept in an owner-only folder. Earlier records are unchanged.

## 1. Identity

| Item | Value |
|---|---|
| Candidate | v0.8.0-rc.7, X7 `1116f1972393` (merge of #116), digest `sha256:034a8cc8…0709` (D-108) |
| Duration | 30 min 41 s, dispatch to report (measured) |
| Campaign run | [51197284240](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/51197284240) on `main` `c4faa25`, one dispatch at 23:25Z; `aws-campaign` approved by the owner through GitHub |
| IAM before it | `pdr-boundary` applied from the saved plan: 0 added, 1 changed, 0 destroyed; plan after it without changes |
| Authenticated IAM check | AWS policy simulator with the live boundary: 290 grants of the 22 campaign roles and 24 out-of-scope controls, 0 mismatches; the GitHub roles, 457 rows, 0 mismatches |
| Go/no-go | admitted; guardrails `No changes`; RDS default 16.13; registry 6 `audited-clean`; no active resource; watchdog `DISABLED` |
| Deployment | `smoke-12222327-ce55`, run budget USD 2.88 |

## 2. Results (measured)

| Stage | Result |
|---|---|
| deploy | success: 130 of 130 created, apply 444 s; both databases PostgreSQL 16.13, `in-sync`; 8 inputs, 226 MB |
| smoke | **success**: three state machines, 11 tasks, 846 s, no failure, no retry |
| export | success; checksums match |
| destroy | success: 130 of 130 |
| audit, report | success; registry `audited-clean`, lease released |
| benchmark | C1 has none: the job only recorded that |

| Task | State, s | Peak memory, MB |
|---|---|---|
| seed | 58 | 73.4 |
| pbm | 56 | 50.8 |
| synthea | 173 | 4,381.9 |
| cdc-sync | 51 | 186.7 |
| load-fhir | 72 | 1,275.4 |
| load-pbm | 84 | 150.2 |
| load-terminology | 62 | 817.7 |
| views-check | 61 | 29.1 |
| dbt-build | 112 | 2,574.5 |
| dbt-coverage | 59 | 287.1 |
| fhir-clients | 58 | 145.4 |

State time includes the task's start. dbt: **396 passed, 6 warnings, 0 errors, 402 in total**. The warnings are those of the simulated
contract run and match upstream's published injected defects. SMART: 308 clients (300 providers), key writer `SUCCEEDED`.
Required C1 indicators: **58 of 58**, none simulated.

## 3. Proven in AWS for the first time

- 0.8-95: `OneRunAtATime` under the corrected boundary.
- 0.8-93: `wal2json` on RDS 16.13: `cdc-sync` created its replication slot and took the initial snapshot.
- The loads, the views check, dbt and the SMART key writer (0.8-91, keys within the secret's size) on Fargate, RDS and S3.

## 4. Limits

- One run at the smoke scale. No repetition, no variance, no comparison with the reference.
- CDC: only the initial snapshot. Incremental capture was not exercised.
- The API, the dashboard and the SMART flows that use the keys were not run; C1 only writes the keys.
- `fhir.resources_by_type` (complementary) was not collected. Container CPU and cgroup memory are not available on Fargate here;
  the peaks are process RSS.

## 5. Independent audit (owner's read-only session, outside the workflow)

No RDS instance, subnet group or snapshot; no non-default VPC, NAT gateway, endpoint, Elastic IP or ENI; no load balancer,
secret (pending deletion included), state machine, active cluster, function, schedule, topic, log group, role or key alias
of the campaign. The tagging API still listed deleted items; each was read directly: 18 gone, 8 task definitions
`DELETE_IN_PROGRESS`, 11 `STOPPED` task records, 1 `INACTIVE` cluster. Registry: 7 deployments, all `audited-clean`.
No contingency cleanup was needed.

## 6. Finance

About **USD 0.19** (0.461 h at the model's USD 0.413 an hour), an estimate; billing pending. The guard never came near its stop
(projected USD 0.15 at its last check, stop at 2.59). Booked conservatively as **USD 0.20** (D-109): C1 booked USD 1.02, balance
USD 2.98. rc.7 is closed as `consumed`.

## 7. Evidence kept

| Copy | Content |
|---|---|
| [Repository](campaigns/C1-smoke/rc.7-run-51197284240/README.md) | the campaign's sanitized report package, unchanged: EEF report (HTML, Markdown), four charts and diagrams, CSV tables, indicators, manifests, checksums |
| Owner-only folder, and a sealed archive with its checksum | every stage artifact, task logs, state machine histories, IAM validation, publication, go/no-go, independent audit |
| GitHub Actions | the run's artifacts, 90 days |

The EEF report shows the version as "unknown" (0.8-58) and leaves some fields as "unavailable": what was provisioned and removed per
resource (0.8-60), the dataset section, the dbt version and the FHIR resource counts (0.8-96). They are gaps of the report, kept in the
editorial backlog; they are not missing required C1 indicators, and the original evidence stays as it is.
