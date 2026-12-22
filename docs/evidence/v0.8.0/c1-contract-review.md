# C1: preventive review of the whole chain, and the contract run (new R-1)

Recorded 2026-12-22, offline, under D-105. **No AWS resource created or changed (two read-only RDS queries), no tag, no image published.** Everything run here is a
**simulation** on one workstation and proves nothing about AWS itself. The rc.5 result is unchanged: a functional failure.
Equivalence stays **NOT SHOWN EQUIVALENT**.

## 0. Executive summary

| Question | Answer |
|---|---|
| Contracts reviewed | 15: the 11 workload tasks (85 requirements, 0 missing) and deploy, export, destroy and audit. Also 488 rows of the IAM matrix, 0 mismatches |
| Blockers | 2 found, 2 fixed: the inputs (0.8-24) and the size of the provider keys (0.8-91). A third candidate, `wal2json` on RDS (0.8-93), does not block at today's default version |
| Tasks | 11 of 11 passed at the first try, locally (section 4) |
| Origin of variables and files | the rendered task definitions; the 8 files from the lock (section 5) |
| Inputs through S3 | uploaded by the controller's own code as the deploy role, checked as the run role, read by the tasks as the task role (simulated S3) |
| IAM | no change: `s3:PutObject` for the deploy role and `s3:GetObject` for the run and task roles are already granted |
| Synthea, lakehouse, dbt, SMART | all ran whole: dbt 396 passed, 6 warnings (all expected, section 4), 0 errors; keys of 308 clients stored |
| Negative tests | 3 of 3 stopped before `synthea` started |
| Left to AWS | Fargate, S3 and Secrets Manager themselves, `wal2json` on RDS, timings |

**Was anything supplied by hand?** No file and no variable of a task. The task definitions, inputs, permissions and secrets came from
Terraform and the controller. One database setting did: the first runs allowed `wal2json` explicitly on PostgreSQL 16.16,
which the infrastructure does not do. The run was therefore repeated on 16.13, RDS's default, **without that setting**.
The other settings (TLS forced, logical decoding, the WAL limit) are in Terraform's parameter groups.

## 1. Result

| # | Finding | Would it stop C1? | State |
|---|---|---|---|
| 1 | **0.8-24**: the external inputs never reach the tasks | yes, at `synthea` (seen in AWS) and again at `load-terminology` | fixed offline |
| 2 | **0.8-91**: the 300 provider keys exceed one secret (101,700 of 65,536 bytes) | yes, at `smart-key-writer`, after a passing lakehouse refresh | fixed offline |
| 3 | **0.8-93**: RDS PostgreSQL 16.15 and later may refuse `wal2json` | not at today's default version (16.13) | answered 2026-12-22; a go/no-go check, no change |
| 4 | 0.8-92: dbt's summary line not recognized by the collector | no; evidence lost from a passing run | fixed offline |

No IAM change is needed: the deploy role may already write the input bucket, and the run and task roles may read it
(`iam_matrix.py`, two new rows, both allowed). No workflow change is needed either.

## 2. How the review was done

The old R-1 mounted the inputs and set `PDR_INPUTS` by hand, so it could not see finding 1, and it left the key writer out,
so it could not see finding 2. The new one takes everything from the rendered infrastructure:

1. `tools/contract/render.py` applies the campaign root in `terraform test` with mocked providers and the controller's own
   variables, and reads the task definitions, state machines, role policies, bucket names and secret ARNs.
2. `tools/contract/requirements.py` compares what each C1 step needs with that rendering. It takes about 4 seconds and now runs in
   the Terraform check. **On the rc.5 contract it reports finding 1 by itself**: `PDR_INPUTS` missing for `synthea` and for
   `load-terminology`.
3. `tools/contract/run.py` runs the state machines, with one container per task built only from its task definition.

## 3. Requirements against what the infrastructure delivers

Static matrix, 11 steps (`requirements.py --markdown` prints every variable):

| Step | Needs | rc.5 | Now |
|---|---|---|---|
| `seed` | legacy database settings and secret | delivered | delivered |
| `pbm` | the same; write to the artifacts prefix | delivered | delivered |
| `synthea` | the Synthea jar; write to the artifacts prefix | **`PDR_INPUTS` missing** | delivered |
| `cdc-sync` | both databases; lakehouse read and write; `wal2json` allowed by the server | delivered; plugin unproven in AWS | the same; default version 16.13 (0.8-93) |
| `load-fhir`, `load-pbm` | catalog, lakehouse, the artifacts of `synthea` and `pbm` | delivered | delivered |
| `load-terminology` | catalog, lakehouse, ICD-10-CM and NDC files | **`PDR_INPUTS` missing** (it would have downloaded them, NDC unpinned) | delivered |
| `views-check` | nothing external | delivered | delivered |
| `dbt-build`, `dbt-coverage` | catalog, lakehouse, `DBT_TARGET` | delivered | delivered |
| `fhir-clients` | catalog, lakehouse read, write to eight secrets, each value at most 64 KiB | permissions delivered; **value too large** | delivered |

**Correction, 2026-12-22 (0.8-95):** this review missed that the permissions boundary refused `states:ListExecutions`, which the
state machines call themselves; rc.6 failed there ([record](c1-rc6-execution-1.md)). The check now evaluates the boundary too.

For every step the check also covers the states role (`RunTask`, `PassRole`), the execution role (each injected secret) and
the read-only root with `/scratch`.

The stages around the workload:

| Stage | Evidence | Status |
|---|---|---|
| Export | rc.5 in AWS: 38 of 38 checksums | proven in AWS |
| Destroy | rc.5 in AWS: 130 of 130, versioned evidence bucket included. The input bucket has the same `force_destroy` and now holds nine objects | mechanism proven in AWS; not yet with inputs in it |
| Audit, reconcile | rc.5 in AWS: `audited-clean` | proven in AWS |
| Functional validations | dbt's own tests in `dbt-build`; `quality.functional` from every exit code | simulated here |

## 4. The contract run

`tools/contract/run.py`, image `pdr-pipeline` built from this change, 2026-12-22 18:17 to 18:20 (Brasília). **Simulated, passed**:

| State machine | Tasks, first try each | Result |
|---|---|---|
| `prepare` | `seed`, `pbm`, `synthea` | SUCCEEDED |
| `lakehouse-full-refresh` | `cdc-sync`, `load-fhir`, `load-pbm`, `load-terminology`, `views-check`, `dbt-build`, `dbt-coverage` | SUCCEEDED; dbt 396 passed, 6 warnings, 0 errors of 402 |
| `smart-key-writer` | `fhir-clients` | SUCCEEDED; 308 clients, 300 of them providers |

- 816 AWS requests, 0 denied by the rendered policies. No task wrote to its root filesystem. Highest memory 4.4 GB (`synthea`).
- The same tool on the code of rc.5 reproduces the AWS failure: `seed` and `pbm` pass, `synthea` exits 1 three times.
- Not run: the uncorrected key writer. Finding 2 is shown by the size of the 300 keys and by a mutation that restores the PEM form.
- Repeated whole with root-owned, empty key volumes for the writer, in case Fargate mounts the image's undeclared volumes that
  way: passed as well, 11 tasks, 815 requests, 0 denied.
- **Final run, PostgreSQL 16.13 with no plugin setting**: passed, 11 tasks at the first try, 815 requests, 0 denied;
  dbt 396 passed, 6 warnings, 0 errors.
- **The six dbt warnings are upstream's own**, configured with `severity: warn` because the synthetic legacy data carries defects on
  purpose. The counts are those upstream publishes for 1x: 242 claims with an unknown member and 312 orphan claim lines, each
  one injected; 44 unparseable birth dates; one group of invalid gender codes and one of claims outside eligibility. The sixth is
  two reviewer decisions that no longer apply, which upstream reports as information. No error, no skipped test, no threshold changed.
- One attempt before it failed at `cdc-sync` because of the stand-in: a plugin built for 16.16 does not load in 16.13. The run
  now uses the build of the same `wal2json` 2.7 made before 16.15. RDS ships its own build.
- Raw results and checksums are kept in the owner-only evidence folder (`r1-contract-2026-12-22`).

Substitutions, all of them:

| AWS | Here | What stays unproven |
|---|---|---|
| Fargate | `docker run` from the task definition, with the variables Fargate documents (region, credentials and metadata URI). 12 GB of memory instead of 16 | Fargate's own volumes and network |
| S3, Secrets Manager | moto behind a TLS front at the real host names, on `169.254.170.2` for the task credentials. The front evaluates each request against the caller's rendered policies and answers 403 otherwise | the services themselves, and AWS's own policy evaluation. moto does not check an upload's SHA-256; S3 does |
| Certificate authorities | a run-only CA mounted as the trust store | — |
| RDS PostgreSQL 16 | PostgreSQL 16.13, RDS's default: the parameters of Terraform, an empty database, a master user that is not a superuser, the public `wal2json` 2.7 package | `wal2json` on RDS itself: the version query is not a functional proof (0.8-93) |
| Step Functions | the repository's interpreter; the 60 s before a retry are not waited | the service |

Nothing else is supplied. `pdr-step` still refuses every emulator setting.

**Negative cases** (`run.py --faults`). `synthea` never started in any of them:

| Fault | Controller, before any task | The task alone |
|---|---|---|
| One file changed on S3 | refused: checksum differs | exit 2 |
| One file missing | refused: not readable | exit 3 |
| `PDR_INPUTS` missing from the task definition | not visible to it; `requirements.py` reports it in CI | exit 2 |

**Retries.** The first two stop the campaign before any state machine starts, so nothing is retried. The state machines still
retry every task error twice (ADR 0003): a task started by hand with a wrong definition would fail three times, in about two
seconds each. That policy is not changed here.

## 5. The inputs

`tools/inputs/campaign-inputs.lock.json`, 8 files, 226 MB:

| Input | Version | Publisher, licence | Pinned by |
|---|---|---|---|
| Synthea | v4.0.0 | synthetichealth, Apache-2.0 | upstream's SHA-256 |
| ICD-10-CM | FY2021 to FY2026 | CMS and NCHS, US Government work | upstream's SHA-256 |
| NDC directory | 2026-12-09 | FDA, US Government work | this lock. The FDA replaces its file weekly, so the source is the Internet Archive's copy of that date (its SHA-1 equals the archive's published digest) |

Path: fetch and check (deploy job, before the lease and any resource) → apply → upload under `staged/<deployment id>/`, manifest
last → S3 checksums against the lock (smoke job) → SHA-256 again in the task. A source that is down stops the campaign at no
AWS cost. The NDC snapshot differs from the one of earlier local runs (2026-12-07), so NDC figures are not comparable across them.

## 6. Finding 3, `wal2json`

- PostgreSQL 16.15 (2026-08-13) added `output_plugin_libraries` against CVE-2026-6471
  ([release notes](https://www.postgresql.org/docs/release/16.15/)). By default it allows `pgoutput` and `test_decoding` only.
- Measured on plain PostgreSQL 16.16: with the default, creating the slot fails (`library "wal2json" may not be used as an output
  plugin`); with `wal2json` in the list it works. Upstream sets the list itself in its Compose file.
- The campaign asks for major version 16 and gets AWS's default minor version. RDS offers
  [16.15 and 16.16](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-versions.html). AWS documents
  [`wal2json` as supported](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.FeatureSupport.LogicalReplication.html),
  but these pages do not mention the parameter, so RDS may already allow it.
- **Answered 2026-12-22** with two read-only queries in us-east-1, authorized by the owner. The default minor version for 16 is
  **16.13**, before the change. The `postgres16` family lists 420 parameters and not this one.
- So `cdc-sync` is not expected to be refused, and nothing is changed. The version query is **not a
  functional proof** of the plugin on RDS: only `cdc-sync` in the campaign gives it. Locally it works on 16.13 (section 4).
- AWS can move the default. Go/no-go check: the default for 16 must be below 16.15. Otherwise stop and decide before any deploy.
- **In the run (added on the owner's instruction):** after the apply and before the inputs are uploaded, the deploy reads from RDS the
  version it really created and records it. A version not known to allow the plugin ends the deploy there: no task starts, and the
  destroy and the audit follow. The read is one the deploy role already makes.

**Should the campaign pin 16.13?** Evaluated, **not recommended now**; no infrastructure changed.

| | Keep `16` with the go/no-go check | Pin `16.13` |
|---|---|---|
| Version used today | 16.13 | 16.13 |
| If AWS moves the default | the check stops the campaign at no cost | nothing changes; `cdc-sync` keeps working |
| Security | follows AWS's default | stays without the fixes of 16.14, 16.15 and 16.16, several of them CVEs. The exposure is small: private subnets, synthetic data, a few hours |
| Support | AWS's choice | available today; [end of standard support on RDS 2027-03-31](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html) |
| Work | none | the module's validation, its tests and the contract run again |

The pin is the prepared fallback if the check fails and the campaign cannot wait. In the long run the plugin must be shown to work
on a current minor version, which is a question for C2.

## 7. Open backlog items, and why they do not block C1

| Item | Why C1 can run without it |
|---|---|
| 0.8-93 `wal2json` on RDS | default 16.13 is not affected; checked again in the go/no-go |
| 0.8-72 `RunTask` with propagated tags | five tasks started in AWS in rc.5 with the same role and setting |
| 0.8-30 smoke job of 55 minutes | rc.5 needed 32 to 48 s to start a task; the 11 tasks are estimated at 25 to 40 min |
| 0.8-68 recovery waits for the lease | affects the time of a recovery, not the run; 0.8-69 the same: the sweep is the fallback, and the destroy passed in rc.5 |
| 0.8-71 bucket tags after creation | 130 of 130 resources created in rc.5 |
| 0.8-23 server certificate not verified; 0.8-27 retries of the credentials step | hardening: TLS is required, and the step works |
| 0.8-05, 0.8-38 Cost Explorer and database metrics | no required indicator needs them; billing is reconciled by hand |
| 0.8-08 Access Analyzer in the audit | best effort for C1, required for C2 |
| 0.8-11 watchdog reservation | the watchdog stays disabled; the owner is present until the audit ends |
| 0.8-40, 0.8-42, 0.8-57 to 0.8-61 | editorial work on the evidence kit and report |
| 0.8-06, 0.8-09, 0.8-10, 0.8-16, 0.8-17, 0.8-49 | C2 or C3 only |
| Two retries after any task error (ADR 0003) | costs minutes in a failure, never a wrong result |

## 8. Before rc.6

1. The owner approves this review and the contract run, and merges this change.
2. The consolidated authorization, in the [rc.6 package](rc6-authorization-package.md).
