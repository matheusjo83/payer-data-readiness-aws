# C1 rc.4 cycle 1: smoke failure, refused destroy and recovery (EEF 1.0.0 record)

Recorded 2026-12-16. A new experimental attempt; the rc.1 to rc.3 records are unchanged. **Not a functional
success; equivalence stays NOT SHOWN EQUIVALENT.** Sanitized facts only. The original artifacts, job logs and
container logs are kept in an owner-only folder with checksums.

## 1. Identity

| Item | Value |
|---|---|
| Candidate | v0.8.0-rc.4, X4' `505032b`, tag `v0.8.0-rc.4`, digest `sha256:692a35f9…2c366` |
| Campaign run | 49917263176 on `main` `3fae87b`, dispatched by `payer-readiness-bot` at 22:09:03Z on the owner's specific authorization; `aws-campaign` approved by the owner (22:14Z) |
| Go/no-go | [c1-rc4-go-no-go.md](c1-rc4-go-no-go.md), revalidated before the dispatch |
| Deployment | `smoke-12162214-c469` (expiry 04:14:49Z) |

## 2. What happened (measured)

| Stage | Result |
|---|---|
| preflight | success (estimate USD 2.48 within the cap) |
| deploy | **success: 130 of 130 created**, plan 5.4 s, apply 465.1 s (7.8 min), no error. The five Step Functions state machines were created (**0.8-66 proven in AWS**) and no tag was refused (**D-1 proven again**) |
| smoke | **failure**: state machine `prepare`, state `Seed`, three ECS tasks (one run and the two retries of the state machine's own `Retry` policy, not a campaign retry), each exit 1 after about 25 s; execution 334 s |
| benchmark | not run (smoke failed) |
| export | **success, the first in any campaign**: the evidence package was uploaded to the deployment's evidence bucket |
| destroy | **recovery: `AccessDenied` before any removal** (lease adopted, inventory and assessment written, nothing deleted) |
| audit, reconcile, report | failure (70 residual resources, registry `active`, report not clean) |

## 3. Root causes

- **0.8-76 (smoke):** the image sets `PDR_RESULTS_DIR=/opt/upstream/results`; the pipeline task runs with a
  read-only root filesystem and only `/scratch` writable. `pdr-step` failed at `results.mkdir()` with
  `OSError: [Errno 30] Read-only file system` (container log, measured). The offline image smoke test does not run
  the container with a read-only root filesystem, so the defect could not show offline.
- **0.8-77 (destroy):** after a successful export, the destroy verifies the evidence bucket against the exported
  sums and reads each object by `VersionId`, which needs `s3:GetObjectVersion`. The cleanup role grants
  `s3:GetObject` but not `s3:GetObjectVersion`; the IAM simulation (read-only) gives `implicitDeny` for it and
  `allowed` for `s3:GetObject` and `s3:ListBucketVersions`. The path is taken only after a successful export, which
  had never happened in AWS before.

## 4. Recovery

Owner-authorized recovery through `cleanup.yml` (`evidence=keep`), dispatched by `payer-readiness-bot` on `main`
`3fae87b` after the lease expired. No retry, no apply, no IAM change, no `delete-verified`.

| Step | Result |
|---|---|
| Plan 49921874823 (22:32Z) | `clean`: 54 eligible, 0 inconsistencies, registry readable |
| Before the execute (00:56Z to 00:58Z) | campaign run completed; no campaign or cleanup run in progress or queued; lease expired at 00:55:09Z and held by the completed campaign run; a fresh plan 49946106472: `clean`, 54 eligible, 0 inconsistencies, **same plan digest** `e98d46b0…061c` |
| Execute 49946278042 (00:58Z to 01:04Z) | lease taken over at generation 2. The runtime bound had not elapsed, so the takeover rested on the GitHub proof that the holder's run had completed: expiry alone does not authorize it. `terraform destroy` exit 0, two leftovers removed (gateway endpoint, ECS cluster), verdict `clean`; the evidence bucket removed from the state and **retained** (A-67) |
| Verify (01:04Z) | lease **released**; registry `destroyed`, **not audited-clean** (audit `clean: false` because of the retained bucket; residual 0, listing errors 0) |
| Independent audit (01:04Z to 01:07Z, owner's read-only session, outside the workflow) | no RDS instance, cluster, subnet group or manual snapshot; no ECS cluster `ACTIVE`, task, service or `ACTIVE` task definition (eight at `DELETE_IN_PROGRESS`); no non-default VPC, NAT gateway, VPC endpoint, Elastic IP, ENI, load balancer or EC2 instance; no state machine; no secret, including those scheduled for deletion; IAM: only the seven permanent `pdr` roles; Lambda: only `pdr-watchdog`; schedule `pdr-watchdog-hourly` **DISABLED**; the only bucket of the deployment is the evidence bucket. The tagging API still listed deleted items (eventual consistency); each was checked directly and found gone |

**Retained intentionally:** the evidence bucket (39 object versions, about 0.27 MB; its lifecycle expires objects
after 7 days and noncurrent versions after 1 day). The owner keeps a copy of the evidence package with checksums.

**Evidence copies (checked 2026-12-17, read-only):** the bucket's 39 objects (38 files and their `SHA256SUMS`) are
byte-identical to the campaign run's `campaign-evidence` artifact (kept until 2027-03-16) and to the owner's copy,
which verifies against its `SHA256SUMS` and is also kept as a sealed archive with its own checksum that restores and
verifies. The bucket can therefore expire or be removed without loss. Its safe removal is backlog 0.8-79, after the
0.8-77 fix (`delete-verified`), under authorization.

## 5. EEF 1.0.0

| Item | Value | Class |
|---|---|---|
| Required C1 indicators | **51 of 58** (rc.3: 40). Gaps: `orchestration.states`, `steps.results`, `quality.functional`, `data.artifacts_published`, `smart.key_writer`, `performance.memory_peak_mb` (smoke did not complete), `cleanup.evidence_bucket` | measured |
| Deploy | 130/130, apply 7.8 min | measured |
| Seed attempts | 3 (state machine `Retry`), startup 35 to 56 s, run 24 to 28 s each | measured |
| Infrastructure active | from 22:14:48Z (apply start) to 01:03:27Z (destroy end): about 2.8 h | measured |
| Campaign run (execution) | 22:09:03Z to 22:31:09Z: about 22 min, of which the deploy apply 7.8 min | measured |
| Wait for the lease | from 22:30:20Z (destroy refused) to 00:58:02Z (recovery dispatched): about 2.5 h | measured |
| Recovery (execution) | 00:56Z pre-checks and a fresh plan, 00:58:02Z to 01:04:02Z execute and verify (about 6 min), 01:04Z to 01:07Z independent audit | measured |
| Defects found | 0.8-76, 0.8-77 (both new, both found only in AWS) | measured |
| Retries | none by the campaign or the agent | measured |
| Human interventions | dispatch authorization, `aws-campaign` approval, recovery authorization | measured |

## 6. Consequences

- **Admission blocked:** no new candidate is admitted until 0.8-76 and 0.8-77 are fixed, with their fidelity tests
  (prepared offline in 0.8-75 as contracts expected to fail) passing.
- Backlog: 0.8-76, 0.8-77, 0.8-78 (vacuous IAM mutation detections, found and fixed offline in 0.8-75), 0.8-79
  (the retained bucket). Cycle 2, C2 and C3 stay blocked.

## 7. Finance

| Item | Value |
|---|---|
| Live resources while waiting | two `db.t4g.small` and storage, two RDS-managed secrets, an ECS cluster without tasks, a gateway endpoint (no NAT gateway) |
| rc.4 cycle 1 estimate | **about USD 0.22** (2 × USD 0.032/h × 2.8 h for the instances, about USD 0.02 for storage, about USD 0.02 for secrets prorated, a few cents of Fargate seconds and requests); booked as **USD 0.25** to keep a margin (estimate; billing pending, 0.8-05) |
| Retained bucket | about 0.27 MB: under USD 0.01 per month (estimate) until its lifecycle empties it |
| Balance of the C1 allocation (USD 3) | USD 2.73 − 0.25 = **about USD 2.48** (estimate). The global USD 50 and the USD 15 reserve are unchanged |
