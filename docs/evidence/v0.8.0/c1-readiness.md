# C1 readiness after A1b: critical path, blockers found, and the next authorizations

Recorded 2026-12-12 under D-88 (the owner's change of development strategy). **Offline
preparation only.** Nothing here was activated or run in AWS. The AWS reads were read only, with
the operator's profile in us-east-1.

**Strategy (D-88).**
- The guardrails' functional scope is frozen.
- A new control is added only for a material reason: a vulnerability, a financial risk, data
  loss, permanent resources, a technical blocker, or the validity of the evidence. Everything
  else goes to the backlog for after C1.

## 1. Where things stand

| Item | State |
|---|---|
| Guardrails (G1, G2, W1, W2, W4, A-81 registry, F-12 denies) | applied (D-83); the F-12 policy `pdr-github-network-guardrails` is attached to the five GitHub roles (read 2026-12-12) |
| A1a, A1b | complete; A1b 29/29 ([results](a1b-results.md)) |
| OIDC environments and secrets | `aws-campaign`, `aws-campaign-cleanup`, `aws-campaign-run`, `aws-audit`, `aws-preflight` exist with the secrets the templates name; `aws-publish` does not exist |
| Registry | initialized, empty |
| Watchdog | deployed, schedule `DISABLED`, dry-run |

## 2. Blockers found in this review (technical: each would stop C1)

| # | Blocker | Evidence | Treatment |
|---|---|---|---|
| B1 | **The ECS tasks receive no workload settings.** The task definitions carry only `TMPDIR` and the SMART key variables: no `DBT_TARGET`, no `LAKEHOUSE_DATA_PATH`, no database host or credentials. `pdr-step` would fall back to its local defaults (localhost, local disk), and C1's first step would fail. | `modules/ecs/main.tf`; the execution role could already read the database secrets, but nothing used them | **fixed in this change** (section 3) |
| B2 | **Nothing carries data between the workload's tasks.** Each state-machine step is a fresh Fargate task with its own disk. `LoadFhir` reads `data/synthea/fhir/*.ndjson`, and upstream stops without it ("Run `make synthea` first"). `CdcSync` needs the legacy database seeded, with its replication slot. No step of C1's workload runs `seed`, `pbm` or `synthea`. | upstream `ingestion/load_fhir.py` line 23; `lakehouse-full-refresh.asl.json` (CdcSync, LoadFhir, LoadPbm, LoadTerminology, ViewsCheck, DbtBuild, DbtCoverage) | **decision needed** (section 4): a design change to the approved C1 workload (A-79) |
| B3 | **C1 has no admissible release identity.** The campaign preflight refuses `v0.8.0`, because it is `blocked` in `release-gates.json`. The preflight job also runs `tools/release/gate.py v0.8.0`, which fails: four requirements belong to the release, not to the campaign. `publish.yml` needs a `vX.Y.Z` tag on the published commit, and a `v*` tag push runs the release workflow. C1 cannot be admitted under the release whose evidence it produces. That separation was asked for in [C1 readiness](c1-preflight.md) but not implemented. | `gate.py v0.8.0 --offline`: NOT releasable; `preflight.gate_condition`: refused | **decision needed** (section 5) |
| B4 | **Only the A1b file can be activated.** `check_repo.py` refuses OIDC and AWS credentials in `.github/workflows/`, except for the one approved A1b file. Activating `cleanup.yml` (A2), `publish.yml` and the operational `campaign.yml` needs the same mechanism for each: a reviewed source, a hash in a manifest, a byte-for-byte copy and a structural check. The operational `campaign.yml` takes the place of the A1b file at the same path. | `tools/checks/check_repo.py` (`A1B_ACTIVE`) | offline change prepared with each activation pull request; each activation stays its own decision |
| B5 | **`cleanup.yml` did not install the SDK.** `cleanup.py` imports boto3, which `setup-python` does not ship (the F-13 defect). A2's plan job would fail. | the template | **fixed in this change**: the hash-pinned install before the credentials, in the three jobs, with a test |

## 3. The changes in this pull request

- **B1, ECS workload settings.**
  - `modules/ecs` gains `workload` (plain values and secret references) and
    `families_with_workload` (default `pipeline`).
  - The campaign root passes:
    - `DBT_TARGET=s3`;
    - `LAKEHOUSE_DATA_PATH=s3://<lakehouse bucket>/lakehouse`;
    - each database's host and name, with `SSLMODE=require`;
    - `PDR_DEPLOYMENT_ID`.
  - User and password are references into the RDS-managed master secrets
    (`<secret>:username::`, `<secret>:password::`). The execution role already had
    `ReadDatabaseSecret`, so no IAM change is needed. `pdr_adapters.environment` builds the DSNs
    from the parts.
  - Tests:
    - the pipeline gets the settings and the other families none;
    - a name is never both a value and a secret;
    - the emulator endpoint and the `s3_emulator` target are refused (12 `terraform test` runs,
      offline).
  - `rds` gains `secret_arns_by_name` and `database_names` outputs.
- **TLS guard (a vulnerability, D-88 criterion).** Upstream patches 0001 and 0002 and
  `storage.s3_client` use plain HTTP with credentials when `LAKEHOUSE_S3_ENDPOINT` is set (the
  local emulator). Nothing sets it on AWS today. Two layers now refuse it:
  - `pdr-step` refuses with a configuration error when `PDR_PLATFORM=aws` and either the
    endpoint or `DBT_TARGET=s3_emulator` is set, before any input or command
    (`tests/test_step_plain_http.py`);
  - the ECS variable validation refuses the same settings.
- **B5:** the cleanup template, with `test_f13_every_role_job_installs_the_hash_pinned_sdk_before_credentials`.
- **Records:** [A1b results](a1b-results.md) and this document.

## 4. B2: data between the workload's tasks (decision)

| | Alternative | Changes | Effort (estimate) | Cost (estimate) |
|---|---|---|---|---|
| a | **One task for the whole upstream sequence.** C1's workload runs `seed`, `pbm`, `synthea`, `ingest` (which includes the loads and dbt), then `cdc-check`, in one Fargate task, as upstream's own CI does on one machine. `lakehouse-full-refresh` stays for C2. | the spec in `campaign.py` (a one-task `RunTask` instead of the state machine); document 16's C1 row amended | 2 to 3 h offline | within the model (one long task instead of seven short ones) |
| b | **A preparation state machine plus generated data in S3.** A new `prepare` machine runs `seed`, `pbm` and `synthea`. `pdr-step` copies the generated directories (`data/synthea/fhir`, the PBM feed) to the lakehouse bucket under the deployment's prefix, and restores them before `load-fhir` and `load-pbm`. Then `lakehouse-full-refresh` runs unchanged. | adapters (copy and restore, with SHA-256), a new ASL, `campaign.py` spec, IAM unchanged (the task role already has the lakehouse bucket) | 5 to 7 h offline | about the same, plus S3 requests |
| c | EFS shared by the tasks | a new network-attached file system, its IAM and security groups, mount targets | more than 7 h | a new resource and cost |

**Recommendation: (b).**
- It keeps C1's acceptance as approved: `lakehouse-full-refresh` on AWS, as in document 16.
- It is the same path C2 will need at 10× and 30×. Adopting (a) would defer this work, not
  remove it.
- It needs no new resource type and no IAM change.
- (a) is the fallback if the owner prefers the shortest path to a first C1.

**What both leave open.** Which inputs the task downloads. Without `PDR_INPUTS`, upstream
downloads with its own pins (Synthea and ICD-10 by SHA-256; the validator by version; NDC weekly,
unpinned). Uploading the staged inputs (`tools/inputs/stage.py`) to the input bucket at deploy is
backlog item 0.8-24. That gap is about the provenance of the evidence, not a blocker for a smoke.

## 5. B3: C1's release identity (decision)

| | Alternative | Changes |
|---|---|---|
| a | **A campaign candidate.** `release-gates.json` gains a candidate entry, such as `v0.8.0-rc.1`, with `status: candidate` and `cloud_deployment_permitted: only_with_explicit_authorization`. The preflight admits a candidate through `gate_condition` and stops running the release gate. The publication accepts `vX.Y.Z-rc.N` tags. The release workflow is left as it is. | `release-gates.json` (a change that needs the owner's approval by its own rule), `publish.yml`, the campaign template, `preflight.py`, tests |
| b | Tag `v0.8.0` on the C1 commit | none to the tools, but the tag claims a release that C2 to C4 have not validated; any later fix needs another version |

**Recommendation: (a).** It is the separation the C1 readiness record already asked for, and no
release is claimed before its evidence exists. The candidate tag is not a GitHub release.

## 6. Preparation by track

### A2 (cleanup plan, no deployment)

- **Prerequisites:**
  - B5 (this change);
  - `cleanup.yml` activated in its own pull request (B4);
  - the environment `aws-campaign-cleanup` with `PDR_CLEANUP_ROLE_ARN` (exists);
  - the cleanup role trusts `cleanup.yml` on `main`.
- **Run:** one `workflow_dispatch` with `mode: plan`, and a deployment ID in the valid format that
  is absent from the registry, such as `smoke-12122300-a2test`.
- **Positive:**
  - the plan job's credentials work with the read-only session policy (692 characters, inside the
    2,048-character limit). This shows AWS accepts the session policy.
  - the inventory reads succeed.
- **Negative:** the plan refuses with "no registry entry". No lease and no AWS write; the verify
  job is not reached.
- **Session policies, what A2 shows and does not show:**
  - the plan session policy is accepted, and the plan writes nothing;
  - **a denied write under the session policy is not attempted.** The workflow makes none, and
    adding one would change an operational file. The narrowing stays shown by simulation (S1 to
    S5) and by the static test.
  - The verify session policy (868 characters) is first used in C1.
- **Stop:**
  - any write;
  - a `held` lease;
  - any job other than plan running;
  - a refusal other than the registry one.
- **Evidence:** the sanitized plan report and the job log; the operator's read-back shows the
  state bucket unchanged.
- **Cost:** under USD 0.001 (S3 and tagging reads). Authorization block O-1.

### F-12 (DryRun of the NAT gateway and endpoint denies)

The protocol is [section 7 of the F-12 record](f12-nat-endpoint-protection.md), unchanged:
- a disposable, non-default VPC created for the test;
- gateway S3 endpoints per tag case, and one private NAT gateway with no Elastic IP;
- a temporary role with the planned cleanup policy and both managed policies, assumable only by
  the owner's session;
- `DryRun=true` for the tag cases, and one real delete of the legitimate endpoint;
- teardown in a `finally`, then an empty inventory.

The policy it tests is applied now (section 1), so the test reads the live policies.

- **Code path:** `tests/test_f12_nat_endpoint.py`, with 20 tests and their mutations. The
  inventory keeps only the deployment's resources; the cleanup refuses anything outside the
  deployment's VPC.
- **Protection:**
  - the default VPC is never a target;
  - every call names a resource created in the same session, and the script refuses a VPC it
    did not create.
- **Cost:** under USD 0.05 (the private NAT gateway for at most 30 minutes).
- **It needs:** an IAM change (the temporary role) and resource creation. Authorization block O-1.
- **Still to write (offline, about 2 h):** the script `tools/validation/f12_dryrun.py`, with
  moto tests for the teardown on every failure path.

### TLS

| Option | What it shows | Exposure |
|---|---|---|
| T1: one signed request over plain HTTP to the state bucket | the live `DenyInsecureTransport` (403 naming a resource-based deny) | the request's signature and session token cross the network in clear text. The secret key does not. The exact request can be replayed for up to 15 minutes. |
| T2: an anonymous request over HTTP | nothing: it is denied whether or not the statement exists | none |
| T3: **no plain-HTTP request** | the live policy has the statement (read-only `GetBucketPolicy`, compared before C1); the simulator (B8); **the code can never send credentials over HTTP on AWS** (the guard of section 3, and boto3's HTTPS default with no `endpoint_url` on AWS) | none |

**Proposal: T3.** The material risk is the project's own code sending credentials in clear text.
The new guard removes it. The bucket statement is a second layer, already shown as configured
and simulated.

T1 would add live evidence for that second layer at the cost of a real, if short-lived, exposure.
That trade is not proportional for a smoke campaign. The limit stays recorded: the deny is not
shown by a live request.

### Publication

**Ready:**
- the template, with these steps:
  - build without credentials;
  - a rebuild without cache with an identical image ID;
  - an offline smoke test;
  - an SBOM (syft pinned by digest);
  - the Grype gate;
  - an archive hash;
  - an immutable push under a candidate tag;
  - the registry's scan;
  - the release tag on the same digest;
  - a provenance attestation;
  - sanitized `digests.json`;
- the registry: immutable tags, scan on push, lifecycle rules (untagged 1 day, candidates
  14 days, the last releases kept);
- the role, with its trust and its push permission.

**Missing:**
- the environment `aws-publish` (branch `main`, the owner as required reviewer, no admin bypass)
  and its secret `PDR_PUBLISH_ROLE_ARN`, set from standard input
  ([setup](aws-preflight-setup.md), section 3);
- activating `publish.yml` (B4);
- the release identity (B3).

**Cost:** the registry at about USD 0.20 a month, already in the USD 0.31 recurring; one
publication, a few cents of storage. Authorization block O-2.

### C1

- **Ready, offline:**
  - the controller with preflight, deploy, smoke, export, destroy, audit and reconcile;
  - the lease windows;
  - the estimate of USD 2.16 to 2.26 of USD 3;
  - job timeouts;
  - the emergency procedures ([runbook](c1-operations-runbook.md)).
- **Missing:** B2 and B3 (decisions, then offline work), B4 (the activation), the publication,
  A2, F-12 and the watchdog dry-run rehearsal.

**Go/no-go checklist (all must hold at dispatch):**
1. `main` CI green; the activated `campaign.yml` equal to its approved hash.
2. A2 and F-12 recorded as passed; the watchdog dry-run rehearsal clean, its schedule disabled.
3. `images/digests.json` holding the published pipeline digest, merged by the owner.
4. The registry has no active entry, and no `held` lease exists.
5. The budgets read: spend this month plus the C1 estimate under USD 3 for C1 and under USD 50
   in all.
6. The preflight passes: candidate admitted, estimate, account and region, lease coverage.
7. The owner available for the deploy approval and for the whole window (at most 2 hours); the
   emergency runbook at hand.
8. Stop conditions agreed:
   - any failed stage;
   - a destroy or audit disagreement;
   - an estimate above the allocation;
   - an unexpected resource.

## 7. Remaining critical path and effort (estimates)

| Step | Who | Effort |
|---|---|---|
| Decisions B2 and B3 | owner | one review |
| B2 (b) and B3 (a), offline, one pull request | Claude | 6 to 9 h |
| F-12 script, offline | Claude | 2 h |
| Activation pull request: `cleanup.yml` and `publish.yml`, with the generalized check (B4) | Claude, then the owner merges | 2 to 3 h |
| `aws-publish` and its secret | owner | 10 min |
| A2 run; F-12 run; watchdog dry-run rehearsal | Claude under block O-1 | 1 to 1.5 h, including AWS waits |
| Publication of the pipeline image; digests pull request | Claude under block O-2, the owner approves the job and merges | 1 h, including the reproducibility rebuild |
| Operational `campaign.yml` activation pull request | Claude, then the owner merges | 1 h |
| C1 execution 1 | Claude under block O-3, the owner approves the deploy | 2 h window |

**Total:** about 16 to 21 hours of Claude's work, offline and operational. The owner's
interventions are about 6 reviews or approvals, listed in section 8. These are estimates, not
measurements.

## 8. Next operational authorization blocks (proposed; none granted)

| Block | Scope | Depends on | Limits | Stops on |
|---|---|---|---|---|
| **O-1** | merge of the activation pull request for `cleanup.yml`; one A2 plan run; the F-12 DryRun (temporary role, disposable VPC, private NAT gateway, gateway endpoints; teardown); one manual watchdog dry-run invocation | B4 merged | USD 0.10 in all; 1 hour; only the named resources; no default-VPC target | any unexpected write, refusal or residual; teardown failure |
| **O-2** | creating `aws-publish` and its secret (owner); activating `publish.yml`; the candidate tag (B3 a); one publication of `pipeline` | O-1, B3 | one image, the registry only; under USD 0.25 a month of storage | a reproducibility mismatch; Critical findings; a scan timeout |
| **O-3** | activating the operational `campaign.yml`; C1 execution 1 (and 2 under its own gate) | B2, O-1, O-2, the checklist | USD 3; 2 h per execution; us-east-1; the authorized account | the checklist's stop conditions |

The owner's own interventions stay:
- the merges;
- the GitHub environment and secret;
- the deploy approvals;
- the decisions on B2 and B3.
