# C1 path: data preparation (B2), experimental candidate (B3), O-2 and O-3 preparation

Decision D-89 (owner, 2026-12-12). Offline work only: no AWS write, no IAM change, no Terraform
apply, no tag, no image publication, no workflow activation. Figures are labelled **measured**,
**estimate** or **hypothesis**.

## 1. B2: the `prepare` state machine (option b)

### 1.1 What runs, and in which order

| State machine | Steps (one Fargate task each) | Task family | Why this order |
|---|---|---|---|
| `prepare` | `seed` → `pbm` → `synthea` | pipeline | `pbm` reads the legacy members written by `seed`; `synthea` is independent |
| `lakehouse-full-refresh` (unchanged) | `cdc-sync`, `load-fhir`, `load-pbm`, `load-terminology`, `views-check`, `dbt-build`, `dbt-coverage` | pipeline | upstream DAG |
| `smart-key-writer` | `fhir-clients` | smart-clients | upstream: "after dbt" (it reads the members and providers from the lakehouse); keys stored in Secrets Manager by `pdr-step`'s post-step (A-58) |

The C1 controller spec (`tools/lifecycle/campaign.py`) runs the three in this order, with the
lease window and the cost guard checked before each one starts.

- `prepare` is sequential. The ASL harness, which check_repo requires every deployed definition
  to stay inside (D-30), has no `Parallel` state. Synthea dominates anyway: measured 92 s of 95 s
  for the three steps on a CI runner at 1x.
- `fhir-clients` cannot run in `prepare`: it reads the lakehouse. A-79 counts the SMART key writer
  in C1. Before this change the controller's C1 spec ran only `lakehouse-full-refresh`.

### 1.2 Intermediate data (`adapters/pdr_adapters/artifacts.py`)

- **Location:** `PDR_ARTIFACTS = s3://<lakehouse bucket>/prepared/<deployment_id>/`, set by the
  campaign root for the pipeline and SMART writer families.
- **Isolation:** with `PDR_DEPLOYMENT_ID` set, a location that does not end with
  `/<deployment_id>/` is a configuration error. The bucket itself belongs to one deployment.
- **Publish** (after `pbm` and `synthea`, on success only):
  - every file of `data/pbm` or `data/synthea` is uploaded under `<step>/files/`;
  - then `<step>/manifest.json`, written last: a manifest means a complete set;
  - the manifest holds paths, SHA-256 digests, sizes, the step and the upstream commit;
  - links are refused, and so is an empty output.
- **Restore** (before `load-pbm`, `load-fhir`, `ingest` and `scale`, ahead of the preconditions):
  - a missing manifest gives exit code 3, and upstream does not run;
  - the target directory is emptied first, then every file is downloaded and checked against its
    digest and size;
  - a difference, or a path outside the producer's directories, is a configuration error.
- **Credentials:** the manifest carries no credential, DSN, account or host. A test plants a secret
  in the environment and checks that it does not appear.
- **Idempotency:** a retried producer writes the same keys and replaces the manifest last. A
  retried consumer restores again into an emptied directory.
- **Local runs:** without `PDR_ARTIFACTS` nothing changes, so the equivalence and regression runs
  keep a single shared disk.

### 1.3 Legacy database

- On `aws`, `pdr-step seed` waits for the database, then runs upstream's init scripts if it holds
  no user table (`reset.ensure_legacy_schema`, the same function the Docker shim uses locally).
- Then upstream's generator truncates and fills the tables. The init script creates tables only:
  no role, extension, publication or system setting, so it suits RDS.
- Logical replication comes from the existing `rds.logical_replication` parameter group, so
  `cdc-sync` finds what it needs.

### 1.4 Cleanup

- The prefix sits inside the deployment's lakehouse bucket:
  - `terraform destroy` empties the bucket (`force_destroy = true`);
  - the cleanup deletes the tagged bucket with every object version;
  - the residual audit lists tagged buckets.
- No cleanup code changed.
- The lakehouse objects are synthetic data only (S-01).

### 1.5 Reuse and limits

- No new AWS service: Step Functions, ECS, S3 and Secrets Manager as before.
- No IAM change:
  - the pipeline task role already reads, writes and deletes the lakehouse bucket;
  - the SMART writer family's task role reads it;
  - the shared execution role already reads the database secrets.
- Not verified offline (hypothesis until C1): Fargate start and image pull times; the legacy init
  script on the RDS engine version; moto stands in for S3.

## 2. B3: experimental candidate `v0.8.0-rc.1` (option a)

| Guarantee | Mechanism |
|---|---|
| Never a release | `gate.py` refuses every version that is not `vX.Y.Z` ("final release version"). Candidates live in `release-gates.json` → `candidates`, apart from `releases`. v0.8.0 stays `blocked`, with its requirements unchanged. |
| No final release without evidence | v0.8.0's gate still needs smoke-test, teardown, residual audit, benchmark, evidence packages, cleanup audit, cost reconciliation and its approval row. A test checks that an authorized candidate changes none of that. |
| Not a general bypass | Admitted only:<ul><li>for the campaigns it lists (rc.1: `C1-smoke`);</li><li>with status `authorized` and its own approval row (`\| D-nn \| Candidate v0.8.0-rc.1 … \| Approved by …`);</li><li>at its pinned commit;</li><li>with cloud deployment permitted;</li><li>under a spend cap no larger than the listed campaigns' allocations (rc.1: USD 3).</li></ul>Statuses `proposed`, `consumed` and `retired` are refused, and a number is never reused. |
| Immutable identity, traceable to the commit | The entry pins a full commit. `candidate.py` requires it to equal the checked commit, and the tag, once it exists, to point at it. Tag protection on GitHub (a ruleset that refuses updating or deleting `v*` tags) is a human step (section 5). |
| Tied to the image digest | `image_digests.py` accepts `vX.Y.Z-rc.N`. `candidate.py --images` and the deploy stage require the digest record to name the candidate and its pinned commit. `publish.yml` publishes a candidate tag only for an authorized candidate pinned to HEAD. |
| Security and operational gates kept | rc.1 requires the CI jobs of `ci-green`, `security-scans`, `policy-tests`, the four lifecycle simulations, `release-gate-check` and `deploy-blocked-by-default` (`tools/release/requirements.json`). Every preflight, lease, cost and audit control is unchanged. |
| Budget | Cap USD 3 = the smoke allocation (D-72). The estimate is checked against it in the preflight (`estimate_condition` reads candidates). |

Workflow paths:
- the campaign template's gate step runs `candidate.py` for `-rc.N` and `gate.py` otherwise;
- `release.yml`, on an rc tag, runs the candidate check and states "never a release". No path
  creates a GitHub release.

rc.1 is committed as `proposed` with no commit, so nothing admits it today. A test checks this
against the repository's own file.

## 3. C1 cost and duration (estimate)

| | Before B2 | After B2 |
|---|---:|---:|
| Pipeline task hours (two lifecycles) | 1.0 | 2.0 |
| Step Functions transitions | 600 | 800 |
| Subtotal (USD) | 1.66 | 1.91 |
| Total with 30% contingency (USD) | 2.16 | **2.48** |
| Sensitivity: 7 h window, 2.5 busy DB hours, for a slower cleanup or audit (USD) | — | 2.73 |
| Allocation (USD) | 3.00 | 3.00 |
| All planned campaigns (USD) | 29.54 | 29.86 (USD 15 reserve untouched) |

Duration per lifecycle (estimate; work times measured locally, start times a hypothesis):

| Stage | Estimate |
|---|---|
| Preflight | 2–5 min |
| Deploy (RDS creation dominates) | 15–30 min |
| Smoke: `prepare` (3 tasks) + refresh (7) + key writer (1); about 3 min of work plus 2–3 min start per task | 25–40 min |
| Export | 5–10 min |
| Destroy and sweep | 15–25 min |
| Residual audit | 3–5 min |
| **Lifecycle** | **about 1 h 05 to 1 h 55** |
| C1 (two lifecycles, plus human approvals between jobs) | about 2 h 15 to 4 h 00 |

Consequences:
- The smoke job timeout goes from 30 to 55 minutes. That is still within one 3600 s role session,
  and the test that each job fits one session still holds.
- The campaign lease TTL (smoke + export + 35 min of queueing) goes from 7,200 s to 8,700 s.
- The cost: after a dead run, the emergency cleanup waits up to 25 more minutes. At the C1 rate
  (USD 2.48 / 6 h ≈ USD 0.41/h, estimate) that is about USD 0.17 in the worst case, inside the
  allocation.
- No control is removed: the window, the minimum validity, the cost guard and the deadlines are
  unchanged.

## 4. O-2 and O-3 preparation

### 4.1 O-2: image publication (`publish.yml`)

Already in the template:
- reproducible build: two builds, same image ID;
- SBOM with syft pinned by digest;
- a Grype gate and the registry scan, with no Critical finding;
- immutable push through a temporary tag, then the release tag on the same digest;
- a build provenance attestation;
- a sanitized `digests.json`.

Added here: candidate tags, admitted only when authorized and pinned to HEAD.

Owner steps, under the O-2 authorization:
1. Create the environment `aws-publish`:
   - required reviewer: the owner; self-review allowed; deployment branch `main` only;
   - secret `PDR_PUBLISH_ROLE_ARN` (the existing `pdr-github-publish` role).
2. Authorize rc.1 by a commit:
   - status `authorized`;
   - `commit` = the commit to publish;
   - the approval row "Candidate v0.8.0-rc.1".
3. Create the tag `v0.8.0-rc.1` on that commit, and protect `v*` tags with a ruleset.
4. Merge the `publish.yml` activation (B4 table: byte-for-byte copy and manifest), then dispatch it
   for `pipeline` and approve the job.
5. Copy the evidence's `digests.json` to `images/digests.json` by pull request.

### 4.2 O-3: C1 operational workflow

- The operational template replaces the A1b file at the same path, `.github/workflows/campaign.yml`.
- `check_repo.py`'s A1b exception names that path and the A1b hash. The activation pull request
  therefore moves the path from the A1b exception to the B4 table, with the template and a manifest.
- **Disabled state (verified as far as the sources allow):**
  - The API, read only on 2026-12-12, shows workflow 451508586 at that path as `disabled_manually`.
  - GitHub's documentation describes a per-workflow `state` (`active`, `deleted`,
    `disabled_fork`, `disabled_inactivity`, `disabled_manually`).
  - It does not say whether pushing new contents to a disabled workflow's path keeps it disabled.
    That is therefore a hypothesis, to be read through the API right after the merge.
- **Accidental activation stays harmless even if the state were reset:**
  - the workflow is `workflow_dispatch` only;
  - every job with credentials waits for a protected environment's reviewer;
  - the candidate is `proposed`, so the gate step refuses;
  - the preflight refuses the blocked v0.8.0.
- **Enabling** is a separate owner action (`gh workflow enable`) under the O-3 authorization.

### 4.3 C1 go/no-go checklist

| # | Check | Source |
|---|---|---|
| 1 | O-1 done: A2 and the F-12 DryRun passed, nothing left | O-1 evidence |
| 2 | `main` CI green on the commit; candidate check passes (online) | `candidate.py v0.8.0-rc.1 --campaign C1-smoke --images images/digests.json` |
| 3 | `images/digests.json` names rc.1 and its commit; scan shows no Critical; SBOM and provenance present | publish evidence |
| 4 | Registry empty or only expired entries; watchdog schedule `DISABLED` and dry-run | read-only queries |
| 5 | Budgets 50 / 50; actual and forecast recorded; estimate USD 2.48 ≤ 3 | Budgets, `cost/estimate.py` |
| 6 | Environments `aws-campaign`, `-run`, `-cleanup`, `aws-audit`, `aws-preflight`, with reviewers; workflow state read after the activation merge | GitHub API |
| 7 | Inputs staged and verified (`inputs.lock.json`) | preflight |
| 8 | A window of at least 4 h with the owner available for approvals | owner |
| 9 | Stop criteria agreed: any refusal, cost guard `stop`, lease loss, a residual found, or estimate over 90% | runbook |

## 5. Grouped human interventions

| When | Action |
|---|---|
| Now | Review and merge #44, then this pull request; #45 only under the O-1 authorization |
| O-1 | Authorize and run A2 and F-12; enable the cleanup workflow (#45) |
| O-2 | Create `aws-publish` and its secret; authorize rc.1 (status, commit, approval row); create and protect the tag; merge and dispatch `publish.yml`; merge `images/digests.json` |
| O-3 | Merge the operational `campaign.yml`; read the workflow state; enable it; go/no-go; dispatch C1 and approve each job |
