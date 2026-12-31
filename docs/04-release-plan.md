# Release plan and prioritized backlog

Status: **approved** with AWS v0.1.0 (2026-12-07). Authorized now: AWS v0.1.0 to v0.4.0, all local or on free
CI, **USD 0.00 of AWS spend**, no `terraform apply`, no AWS resource, no paid API call. Every later
release is **blocked** (gates in [`release-gates.json`](../release-gates.json)).

## Release map

| AWS release | Upstream | Content | Status | AWS spend |
|---|---|---|---|---|
| v0.1.0 | v3.5.0 | Architecture and FinOps foundation | **released 2026-12-07** ([notes](releases/v0.1.0.md)) | 0 |
| v0.2.0 | v3.5.0 | Infrastructure as Code, offline validation | **released 2026-12-07** ([notes](releases/v0.2.0.md)) | 0 |
| v0.3.0 | v3.5.0 | Runtime and data platform adapters, local execution | **released 2026-12-08** ([notes](releases/v0.3.0.md), with a correction) | 0 |
| v0.4.0 | v3.5.0 | DevSecOps, FinOps and lifecycle controls, local simulations | **released 2026-12-08** ([notes](releases/v0.4.0.md)) | 0 |
| v0.5.0 | v3.6.0 | Upstream v3.6.0 integration | **in progress**: assessment approved with conditions (D-46 to D-51); pin moved; integration local and in free CI ([as built](13-upstream-v3.6.0-impact.md#11-as-built-integration-local-and-free-ci-only)) | 0 |
| v0.6.0 | v3.7.0 | Upstream v3.7.0 integration | **blocked**: v3.7.0 not released | 0 |
| v0.7.0 | v3.9.0 | Upstream v3.9.0 integration, final plan for approval | **released** (local only, D-71) | 0 |
| v0.8.0 | v3.9.0 | First cloud campaign: smoke, then 1x/10x/30x | **blocked** | by authorization (plan: 3 + 12 + 10) |
| v0.9.0 | v3.9.0 | Optimization and evidence | **blocked** | by authorization (plan: 10) |
| v1.0.0 | v3.9.0 | Consolidated release | **blocked** | 0 |

The phases of the first brief map onto releases: Phase 0–1 → v0.1.0; Phase 2 → v0.2.0; Phase 3 →
v0.3.0–v0.4.0; Phase 4 → v0.8.0 (smoke); Phases 5–7 → v0.8.0; Phase 8 → v0.9.0; Phases 9–10 → v0.9.0–v1.0.0.

## What can be done independently of upstream v3.6.0–v3.8.0

Everything in v0.1.0–v0.4.0 is built against v3.5.0 and designed so later upstream releases
change the workload image, not the infrastructure: the IaC modules, the adapters' interfaces
(storage, database, execution, secrets, metrics), the lifecycle and teardown, the cost model, the
release gates and CI. What **depends** on upstream and is therefore deferred: the evidence package
format (upstream ADR 0002, on main, reused when released), the benchmark run times and sizing
(v3.6.0), API persistence and load testing (v3.7.0), the authorization server design (v3.8.0).

## Item template

Every item states: objective · dependencies · approach · acceptance criteria · tests · expected
cost · upstream compatibility · risks and limitations · evidence. Complexity S/M/L. All items in
v0.1.0–v0.4.0 have an expected AWS cost of **USD 0.00**; any free CI use is on GitHub-hosted
runners. Rollback for every item is reverting its pull request; no item has cloud state to undo.

---

## AWS v0.1.0 — Architecture and FinOps foundation (upstream v3.5.0)

| ID | Item | Size | Status |
|---|---|---|---|
| 0.1-01 | Repository structure, upstream pin, release gates | S | done (draft) |
| 0.1-02 | Upstream assessment, component inventory, known limitations | M | done (draft) |
| 0.1-03 | Architecture alternatives, diagrams, decision matrix, ADRs | M | done (draft) |
| 0.1-04 | Compatibility matrix | S | done (draft) |
| 0.1-05 | Pricing snapshot, cost model, campaign estimates, monthly simulator | M | done (draft); `--set` what-if overrides with unit tests, 2026-12-07 |
| 0.1-06 | Resource lifecycle policy | S | done (draft) |
| 0.1-07 | Multicloud workload contract | M | done (draft) |
| 0.1-08 | Security requirements | S | done (draft) |
| 0.1-09 | Experimental methodology | S | done (draft) |
| 0.1-10 | Risk register, approvals list | S | done (draft) |
| 0.1-11 | Local checks in CI (JSON parses, links resolve, cost model reproduces, no account IDs in the tree) | S | done 2026-12-07; [CI run](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/47940378708) green |
| 0.1-12 | Architecture review and approval record | S | done 2026-12-07: decisions D-08 to D-19, [release notes](releases/v0.1.0.md), tag v0.1.0 |

Details of the items still open:

- **0.1-05 (remainder, done 2026-12-07).** Objective: what-if runs of the monthly simulator. Approach: `--set
  M2-continuous-api.hapi_tasks=4` style overrides in `cost/estimate.py`. Acceptance: overrides
  change only the named parameter; output records them. Tests: unit tests of the expression
  evaluator (operators allowed, names unknown, anything else refused). Evidence: `cost/estimate.json`
  regenerated identically from the committed snapshot.
- **0.1-11.** Objective: keep the documentation honest automatically. Approach: a GitHub Actions
  workflow running `python cost/estimate.py` (fails on a campaign over its allocation), JSON
  validation, a link checker, and a grep for 12-digit numbers and ARNs. Acceptance: green on the
  default branch. Risks: none. Evidence: workflow run.
- **0.1-12.** Acceptance criteria of v0.1.0 (from the plan): architecture reviewed and approved;
  cost model reproducible; every assumption documented ([05-approvals.md](05-approvals.md)); no AWS
  resources provisioned; no upstream changes. Evidence: the approval recorded in 05-approvals.md
  and in the release notes, the v0.1.0 tag.

## AWS v0.2.0 — Infrastructure as Code (upstream v3.5.0)

| ID | Item | Objective | Approach | Acceptance | Tests | Size |
|---|---|---|---|---|---|---|
| 0.2-01 | Terraform skeleton | Two roots (`guardrails`, `campaign`), pinned versions, provider `default_tags`, account and region validation | ADR 0007 | `fmt -check`, `validate` pass; wrong account or region fails at plan with mocks | `terraform test` with `mock_provider` | S |
| 0.2-02 | Network module | VPC, one public and two private subnets, S3 gateway endpoint, no NAT by default; NAT optional (M profiles) | ADR 0004 | Private subnets have no internet route; NAT absent unless the profile asks | Plan assertions; Checkov | M |
| 0.2-03 | Security groups | Tasks: no inbound, egress 443 and 5432 to DB SG; DB: 5432 from task and Lambda SGs only | — | Policy test: no `0.0.0.0/0` inbound anywhere | conftest on plan JSON | S |
| 0.2-04 | IAM module | Task execution role, one task role per family, Step Functions role, Lambda roles, GitHub OIDC role (repo + environment `sub`), watchdog role with tag conditions | Least privilege; no `*` actions on `*` resources except where AWS requires | Policy tests: no wildcard admin, OIDC `sub` pinned, deletes conditioned on `pdr:project` | conftest; offline policy linting (parliament or Checkov) | M |
| 0.2-05 | S3 module | Input (versioned), lakehouse, evidence (versioned) buckets; BPA, SSE-S3, TLS-only policy, lifecycle expiry, `force_destroy` in experiment profiles | ADR 0006 | Policies pass; destroy plan empties buckets | Plan assertions | S |
| 0.2-06 | ECR module | Repositories per image, immutable tags, scan on push, lifecycle policy, `force_delete` in experiment profiles | — | As above | Plan assertions | S |
| 0.2-07 | RDS module | Two PostgreSQL 16 instances, parameter groups (`rds.logical_replication=1`, `max_slot_wal_keep_size=1GB`, `rds.force_ssl=1`), managed master secret, no public access, `skip_final_snapshot`, `delete_automated_backups`, backup retention 0–1 in experiments, class from an allowlist | ADR 0005 | Allowlist enforced by variable validation; policies pass | `terraform test` | M |
| 0.2-08 | ECS module | Cluster, task definitions (pipeline, API stack, utility, load), sizes from an allowlist, `stopTimeout`, log configuration, arm64/x86 selectable, Spot capacity provider optional | — | Size outside allowlist fails validation | `terraform test` | M |
| 0.2-09 | Observability module | Log groups with 1-day retention (experiments), alarms optional, SNS topic | — | Retention set on every group | Plan assertions | S |
| 0.2-10 | Step Functions + EventBridge modules | State machines from JSON definitions (built in v0.3.0) with timeouts; schedules disabled by default | ADR 0003 | Every task state has `TimeoutSeconds`; schedules `DISABLED` unless the profile enables them | conftest on definitions | M |
| 0.2-11 | Optional ALB module | For M profiles only; off in every experiment profile | — | Absent from experiment plans | Plan assertions | S |
| 0.2-12 | Budget and guardrails module | Budget with 5/10/20/35 notifications, SNS, watchdog Lambda and schedule (code in v0.4.0) | ADR 0008 | Present only in `guardrails` root | `terraform test` | M |
| 0.2-13 | Deployment profiles | `local`, `smoke`, `standard`, `benchmark`, `ha` variable files | — | Each profile plans with mocks; each has a cost estimate (`cost/estimate.py` profile mapping) | CI matrix | S |
| 0.2-14 | Static validation in CI | fmt, validate, tflint, Checkov or Trivy config, conftest | — | Green; findings either fixed or waived with a reason | CI | S |

Upstream compatibility: the modules take image digests, sizes and environment as inputs; nothing
upstream-specific is hardcoded. Not verifiable offline (listed in the release notes): IAM
evaluation, service quotas, RDS parameter acceptance per engine version, wal2json availability,
real resource creation order. Evidence: test and scan reports, plan JSON from mocked runs, cost
per profile.

## AWS v0.3.0 — Runtime and data platform adapters (upstream v3.5.0)

| ID | Item | Objective | Approach | Acceptance | Tests | Size |
|---|---|---|---|---|---|---|
| 0.3-01 | Container build strategy | Pipeline image (Python 3.12, pinned requirements, Java 17 for Synthea and the validator, DuckDB extensions pre-installed), API images; multi-stage; non-root | Upstream checked out at the pinned SHA in the build, not vendored | Images build for amd64 and arm64; digests and SBOMs recorded in `upstream.lock` | `docker buildx` in CI; import smoke test per arch | M |
| 0.3-02 | Input staging | Download, verify and record every external input (Synthea, validator, FHIR packages, CMS, FDA NDC, sql-on-fhir) into a local directory that mirrors the input bucket | ADR 0004 | Same SHA-256 on two runs (NDC: recorded per snapshot) | Unit tests; CI | S |
| 0.3-03 | Storage adapter | Lakehouse data path on local disk or S3, chosen by environment; DuckDB secret creation | ADR 0005 | 1x pipeline passes with an S3 emulator (MinIO or LocalStack) and with local disk | Local integration test | M |
| 0.3-04 | Database adapter | DSNs from environment or Secrets Manager (stubbed locally), TLS options, a non-superuser role like RDS's | — | Upstream CDC, cdc-check and reconciliation pass as a non-superuser locally | Local integration test | M |
| 0.3-05 | Slot drill adapter | Drill without `pg_switch_wal()`/`CHECKPOINT` | R-02 | Same alerts, loss and recovery as upstream's drill, locally | Local test, both variants | S |
| 0.3-06 | Batch execution contract | One entry point per step (`seed`, `ingest`, `dbt`, …) with exit codes, timeouts, structured result JSON | 06-workload-contract.md | Every Makefile step of the Quickstart callable through it | Unit + local | M |
| 0.3-07 | Step Functions definitions + local harness | ASL for the three DAGs and the benchmark; run locally against Compose | ADR 0003 | Order, retries, advisory lock and timeouts behave as specified | Local harness tests | M |
| 0.3-08 | Logging and metrics interfaces | JSON logs to stdout; resource sampling from cgroup v2 (replacing `docker stats`); CPU model recorded | — | Same metrics names as the upstream benchmark where measurable; new ones namespaced | Unit tests | S |
| 0.3-09 | Benchmark execution framework | Upstream `scale_benchmark.py` driven through adapters (reset by database drop/recreate, sampling by cgroup) without changing its steps | — | Local 1x run equals upstream local run (dbt tests, EXCEPT ALL on gold, dataset fingerprint) | Local equivalence report | L |
| 0.3-10 | Checks adapter | `docker exec/stop/start/restart` in the API checks mapped to an execution backend (Compose locally, ECS later) | — | Upstream API, security and prior-auth checks pass locally through the adapter | Local integration | M |
| 0.3-11 | Arch compatibility | arm64 and x86 at 1x locally (emulated arm64 if no arm host) | R-18 | Same outputs on both | Local | S |

Constraints from the plan, kept: no upstream performance or identity change re-implemented; no
Splink threshold or quality gate modified; FHIR authorization not redesigned; no new
interoperability semantics. Evidence: local equivalence report, image digests, the list of AWS
behaviors not verifiable locally.

## AWS v0.4.0 — DevSecOps, FinOps and lifecycle controls (upstream v3.5.0)

| ID | Item | Objective | Acceptance | Tests | Size |
|---|---|---|---|---|---|
| 0.4-01 | CI workflows | Lint, tests, builds, scans on every pull request | Green | CI | S |
| 0.4-02 | OIDC templates | Trust policy and role templates, not applied | Policy tests pass | conftest | S |
| 0.4-03 | Dependency scanning | pip-audit (or OSV-Scanner) on pinned requirements; Dependabot | No unwaived high findings | CI | S |
| 0.4-04 | Container scanning | Trivy or Grype on each image; SBOM (Syft) | No unwaived critical findings | CI | S |
| 0.4-05 | IaC security scanning | Checkov/Trivy config, tflint, conftest policies | Green | CI | S |
| 0.4-06 | Preflight | Release gate, account and region inputs, estimate within authorization, inputs verified, no active campaign | Each failing condition blocks with a clear message | Unit + simulation | M |
| 0.4-07 | Approval and cost gates | GitHub environment with required reviewers; cost gate from `cost/estimate.py`; **deploy job disabled by default** | Deploy unreachable without the gate's authorization flag and an approval | Simulation | S |
| 0.4-08 | Release gate check | CI reads `release-gates.json` and refuses a release tag whose requirements are unmet | Negative tests: missing evidence, wrong upstream SHA, spend > 0 before v0.8.0 | Unit tests | S |
| 0.4-09 | Lifecycle workflow (simulated) | Preflight → Deploy → Smoke → Benchmark → Export → Destroy → Audit → Reconcile with a fake cloud backend | Success, failure, cancellation and timeout paths each reach Export and Destroy | Local simulation tests | L |
| 0.4-10 | Evidence export and reconciliation schema | AWS facts added to the upstream package format; reconciliation record schema (02-cost-estimate.md §6) | Package verifies; reconciliation validates against schema | Unit tests | M |
| 0.4-11 | Watchdog | Lambda code with dry-run; tag + registry + expiry rule | Never selects an untagged, foreign or unexpired resource in tests | Unit tests with a fake inventory (moto) | M |
| 0.4-12 | Destroy and residual audit | Terraform destroy wrapper, tag-scoped sweep, per-service listing | Simulation finds planted leftovers; never lists foreign resources | moto-based tests | M |
| 0.4-13 | Cost meter | Estimated spend from running resources × snapshot; restricted at 20, shutdown at 35 | Thresholds trigger in simulation | Unit tests | S |
| 0.4-14 | Sanitizer | Account IDs, ARNs, endpoints, tokens removed from logs and evidence | Planted values removed and counted | Unit tests | S |

Not verifiable before an authorized campaign (stated in the release notes): real IAM permissions,
OIDC federation, resource creation and destruction, billing data, the watchdog against real APIs.

---

## AWS v0.8.0 — C1 prerequisites and open items

Open items found while preparing C1 and D-73 (2026-12-10). Each needs its own approval where it
touches AWS. The expected AWS cost is USD 0.00, except where an item says otherwise.

| Item | What | Gate | Before |
|---|---|---|---|
| 0.8-01 | **Done 2026-12-11.** V-1: `aws-oidc-check` run 48700735970 passed under the full trust, so IAM evaluates `job_workflow_ref` ([evidence](evidence/v0.8.0/v1-oidc-check.md)) | owner authorization of the run (given) | D-73 acceptance (accepted) |
| 0.8-02 | **Done 2026-12-11.** Guardrails root applied at `46197cc`: 1 imported (the OIDC provider), 29 added, 1 changed (provider tags), 0 destroyed; state migrated to the created bucket ([evidence](evidence/v0.8.0/guardrails-apply.md), [17 §10](17-oidc-iam-roles.md#10-importing-the-oidc-provider)) | owner authorization of plan, import and apply (given) | C1 |
| 0.8-03 | **Done 2026-12-11:** secret removed (owner); workflow and exception removed (PR #6, `50d3166`); role deleted by the owner; CloudTrail shows no assumption after V-1 ([evidence](evidence/v0.8.0/temporary-role-retirement.md)). Retire the hand-made role ([17 §11.6](17-oidc-iam-roles.md#116-retiring-the-temporary-role-after-the-guardrails-roles-pass-their-checks)) before `PDR_DEPLOY_ROLE_ARN` is added | owner | C1 deploy |
| 0.8-04 | `cleanup.yml`: manual, reviewer-free emergency cleanup with `pdr-github-cleanup` (destroy, tag sweep, deregistration). Design approved with refinements (D-76, D-77). **Implemented offline 2026-12-11 (PR #11, `11c345a`; review fixes in PR #12)**: lease A-71, plan, execute and verify stages, the not-runnable template, tests and 28 detected mutations ([document 19, section 12](19-cleanup-workflow-design.md)). Not run on AWS | owner merges PR #12; moving the template into `.github/workflows/` and any run need separate authorization | C1 |
| 0.8-13 | Watchdog lease integration and act-mode criteria ([document 21](21-watchdog-lease-integration.md), A-72 to A-76; IAM changes W1 narrowing, W2 Step Functions reads). Watchdog stays disabled, in dry-run. **Implemented offline 2026-12-11 (D-79, D-80)**: lease protocol, activity signals, W1 and W2 in Terraform source, 33 tests, 18 mutations ([document 23](23-watchdog-lease-implementation.md)); not applied; simulation scenario (test 20) pending | approval of A-72 to A-76; implementation offline; apply and activation each under separate authorization | C1 (gate 3 of document 19, section 8) |
| 0.8-14 | Campaign controller `tools/lifecycle/campaign.py` with the campaign side of the lease (C1 gate 7). **Implemented offline 2026-12-11 (D-80)**: stages, Terraform supervision, 30 tests, 15 mutations ([document 22](22-campaign-controller.md)); open A-77 to A-80 | approval of A-77 to A-80; C1 authorization for any real run | C1 |
| 0.8-15 | Break-glass wrapper `tools/lifecycle/breakglass.py`: authorization record, operator identity, lease (holder `breakglass`), intent, timeout, suspend detection, audit record. **Implemented offline 2026-12-11 (D-80)** ([document 24](24-break-glass-wrapper.md)); a discipline, not an IAM control | none for offline use; any real use is an emergency procedure of document 19, section 10 | C1 (emergency path) |
| 0.8-16 | **A-80 gate (deferred by D-81 to before C2):** `GetObject`/`PutObject` on `leases/*` for `pdr-github-run`, so benchmark jobs can renew the campaign lease. Not granted now (least privilege); A-77 and C1 do not depend on it. Steps: IAM change, Terraform plan, policy simulation, real validation (level A1), negative tests (W4 still denies unconditional writes and deletes), apply authorization | owner approval of each step | **C2 (mandatory)** |
| 0.8-17 | HAPI restart persistence for Patient Access and Provider Access, and the API recovery paths, on AWS (moved from C1 by A-79, D-81) | C3 authorization; the A-53 fixed k6 digest | **C3 (mandatory)**; release v0.8.0 |
| 0.8-18 | **F-12 (D-82):** NAT gateway and VPC endpoint removals have no `ec2:Vpc` key. Six tag denies (`pdr-github-network-guardrails`, restated for the watchdog) and fail-closed code checks of the deployment's VPC and name. **Implemented offline 2026-12-12** ([record](evidence/v0.8.0/f12-nat-endpoint-protection.md)); new plan and M-pre from `e5183ae`; **applied 2026-12-12 (D-83)** ([record](evidence/v0.8.0/guardrails-apply-e5183ae.md)); plan without changes and level M after the apply ([record](evidence/v0.8.0/guardrails-post-apply-validation.md)). Open: the dry-run validation (level A, protocol reviewed), required before C1 | owner approval of the validation | C1 |
| 0.8-19 | **A1 (W4 and the lease protocol on real S3).** A1a (2026-12-12, the operator's session) **complete with limitations**: the first run stopped at step 6 ([record](evidence/v0.8.0/a1a-lease-validation.md)); it was resumed from step 7 under D-84 ([record](evidence/v0.8.0/a1a-resumption.md)). Ten contests, one winner each; deletions refused by W4; both test leases `released`. W4's wildcard statements are not shown: S3 refuses both forms (501). Open: plain HTTP (simulator only, review before C1); A2; **A1b**. The environments were reconciled on 2026-12-12 (`aws-preflight`, `PDR_STATE_BUCKET`). Option B (D-85) was prepared offline: a validation-only `campaign.yml` (structural lock, 31 mutations, 16 rehearsal scenarios; [design](evidence/v0.8.0/a1b-option-b.md)). **A1b complete (D-88, 2026-12-12):** run 49024253617, 29/29 checks in the four roles, the workflow disabled after the run, the operator's read-back agreeing ([results](evidence/v0.8.0/a1b-results.md)) | owner approval of each step | C1 |
| 0.8-20 | **F-13: the campaign jobs never installed boto3.** `campaign.py` imports boto3 for its `aws` backend, and `setup-python` does not include it. Found by reading while preparing A1b ([record](evidence/v0.8.0/a1b-option-b.md), section 5). **Corrected offline (2026-12-12, owner's authorization):** `tools/requirements-aws.txt` (hash-pinned, `--require-hashes --no-deps`) is installed before the credentials of every role job of the inactive template; checked in a fresh environment. To confirm at C1, whose first AWS stage is the first real use | owner approval | C1 |
| 0.8-21 | **B1: ECS workload settings.** The task definitions carried no lakehouse, dbt or database settings. Now `workload` in `modules/ecs`, wired by the campaign root, with secrets referenced from the RDS-managed master secrets, and the emulator settings refused ([C1 readiness](evidence/v0.8.0/c1-readiness.md), section 3) | `terraform test` | C1 |
| 0.8-22 | **B2: data between the workload's tasks.** `LoadFhir` and `CdcSync` need the outputs of `synthea` and `seed`, which no C1 task produces. Alternatives (a) one task, (b) a `prepare` machine with the generated data in S3 (recommended), (c) EFS ([C1 readiness](evidence/v0.8.0/c1-readiness.md), section 4). **Done offline (D-89, option b):** `prepare` (seed, pbm, synthea), `smart-key-writer`, SHA-256 artifacts per deployment ([C1 path](evidence/v0.8.0/c1-path.md)) | done offline; verified only at C1 | C1 |
| 0.8-23 | RDS CA bundle in the pipeline image, so the databases use `sslmode=verify-full` instead of `require` (encrypted, server not verified). Not blocking (D-88) | review | after C1 |
| 0.8-24 | **External inputs of the workload (blocking for C1 since rc.5 execution 1).** The staged inputs never reached the tasks, and the earlier "not blocking for a smoke" was wrong ([record](evidence/v0.8.0/c1-rc5-execution-1.md)). **Implemented offline 2026-12-22 (D-105):** a lock with fixed versions, SHA-256, publisher and licence (NDC pinned to a dated archive copy); the deploy fetches and checks them before the lease and any resource, then uploads them to the deployment's input bucket; the smoke checks S3's own checksums before the first state machine; `PDR_INPUTS` in the task definitions; `pdr-step` on AWS refuses to start without them. No IAM or workflow change ([review](evidence/v0.8.0/c1-contract-review.md)) | review and merge | **before any new candidate** |
| 0.8-25 | **B3: C1's release identity.** The preflight refuses `v0.8.0` (blocked) and runs the release gate; `publish.yml` needs a `vX.Y.Z` tag. Alternatives (a) a campaign candidate `v0.8.0-rc.N` (recommended), (b) tag `v0.8.0` ([C1 readiness](evidence/v0.8.0/c1-readiness.md), section 5). **Done offline (D-89, option a):** `candidates` in `release-gates.json`, `tools/release/candidate.py`, `gate.py` refuses non-final versions; rc.1 `proposed` ([C1 path](evidence/v0.8.0/c1-path.md)) | rc.1 authorization (owner) | C1 |
| 0.8-26 | **B4: activation of `cleanup.yml`, `publish.yml` and the operational `campaign.yml`.** **Done offline (D-89):** `check_repo.py` gains a fixed table for `cleanup.yml` and `publish.yml` (reviewed source, manifest with SHA-256, byte-for-byte copy; a missing manifest refuses), with the A1b exception unchanged; the operational `campaign.yml` changes that table at O-3. The `cleanup.yml` activation is prepared as a draft pull request ([O-1](evidence/v0.8.0/o1-preparation.md)) | owner merges each activation | A2, publication, C1 |
| 0.8-27 | `disable-retry` in the operational templates' credentials steps, as in A1b (D-87). Retries of the token and assume-role calls are not a material risk; deferred by D-88 | review | after C1 |
| 0.8-28 | **F-12 DryRun script** `tools/validation/f12_dryrun.py`: disposable VPC, seven gateway endpoints, one private NAT gateway, a temporary role copying the cleanup role's policies, DryRun per case, teardown in `finally` on the run's ledger only (moto tests, 11). **Prepared (D-89); the run is block O-1** ([O-1](evidence/v0.8.0/o1-preparation.md)) | O-1 authorization | C1 |
| 0.8-29 | **TLS follow-up (D-89):** besides the emulator settings, botocore's `AWS_ENDPOINT_URL*` overrides are refused on the real-AWS paths (`pdr-step` on aws, `campaign.py` before any session, the ECS variable validation, the F-12 script). Emergency paths (`cleanup.py`, break-glass) are deliberately not gated (never blocked); the operator's own profile configuration is outside the check. The bucket's `DenyInsecureTransport` stays shown by simulation only | review | C1 |
| 0.8-30 | **Smoke job 55 min, campaign lease TTL 8,700 s** (B2): C1's smoke runs 11 tasks (estimate 25 to 40 min); the emergency cleanup waits up to 25 min longer after a dead run (about USD 0.17 at most, estimate) | done offline; confirm against the C1 timings | C1 |
| 0.8-31 | Tag ruleset refusing updates and deletion of `v*` tags, so a candidate's tag stays on its pinned commit (B3) | owner (repository settings), before O-2 | C1 |
| 0.8-32 | **F-12 first run stopped on EC2 throttling** (`RequestLimitExceeded` at the fifth endpoint creation; nothing left). Creation calls now retry only on throttling, bounded, with `ClientToken` ([O-1 results](evidence/v0.8.0/o1-results.md)) | fixed offline; re-run under O-1 | C1 |
| 0.8-33 | **F-12 second run: 13/15.** NAT gateway 7/7; endpoint cases `deployment malformed` and `Name foreign` inconclusive (their DryRun calls throttled; one attempt by protocol). Prepared: `--only endpoints` (no NAT gateway) and DryRun spacing ([O-1 results](evidence/v0.8.0/o1-results.md)) | third run: owner decision | C1 |
| 0.8-34 | **F-12 third run (`--only endpoints`): 8/8.** The two cases inconclusive in the second run are shown denying; F-12 concluded, 15/15 across runs 2 and 3 ([O-1 results](evidence/v0.8.0/o1-results.md)) | done | C1 |
| 0.8-35 | **O-2 blocker 1: reproducible images.** A-81 fix applied (commit time, timestamp rewrite, no pip cache or build logs) on a dedicated pinned BuildKit builder; pipeline and api measured reproducible ([O-2 preparation](evidence/v0.8.0/o2-preparation.md)) | review and merge | O-2 |
| 0.8-36 | **O-2 blocker 2: a candidate cannot pin the commit it runs on** (`publish.yml` and `campaign.yml` compare the pin, read from `HEAD`, with `HEAD`). **Decided (a), [ADR 0011](adr/0011-candidate-identity.md), implemented offline** ([O-2 preparation](evidence/v0.8.0/o2-preparation.md), section 2) | review and merge | O-2 |
| 0.8-37 | **Evidence Collector (C1 prerequisite).** Profile `pdr-evidence-contract 1.0.0`, now `pdr-aws-evidence-profile 2.0.0` under the EEF (72 indicators: 58 required for C1, 10 complementary, 3 for C2 and C3, 1 future), collection in deploy, smoke (after each execution), destroy, export and report; the report and the second execution need complete required evidence; offline fixture package ([record](evidence/v0.8.0/evidence-collector.md)) | review and merge | C1 |
| 0.8-38 | `cloudwatch:GetMetricData` on the audit role for database and per-task metrics (USD 0.01 per 1,000 metrics). Not needed by any required C1 indicator | design approval | future |
| 0.8-39 | **EEF adopted on AWS** ([ADR 0012](adr/0012-eef-adoption.md)): kit 1.0.0 vendored unchanged from the GCP repository at `3db0f9a`, AWS adapter to `pdr.cec/1.0` in every evidence package, AWS platform schema v1, sanitizer pack from the repository table, conformance K1–K8 in CI; profile 2.0.0 refuses masked required evidence ([record](evidence/v0.8.0/eef-aws.md)). **Done** (#55); the kit snapshot is replaced under 0.8-41 | — | C1 |
| 0.8-40 | Proposals for a later EEF kit version, to the owner: experimental equivalence criteria; a common convention for collection profiles | owner decision | future |
| 0.8-41 | **Published EEF kit 1.0.0 adopted** ([ADR 0013](adr/0013-eef-kit-1.0.0-published.md), D-92): tag `eef-kit-v1.0.0` (tar SHA-256 `70718580…`) replaces the `3db0f9a` snapshot, unchanged; `eef.lock` and root `KIT-MANIFEST.json`; AWS platform schema in `eef/providers/aws/`, applied by `eef.providers.aws.platform`; adapter 1.0.0; profile 2.0.1; conformance K1–K9 in CI; earlier work and evidence kept ([record](evidence/v0.8.0/eef-kit-1.0.0-reconciliation.md)) | review and merge, before X; X = its merge commit | C1 |
| 0.8-42 | Kit conflicts found on AWS, to the owner and the source repository for the next kit version: K-1 (K9 refuses a provider platform schema where the core reads it), K-2 (`aws-minimal.json` does not follow `platform.aws` v1); with 0.8-40's two proposals. On a fixed kit release: one pull request, schema moved into the kit if it ships there | owner decision; GCP kit release | future |
| 0.8-43 | **Pin blocked by state-asserting tests (found before pinning, 2026-12-13).** Six tests asserted the state before O-2 and O-3 (rc.1 `proposed`; no active `publish.yml`; the A1b copy at the campaign path). Tests are fixed at the candidate's commit (ADR 0011), so the O-2 and O-3 record pull requests would have turned CI red. Each test now accepts only the earlier state or the exact activated one (byte-for-byte copy accepted by the activation exception; authorized with a full pinned commit and its approval row). Shown by running the suite in the current state and with the O-2, digest and O-3 records applied. X moves from the merge commit of #55 to the merge commit of this fix; rc.1 was never pinned or tagged, so no candidate is consumed ([go/no-go](evidence/v0.8.0/c1-go-no-go.md) §8) | review and merge, before X | C1 |
| 0.8-44 | **Online candidate check before pinning (found before the O-2 tag, 2026-12-13).** `publish.yml` checks the candidate online. Condition 8 looks for each required test's successful job on the commit or an ancestor within 200 commits. The dispatched lifecycle runs were 243 commits old, and the pre-pin simulation ran `--offline`. Resolved for rc.1 without changing the candidate: the four lifecycle scenarios were dispatched on a temporary branch at X ([O-2 record](evidence/v0.8.0/o2-publication.md) §5). Improvement: before pinning, run `candidate.py` online and renew dispatched runs on the commit | after C1 (code fixed at X) | future |
| 0.8-45 | **Registry scan wait race in `publish.yml` (O-2 first run, 2026-12-13).** `aws ecr wait image-scan-complete` ran 2 s after the push and ended on `ScanNotFoundException`; the basic scan completed 18 s after the push (Critical 0). The release tag and the attestation were not reached ([O-2 record](evidence/v0.8.0/o2-publication.md) §6). Fix in the template: poll until the scan exists, treating `ScanNotFoundException` as pending | next candidate (code fixed at X) | future |
| 0.8-46 | **C1 attempt 1 failed before apply (run 49138425217, 2026-12-13); corrections for rc.2** ([ADR 0014](adr/0014-rc2-c1-corrections.md), [record](evidence/v0.8.0/c1-attempt-1.md)): D1 release pattern in Terraform; D2 inventory and IAM (watchdog tag read, KMS and SQS listing, deprecated logs API, audit S3 fail-open, campaign SNS topic not creatable); D3 scan wait (0.8-45); D4 online pre-pin check (0.8-44); D5 export after a failed deploy. Matrix tests relating AWS calls to role permissions; minimal authenticated read-only validation after the guardrails apply. No resource was created; the registry entry and lease await recovery | ADR 0014 approval; implementation; guardrails apply; rc.2 | C1 |
| 0.8-47 | **rc.2 implementation (D-95, offline).** D1 to D5 as ADR 0014 amended; the IAM compatibility matrix (420 rows, 0 mismatches; 24 on `main`'s policies), `iam_render.py --check` in the Terraform check, `iam_simulate.py` for the authenticated replay; 25 new mutations; rc.1 `retired`, rc.2 `proposed` with the cumulative cap ([record](evidence/v0.8.0/rc2-implementation.md)) | owner merge; guardrails apply; authenticated validation | C1 |
| 0.8-48 | **Service-linked roles for ECS and RDS (found by the matrix, 2026-12-13).** Absent from the account (measured); no GitHub role may create them. Created by the guardrails root (`service_linked_roles`) | guardrails apply | C1 |
| 0.8-49 | **Load balancer permissions for the ALB profiles (found by the matrix, not changed).** The deploy role cannot create, and the cleanup role cannot delete, load balancers, target groups and listeners | design decision before an `enable_alb` profile | C2, C3 |
| 0.8-50 | **Recovery of `smoke-12131709-1158` (path B, D-95).** `cleanup.yml` plan now (old IAM, expected `inconsistent`, the authenticated evidence of D2); after the guardrails apply: plan, execute, verify, independent audit, registry reconciliation, each under its own authorization | **done 2026-12-13**: cleanup execute run 49174478987, registry `audited-clean`, lease released; independent inventory 0 resources ([record](evidence/v0.8.0/rc2-authenticated-validation.md#7-recovery-completed-2026-12-13-after-64)) | C1 |
| 0.8-51 | **Guardrails topic in the inventory (ADR 0014, D2 amendment).** The authenticated cleanup plan after the guardrails apply failed only on `messaging`: `DenyAlertTopicChanges` refuses the tag read of the guardrails topic. The inventory identifies it by exact name in the listed account and region; the deny is kept. No IAM change | correction pull request; owner merges, then dispatches the cleanup plan | C1 |
| 0.8-52 | **Keyed cleanup handoff.** The recovery execute (run 49171278579) refused an empty plan ("cannot be checked without its salt"), and `allowed_keys` would raise on any non-empty one. Both since A-71; corrected with the first tests of the `cleanup.yml` path | correction pull request; owner merges | C1 |
| 0.8-53 | **Plan salt visible in the public step logs.** GitHub prints the step environment, so the salt that keys the published handoff is readable; the only non-public part of a key is the account ID. Fixed with 0.8-52: the account ID is replaced in each key before hashing (no secret, workflow or IAM change). Exposure so far: none | with 0.8-52 | C1 |
| 0.8-54 | **Pre-pin check and IAM replay judged the wrong thing (found at 2d31add).** `prepin.py` read each lifecycle run's own conclusion, but failure, cancel and timeout end failed by design; the `verify` job is the pass/fail, as the required tests already map. `iam_simulate.py` sent context values with the placeholder account (iam:CreateRole read as a deny) and two ECS list rows used a cluster ARN IAM does not scope them to. Fixed; the authenticated replay is repeated on the new commit | correction pull request; new X2 after merge | C1 |
| 0.8-55 | **State-asserting pre-pin test.** `test_prepin` read the live `release-gates.json` and failed once the rc.2 records authorized the candidate (#67 CI). Fixed with a pre-pin view of the gates. Rule restored: before a records pull request, apply the records on the candidate commit and run the unit suite (the rc.1 pre-pin simulation) | correction pull request; new X2 | C1 |
| 0.8-56 | **Tag-triggered workflows on a candidate tag.** Pushing `v0.8.0-rc.2` started `release`, `k6`, `ducklake-stress` and `equivalence`; all four fail on a candidate tag by design or by runner environment (same on rc.1). (Correction, 2026-12-23: for `equivalence` this was wrong, see 0.8-98.) Noise, not a gate: the candidate's checks are `requirements.json`, `prepin.py` and `candidate.py --from-tag`. Proposal: skip these workflows on `-rc.` tags. | CI optimization pull request (after C1) | v0.8.0 |
| 0.8-57 | **EEF report charts: visual improvements** (editorial). Not a C1 blocker. | **done** (#120): [derived reports](evidence/v0.8.0/eef-editorial/README.md). | v0.8.0 |
| 0.8-58 | **EEF report version label**: the reports must show the candidate's version correctly (editorial). Not a C1 blocker. | **done** (#120): [derived reports](evidence/v0.8.0/eef-editorial/README.md). Later runs: fixed in the collector, tested offline only. | v0.8.0 |
| 0.8-59 | **Engineering-effort indicators consolidated** (time, CI, approval wait, interventions, rework, targeted versus full runs) in one EEF view (editorial). Not a C1 blocker. | **done** (#120): [derived reports](evidence/v0.8.0/eef-editorial/README.md). Hours worked, review time and AI assistant time were never recorded and stay unavailable. | v0.8.0 |
| 0.8-60 | **Infrastructure planned, provisioned and removed** shown side by side in the EEF report (editorial). Not a C1 blocker. | **done** (#120): [derived reports](evidence/v0.8.0/eef-editorial/README.md). For rc.3 and rc.4 the removal per resource was not recorded. | v0.8.0 |
| 0.8-61 | **Estimated and billed costs consolidated** in one EEF view, billed kept `pending` until reconciled (editorial). Not a C1 blocker. | **done** (#120): [derived reports](evidence/v0.8.0/eef-editorial/README.md). The bill of rc.5 to rc.7 stays pending (0.8-05). | v0.8.0 |
| 0.8-96 | **EEF report fields left "unavailable" by the first complete C1** (rc.7): the dataset section and generator, the dbt version, FHIR resource counts by type. Found on 2026-12-22. The original evidence is not modified; a fix applies to later runs. Not a C1 blocker. | **done** (#120): [derived reports](evidence/v0.8.0/eef-editorial/README.md). Recovered for rc.7. The collector change is tested offline only: the next authorized run is its first proof. | v0.8.0 |
| 0.8-97 | **Proposals for the shared EEF kit** (source repository, not changed here): wrap captions and labels that leave the chart; round axis ticks; draw the architecture when a resource phase is a count, not only `true`; keep planning limits apart from estimates of the run. Seen in the rc.7 report. The generator 1.1.0 is the reference for the future editorial standard of the three clouds (owner, 2026-12-23); the other repositories are not changed now. | owner, next kit release | after C1 |
| 0.8-62 | **D-1, tag on create (ADR 0015, D-97):** `DenyControlTagRewrite` denied the tag writes of creating calls in IAM, Logs, Secrets Manager, RDS, ECS and SNS (C1 rc.2 cycle 1). One deny per control key comparing resource and request tags, in a deploy-only policy. Read-only simulation: 34 scenarios, 0 mismatches. | rc.3 implementation pull request, then a guardrails apply (owner) | v0.8.0 |
| 0.8-63 | **S-1, effective evidence retention (ADR 0015, D-97):** after a refused export, `force_destroy` deleted the "kept" evidence bucket and the registry followed the intention (`destroyed`), not the observation. | rc.3 implementation pull request | v0.8.0 |
| 0.8-64 | **IAM matrix creation context:** creating calls are modelled with `aws:ResourceTag/*` equal to the request tags (the model gap behind 0.8-62), with mutations. | rc.3 implementation pull request | v0.8.0 |
| 0.8-65 | **Observation:** `iam:CreateRole` without the control tags is allowed (simulation 2-iam); only the provider's default tags add them. Assessed in the rc.3 targeted review. | rc.3 targeted review | v0.8.0 |
| 0.8-66 | **Step Functions validation call (C1 rc.3 cycle 1, run 49437070391).** The provider (v6.75.0, `CustomizeDiff`) calls `states:ValidateStateMachineDefinition` in every plan with a known, changed definition. The deploy role lacked it (five state machines failed after 125 of 130 were created), and so did the cleanup role, whose `terraform destroy` plans first: cleanup execute 49459007598 stopped there before deleting anything (CloudTrail). Fixed in the rc.4 implementation: allowed to deploy and cleanup on `"*"` in the region (the action has no resource type or condition key), matrix phase `plan`, negative control, 4 IAM mutations | rc.4 implementation (done); guardrails apply in the operational package | C1 |
| 0.8-67 | **RDS-managed master secret refused the destroy (same run).** RDS names it `rds!db-<uuid>` and copies the instance's tags to it; the name check refused the deployment and nothing was removed. Fixed in #75: accepted only with the association proven both ways (owning service, reserved tag, the instance's `MasterUserSecret`), then left to RDS | done (#75); in rc.4 | C1 |
| 0.8-68 | **Recovery waits for the lease of a finished campaign run.** The cleanup may take over only after the lease expires (max runtime 22,500 s) and the holder is proven inactive; the recovery of `smoke-12150119-3eff` waited from 02:04Z to 03:55Z with two `db.t4g.small` running (about USD 0.07/h). Assess, without weakening it, whether a holder proven completed by the GitHub API may be taken over before the expiry | rc.4 review | C1 |
| 0.8-69 | **The sweep does not wait for in-flight RDS deletions (cleanup execute 49459007598).** It deleted the instances asynchronously and went on, so 10 dependents failed with `DependencyViolation`; a second plan then stopped on a deleted topic still in the state (state probe fixed in #76). Root cause of that run (CloudTrail): `terraform destroy` stopped in its plan on the missing validation call (0.8-66), so the sweep did everything. With 0.8-66 fixed the destroy removes dependents in order; the sweep is the fallback. Fix later: wait for in-flight deletions (bounded) before the dependents, and publish the sanitized destroy output | after C1 (fallback path only) | C1 |
| 0.8-70 | **Campaign IAM roles were invisible to the audit (cleanup execute 49459007598).** The inventory lists no IAM and the sweep removes no role, so after the failed destroy the audit named 10 residuals while the campaign roles stayed (removed by the next run's `terraform destroy`). Had the sweep removed the rest, the deployment would have been `audited-clean` with live roles. Fixed in the rc.4 implementation: a role left in the campaign state is residual in the cleanup verify and the campaign destroy; the plan leaves roles to terraform destroy. No IAM change | rc.4 implementation (done) | C1 |
| 0.8-71 | **S3 tag-on-create refused, provider fallback (observed, not blocking).** The provider creates buckets with tags (`CreateBucket` with tags needs `s3:TagResource`); denied three times, it created them untagged and tagged them afterwards (`PutBucketTagging`), also after an `s3:ListTagsForResource` denial. A short window without tags at creation. Assess allowing `s3:TagResource` with the request-tag conditions of D-1 | after C1 | C1 |
| 0.8-72 | **Hypothesis: ECS `RunTask` with `PropagateTags` and `ecs:TagResource`.** The state machines start tasks with `PropagateTags: TASK_DEFINITION`; the states role has no `ecs:TagResource`. The ECS documentation evaluates it only for tags specified in the request; the AWS CDK `EcsRunTask` construct grants none with propagated tags. Unproven either way; not added preventively. If C1 smoke fails on it, the step fails and the normal destroy runs; the fix is `ecs:TagResource` with `ecs:CreateAction = RunTask` on campaign tasks | observe in C1 smoke | C1 |
| 0.8-73 | **Independent audit blind to campaign roles missing from the state.** 0.8-70 reads the roles left from the Terraform state; with no state, a stale one or an inconsistent one (an interrupted apply), a live campaign role was invisible, because the inventory lists no IAM. Found in the D-99 validation (confirmed by code inspection). The independent audit (audit role, `iam:ListRoles` already granted by `ReadOnly`) now lists the deployment's roles under `/pdr/` by name prefix; a failed listing is a listing error (fail-closed), and a role found demotes `audited-clean` through the reconcile job. No IAM, workflow or watchdog change | fixed (rc.4 independent audit pull request) | before C1 |
| 0.8-74 | **Second-execution gate not cumulative across candidates.** `second_execution_gate` checks E1 + max(1.08, E1) + 0.30 against the campaign allocation (USD 3) without the USD 0.27 recorded by rc.1 to rc.3. With E1 above USD 1.08 it would pass while the cumulative total exceeds USD 3 (E1 = 1.24: 2.78 by the gate, 3.05 cumulative). Cycle 1 is unaffected: the admission checks the estimate against the candidate's cap (USD 2.73, ADR 0014), and the cost guard does not stop a single execution before 6.54 h. To fix before any cycle 2 authorization: the gate takes the earlier candidates' recorded spend. **Mandatory blocker of cycle 2** (D-99) | confirmed (code inspection); cycle 2 only | blocks cycle 2 **Implemented offline 2026-12-21 (D-102):** `cumulative_finance` in `tools/lifecycle/campaign.py`. It counts earlier candidates (booked as a floor, billed gross when higher), the next execution and the reserve, against the C1 cap, the candidate cap and the overall budget less the reserve; missing evidence refuses. 8 tests, 5 mutations. Effective on merge |
| 0.8-75 | **CI/CD optimization (owner's priority, 2026-12-15).** CI exceeds 20 minutes a validation and keeps growing; repeated tests, CI and merge waits inflate the development cost. This is the **first development activity after the next C1 attempt**, whatever its result, once the cleanup and any recovery are complete. Not before. Scope:
1. Workflows and their critical path.
2. The last 20 representative runs, split into queue, setup, dependencies, tests and artifacts.
3. Redundant tests.
4. Parallelization.
5. Safe caching.
6. The mutation strategy.
7. A fail-closed impact matrix by change type (documentation, evidence records, code, Terraform, IAM, security, release). Full regression for cross-cutting changes, unknown impact and release preparation.
8. Whether each secondary workflow is needed.
9. The GCP project's practices, read only.
10. Measurements before and after.

Engineering targets, not results:
- −60 % on routine validations;
- documentation 1–3 min;
- point fixes 3–5 min;
- infrastructure 5–8 min;
- IAM and security 5–10 min;
- full regression 8–12 min.

Constraints:
- no loss of effective security coverage;
- no test removed for metrics;
- no masked failure or unconditional required check;
- reproducibility and provenance kept;
- no added cost;
- no change to `main` protections without approval;
- no GCP or Azure change.

EEF:
- CI time before and after (median, p95);
- runner minutes;
- merge wait;
- redundant runs removed;
- controls preserved;
- measured gain.

Input recorded so far: the D-99 revalidation times (rc.4 authorization record). **Phases 1 and 2 prepared offline 2026-12-16 after the C1 rc.4 recovery, not applied** (owner-only package of eight patches with checksums; the owner applies them, the automation account has no workflow scope): editorial and records lanes judged from the base commit, targeted and sharded mutations, parallel IAM mutations with a baseline (0.8-78), lifecycle tests in isolated groups, a bounded pull retry by digest, no secondary workflows on candidate tags (0.8-56), fidelity tests for 0.8-76 and 0.8-77. Offline measurements (local machine, not CI): lease mutations 4.2 min in two parts, IAM mutations 296 s to 80 s, lifecycle tests 1061 s to 195 s, records lane 7 s; CI gains are projections until the acceptance runs. Making `mutations` and `classify` required is approved in concept, after real CI proof and the owner's final authorization of the ruleset change. **Done 2026-12-16:** #86 merged at `e5663aa`; full validation 7.4 to 8.0 min against 20.2 min (measured); seven required checks ([acceptance](evidence/v0.8.0/ci-075-acceptance.md)) | done | done |
| 0.8-76 | **Results directory on the read-only root filesystem (C1 rc.4 cycle 1, run 49917263176).** The pipeline image sets `PDR_RESULTS_DIR=/opt/upstream/results`; the workload task runs with a read-only root filesystem and only `/scratch` writable, so `Seed` exited 1 three times (`OSError: [Errno 30]`). Fidelity tests prepared offline in 0.8-75 (a contract expected to fail until the fix, and a reproduction). Fix: the results directory under a writable mount, and an offline container smoke test with `--read-only` | design approval | **before any new candidate (blocking)**. Implemented offline 2026-12-21 with 0.8-83 (branch `rc5-fixes`) |
| 0.8-77 | **Versioned evidence reads denied to the cleanup role (run 49917263176).** After a successful export, the destroy verifies the evidence bucket by reading objects by `VersionId`, which needs `s3:GetObjectVersion`; the cleanup role grants `s3:GetObject` and `s3:ListBucketVersions` only (IAM simulation: implicit deny). Fidelity tests prepared offline in 0.8-75. Fix: the permission on the evidence objects only, an IAM matrix row derived from the call, a guardrails plan and apply under separate authorization | design approval; IAM apply approval | **before any new candidate (blocking)**. Implemented offline 2026-12-21 (branch `rc5-fixes`): statement `EvidenceVersionReads` on `pdr-<env>-*-ev-*/evidence/*`, 4 mutations, matrix rows; not applied (Merged in #99 (`7c168b8`). Authorization package: [cleanup-079-authorization](evidence/v0.8.0/cleanup-079-authorization.md)) **Done 2026-12-21 (D-101):** [results](evidence/v0.8.0/cleanup-079-results.md) |
| 0.8-78 | **Vacuous IAM mutation detections (found 2026-12-16 in 0.8-75).** The IAM mutation runner copied `infra/` only; `budget-guardrails` and `roots/guardrails` package `lifecycle/` (`archive_file`), so their tests failed even unmutated and six of 77 mutations counted as detected without proof. The 0.8-75 runner copies `lifecycle/` and requires a passing unmutated baseline: 77 of 77 detected with a valid baseline (offline). Fixed: merged with #86 | done | done |
| 0.8-79 | **Retained evidence bucket of `smoke-12162214-c469`.** Kept intentionally by the rc.4 recovery (`evidence=keep`): the `delete-verified` path needs the 0.8-77 permission. Registry `destroyed`, not `audited-clean`. Its lifecycle expires objects after 7 days and noncurrent versions after 1 day (not changed); byte-identical copies in the campaign run's `campaign-evidence` artifact (expires 2027-03-16) and the owner's folder (sealed archive with checksum). Remove it safely through `cleanup.yml` `delete-verified` after the 0.8-77 fix, under authorization, then an independent audit before `audited-clean` | 0.8-77 fix; owner's authorization | after the 0.8-77 fix (Authorization package with 0.8-77: [cleanup-079-authorization](evidence/v0.8.0/cleanup-079-authorization.md); preferred before 2026-12-23 21:00 BRT (lifecycle expiry), hard stop 2026-12-24 21:00 BRT) **Done 2026-12-21 (D-101):** [results](evidence/v0.8.0/cleanup-079-results.md) |
| 0.8-80 | **No scheduled pipeline runs (owner's request, 2026-12-21).** The weekly `schedule` triggers of `images` and `k6` are removed; no workflow has one now. Both still run on changes to their paths and by manual dispatch. Consequence: a new vulnerability in an unchanged image no longer shows by itself. The gate that matters stays: `publish.yml` scans before any publication. Dispatch `images` by hand before a candidate. Not changed: Dependabot's weekly check (not a pipeline), the campaign schedules (`schedules_enabled = false` in every profile) and the watchdog's (`DISABLED`) | done | done |
| 0.8-81 | **New Critical findings in Debian's perl** (CVE-2026-151128, CVE-2026-151129, `Module::Load` before 0.40), found by the scheduled `images` run 50834442778 on 2026-12-21: all four images blocked. Debian lists trixie and sid as vulnerable, with no fixed version (checked 2026-12-21). `publish.yml` would refuse rc.5. Options: wait for the fix and renew the base digests, or a waiver with a reason and a short expiry **Investigation 2026-12-21:** the Debian tracker lists bookworm, trixie, forky and sid all vulnerable, with no fixed version, so no other Debian base helps. `perl-base` is Essential and is flagged in all four images; the full `perl` comes with `postgresql-client` (pipeline) and the PostgreSQL image (legacy-db). A non-Debian base (Alpine, distroless) changes the runtime libraries: it is a design change with an ADR and new equivalence evidence. **No security exception (D-100):** wait for the official fix and rebuild on the new base digest; no candidate is published with a blocking Critical. **2026-12-22:** no Debian fix yet (tracker: all releases vulnerable, no DSA; upstream Module::Load 0.40). Proposed resolution: remove every package of the perl source from the final images (`images/noperl.sh`, one layer, same configuration); scan passes on all four images with no new waiver ([record](evidence/v0.8.0/perl-0.8-81-resolution.md)) | implemented, awaiting the owner's approval (D-103) | **before the rc.5 publication (blocking)** |
| 0.8-82 | **`cryptography` pin against upstream's.** #78 moved it to 51.0.1 in `tools/requirements-dev.txt`, which repeats upstream's pins (50.0.2). `ducklake-stress` could not install, and the adapted side of `equivalence` and `regression` would have run a different version from the reference. Pin restored; Dependabot ignores `cryptography` and `pyjwt`, like the other repeated pins | done | done |
| 0.8-83 | **Upstream's working tree on the read-only root filesystem** (extends 0.8-76, found offline 2026-12-21). `synthea` and `dbt` write inside `/opt/upstream`, so fixing the results directory alone would fail at the next step. `/scratch` may also be owned by root on Fargate, because no image declares a `VOLUME` (documented by AWS, not measured). [rc.5 design proposal](evidence/v0.8.0/rc5-design.md). Implemented offline 2026-12-21 (branch `rc5-fixes`): working copy in `pdr-step`, declared volumes, clean failure on an unwritable volume, read-only image smoke checks (not yet run: needs Docker in CI) | design approval | **before any new candidate (blocking)** |
| 0.8-84 | **Mutation runners passed on an empty selection (found 2026-12-21).** `--only` with an unknown name ran nothing and exited 0 (`0 of 0 mutations detected`). Both runners now exit 2; regression test in `tests/test_iam_mutations_runner.py` | done (branch `rc5-fixes`) | with rc.5 || 0.8-83 | **Upstream's working tree on the read-only root filesystem** (extends 0.8-76, found offline 2026-12-21). `synthea` and `dbt` write inside `/opt/upstream`, so fixing the results directory alone would fail at the next step. `/scratch` may also be owned by root on Fargate, because no image declares a `VOLUME` (documented by AWS, not measured). [rc.5 design proposal](evidence/v0.8.0/rc5-design.md) | design approval | **before any new candidate (blocking)** |
| 0.8-85 | **Account baseline outside the cost model** (billing reconciliation 2026-12-21). IAM Identity Center's multi-Region customer managed KMS key (primary us-east-1, replica us-west-2, created 2026-12-07) costs USD 2 a month gross at list price: the largest line of the period (USD 0.88 of 1.36). **Decided (D-100):** kept, classed as an administrative cost of the account outside the project; no Identity Center change, deletion or migration. [Record](evidence/v0.8.0/billing-2026-12-21.md) | **closed** (off the rc.5 critical path) | — |
| 0.8-86 | **In-run cost guard not cumulative** (rc.5 contract review). `cost_guard` stops a run at 90 % of the campaign allocation from the run's own projected cost; it ignores what earlier attempts spent, so one long run could pass the cumulative cap before the guard stops it. The admission and the second-execution gate already count earlier spend. Fix: the guard's limit is what the candidate may still spend. [Review](evidence/v0.8.0/rc5-contract-review.md) **2026-12-22:** `run_budget` from the shared basis of 0.8-74; the preflight hands it to the deploy, which records it; the guard stops at 90 % of it; cleanup never needs it. 13 tests, 8 mutations, register `c1-run-budget` | implemented | before the rc.5 pin |
| 0.8-87 | **IAM simulation rework (D-101).** Parallel runs hit IAM throttling (17 errors, no policy mismatch); a folder given as `--out` lost one complete run. Fixed: `--out` is checked before any call (exit 2), and a throttled call is retried with growing waits (1 to 30 s); other errors stay errors. 3 tests | done | — |
| 0.8-88 | **C1 allocation USD 4.00 and rc.4 retirement (D-102).** `cost/cost-model.json`: C1 3 → 4, C2 12 → 11 (total 50, reserve 15). `release-gates.json`: rc.4 `retired`, USD 0.25 recorded. `cost/campaign-ledger.json`: billed gross by campaign (rc.3 and rc.4 USD 0.41 together, provisional) and project operations outside campaigns. C1 recorded so far USD 0.52; the next candidate's cap is at most USD 3.48 | done on merge (the owner's final confirmation) | — |
| 0.8-89 | **DSNs from parts broke upstream's SQL (R-1).** `environment.build_dsns` quoted each value; upstream embeds both DSNs in DuckDB SQL string literals, so `cdc-sync` and dbt would have failed in C1's `lakehouse-full-refresh` on ECS (rc.3 and rc.4 stopped before it). Fixed: values without quotes; one that needs quotes is refused unshown. 2 tests ([R-1](evidence/v0.8.0/r1-readonly-dbt.md)) | done | — |
| 0.8-90 | **Mutation runner could run stale bytecode.** `lease_mutations.py` reuses a copy of the tree, and Python accepts a `.pyc` by the source's size and mtime in whole seconds: a mutant of the same size written in the same second ran the previous mutant's code. On `main` (run 50948877027, attempt 1) `c86-deploy-without-the-run-budget` was reported as surviving after `c86-earlier-candidates-ignored` (same size); the safeguard and its test were sound. Fixed: no bytecode is written; 1 test. Merge only after C1: a change outside the records refuses rc.5 (ADR 0011) | done on merge | — |
| 0.8-91 | **The provider keys did not fit their secret (found by the new R-1, 2026-12-22).** At 1x there are 300 providers; their PEM files are 101,700 bytes as one JSON object, over the 65,536 bytes of a Secrets Manager value, so `smart-key-writer` would have failed after a passing lakehouse refresh. Each key is now stored as its private value (about 28 KB in all) and `key_init` writes back the same PEM. The writer also no longer depends on who owns an undeclared key volume | done offline; review and merge | **before any new candidate** |
| 0.8-92 | **dbt's summary was not collected.** dbt 1.12 adds `REUSED=` to its final line and the collector's pattern did not match, so `quality.dbt_summary` (complementary) would have been missing from a passing run. Fixed | done offline; review and merge | with rc.6 |
| 0.8-93 | **`wal2json` on RDS: not a blocker at today's default version; check it before each deploy.** PostgreSQL 16.15 added `output_plugin_libraries`, which refuses `wal2json` by default (measured on plain 16.16). The campaign follows AWS's default minor version, which is **16.13** in us-east-1 (read-only query, 2026-12-22, authorized by the owner), before that change. The `postgres16` family does not list the parameter, so it could not be set there. If AWS moves the default to 16.15 or later, `cdc-sync` is unproven again ([review](evidence/v0.8.0/c1-contract-review.md)) The deploy also checks the version RDS created, before any processing. | go/no-go check; the in-run check is done offline | the go/no-go of each candidate |
| 0.8-94 | **Local validation from the deployed contract.** `tools/contract/`: `render.py` (task definitions, state machines and policies from Terraform), `requirements.py` (what each C1 step needs against what it gets; in the Terraform check), `run.py` (R-1: the workload from the task definitions alone). Later: `run.py` in the `images` workflow (a workflow change) | done offline; review and merge | with rc.6 |
| 0.8-95 | **The permissions boundary refused a call of the state machines (blocking for C1, found by rc.6 execution 1).** `OneRunAtATime` calls `states:ListExecutions`; the states role allowed it, `pdr-boundary` did not ([record](evidence/v0.8.0/c1-rc6-execution-1.md)). Fixed: the boundary allows it on campaign state machines only, and `requirements.py` evaluates every campaign grant with the boundary | **done**: applied (D-108), proven in AWS by rc.7 | closed |
| 0.8-05 | Cost Explorer in the cost model: price in the snapshot, a cap line in `cost/cost-model.json`, tag activation, `reconcile.yml` | approval of the line and workflow | the first real Cost Explorer query |
| 0.8-06 | Benchmark credentials over one session (R4): split the job (recommended), refresh in the job, or a longer run-role session | design approval | **C2 (mandatory)** |
| 0.8-07 | `publish.yml` with `pdr-github-publish` in `aws-publish` | design approval | registry publication, C3 digest. **A-81 implemented offline 2026-12-11**: persistent `pdr-images` in the guardrails stack, push only by the publish role, digest-only consumption, template with scan, SBOM, provenance ([document 26](26-image-registry.md)); registry not created, nothing published, environment not created |
| 0.8-08 | IAM Access Analyzer external-access check in the residual audit (R3a, R3b) | design approval | C1 audit (best effort), C2 (mandatory) |
| 0.8-09 | A-62 follow-up: FHIR validation instability on tag `v0.7.0` (ci-matched x86_64, NOT SHOWN EQUIVALENT). **Cause established 2026-12-23:** failed connections to a public terminology server, on upstream's side too ([triage](evidence/v0.8.0/fhir-validation-triage-0.8-09.md)). Upstream v3.10.0 keeps the dependency. Proposal: label such a case inconclusive, never equivalent, and repeat it whole. No change to gates, thresholds or exclusions **2026-12-24:** [plan](evidence/v0.8.0/fhir-terminology-proposal.md), decided (D-121): label "inconclusive", never an approval; study of record and replay. **Not a blocker of C2 in its present scope; still a blocker of any claim of equivalence that depends on this validation.** | owner's decision on the proposal | any claim of equivalence that depends on this validation (D-121) |
| 0.8-10 | Upstream v3.10.0 (Phase 12), D-74. **Adopted offline 2026-12-23** (D-110): [results](18-upstream-v3.10.0-impact.md#7-implementation-log-and-differences-d-110) | owner's review and merge | C2 |
| 0.8-98 | **The equivalence matrix could not run its adapted side from 2026-12-12 to 2026-12-23**: the plain-HTTP guard also refused the matrix's local emulator. rc.1 to rc.4 failed for this, rc.5 to rc.7 did not run it ([record](evidence/v0.8.0/equivalence-gap-0.8-98.md)). Narrow exception, with positive and negative tests | done offline; review and merge | with 0.8-10 |
| 0.8-99 | **Two adapted-side failures in the equivalence run at `69320d8`, one attempt each, cause not proven** ([record](evidence/v0.8.0/equivalence-51335162343.md)). The logs that would prove it were not kept: the snapshot now keeps the validator's, gateways' and FHIR servers' logs, sanitized, outside the comparison | targeted tests, proposed to the owner ([summary](evidence/v0.8.0/equivalence-51345476082.md)); no further full matrix before them | any claim of equivalence for the two cases |
| 0.8-100 | **Repeatable synthetic changes in the `ci` equivalence suite.** Upstream's `cdc-check` changes data without a seed, so two correct runs can differ, as the dbt warning did at `69320d8` ([record](evidence/v0.8.0/equivalence-51335162343.md)). `ci-matched` already fixes the batch. The initial Synthea generation varies too, and failed `ci-matched` x86_64 at `d1363e8` ([record](evidence/v0.8.0/equivalence-51337719009.md)), so a seed for the changes is not enough. Evaluate both; it changes the experiment, so it needs its own decision. **Studied offline 2026-12-23** (D-111): [proposals](evidence/v0.8.0/targeted-tests-d111.md#34-proposal-for-the-owners-decision). **Implemented as method 2** (D-112): [record](evidence/v0.8.0/equivalence-method-2.md) | done: the first matrix with method 2 passed ([record](evidence/v0.8.0/final-validation-776a493.md)) | evaluation before C2 |
| 0.8-101 | **Peak memory of `dbt build` about 20% higher in upstream v3.10.0** (median 2.3 to 2.8 GB on the reference side, 1x). Regression method 1 had accepted it as run-to-run variation. Likely cause, not proven: the rewritten test of FHIR references ([record](evidence/v0.8.0/regression-method-2.md#3-the-memory-of-dbt-build-in-v3100)) **2026-12-24:** [plan](evidence/v0.8.0/c2-memory-performance-plan.md); starting point approved (D-121). | accepted for C1 only, up to 1.5 times v3.9.0 (D-114). **To evaluate:** growth with the volume; memory of the whole task, not only of the dbt process; sizing at 1x, 10x and 30x (v3.6.0 already peaked at 9.7 GB at 30x, R-22); effect on time, cost and out-of-memory risk; relation with the new FHIR reference checks | **required before C2** |
| 0.8-102 | **Performance gates.** Regression method 2 hardly sees slowdowns under two times, and an inconclusive measurement is no evidence of equal performance ([limits](evidence/v0.8.0/regression-method-2.md#5-what-the-rule-does-on-preserved-runs)) **2026-12-24:** [plan](evidence/v0.8.0/c2-memory-performance-plan.md); starting point approved (D-121). | own gates for time, memory, capacity and cost (D-113); compare on equal processors: the machines alone moved the total time from 86 to 140 s ([record](evidence/v0.8.0/regression-51410989139.md)) | **required before C2** |
| 0.8-103 | **Sanitizing could break JSON inside a string, and miss a value after an escaped line break.** Found in the kept files of the double C1 run; no verdict changed ([record](evidence/v0.8.0/c1-local-51414317898.md#the-sanitizer-corrected-08-103-d-116)) | **done** offline (D-116): JSON is sanitized as JSON; proved byte for byte on the existing artifacts; derived evidence with new checksums | with #121 |
| 0.8-104 | **Compare an AWS run with the approved C1 baseline.** Two gaps: no reader for campaign evidence, and the campaign did not keep the result of each dbt node, the warnings and the coverage, which were lost with the logs. The smoke stage now records them (`smoke/exact/`), and `tools/contract/compare_aws.py` applies `c1-expected.json` with the same refusals: equal, different or inconclusive. Proved on the preserved rc.7 evidence, through collection, publication barrier and comparison: complete, and refused for the two known reasons only (upstream v3.9.0; 525 macros instead of 528) | done offline; review and merge | **before the first execution of rc.8** |
| 0.8-105 | **Publication barrier, fail closed.** Records of runs are public; some held AWS resource identifiers, now removed; no credential was found (D-117). Nothing leaves a job with AWS access unsanitized or unchecked, and a refusal never stops a destroy, a cleanup or an audit ([ADR 0016](adr/0016-publication-barrier.md)) | done, #123 | **before rc.8**, with 0.8-104 |
| 0.8-106 | **The Python packages of the pipeline image were not fully fixed.** pip took the newest indirect dependencies: `botocore` moved from 1.45.7 (validated) to 1.45.8. Fixed: `images/pipeline/constraints.txt` with the 72 validated versions, and a build that refuses any other list ([proof](evidence/v0.8.0/rc8-security-review.md#8-the-fixed-versions-applied-d-120)). Left: checksums of the files; Dependabot will also propose updates to that file, and each needs a new validation | **versions done** (D-120, #125); checksums: owner's approval | checksums before C2 |
| 0.8-107 | **Automate the manual checks before execution 2** (D-119): comparison with the baseline and between the runs, repeated tasks, the 2 h limit, the RDS version recorded and the default, the memory bound, withheld records, lease and concurrent runs, new vulnerabilities, equal commit, digest and inputs. The controller already checks the rest ([gate](evidence/v0.8.0/rc8-authorization-package.md#51-gate-before-execution-2)). Changes the controller, and perhaps a workflow | design approval | after rc.8, before C2 |
| 0.8-108 | **Renew the base images and review the vulnerabilities again** (D-119): the 12 fixable High CVEs are accepted for the two executions of rc.8 only (D-120); the 23 without a fix (79 findings) have no exception and need a detailed review; copies of OpenSSL inside `cryptography`, `psycopg`, `pyarrow` and the DuckDB extensions are not seen by the scan. Needs a new validation of the image ([review](evidence/v0.8.0/rc8-security-review.md)) | design approval | **required before C2** |
| 0.8-109 | **Security gate: what the package scanner does not see** (D-124, D-125): embedded components, JARs and other artifacts, KEV over the whole inventory, Unknown and empty results fail closed, dated and hashed databases, exceptions bound to an artifact, planted defects. Vocabulary of the original's contract; its documents are adopted with its final version | implemented ([document 29](29-security-gate.md)); refuses the current baseline | **required before the next candidate** |
| 0.8-110 | **Provenance verified cryptographically** before a publication is accepted and before a deploy: issuer, repository, commit, workflow and digest | implemented; also in `gate.py` (D-126); a real attestation was accepted by another program; a real run of our verifier is **required before the next publication**, and the gates refuse until it is recorded | **required before the next publication** |
| 0.8-111 | **Recovery on object storage:** a COMMIT whose answer is lost, catalog against objects, repeated steps, first large write, loss of the dbt lock's connection. Offline now; the tests on S3 and Fargate are only prepared | offline part implemented ([document 30](30-object-storage-recovery.md)); real tests: own authorization | offline part before the next candidate; real tests before C1 |
| 0.8-112 | **Frozen Synthea dataset as a campaign input** (D-125): versioned, hashed, with provenance, Synthea version, seed, population, parameters and UTC; volumes and content validated; the same data in every cloud. The end-to-end mode stays, disabled until approved in security. The two modes are never compared in time or cost | validator and design prepared ([document 30, section 6](30-object-storage-recovery.md#6-the-frozen-synthea-dataset)); adoption: owner's approval of the next campaign's design | before the next C1 |
| 0.8-113 | **ARM64 kept out of the next operational candidate** (D-125): the binary `psycopg` package for ARM64 carries its own old OpenSSL, whose corrections were not established. Support and CI tests stay; publication and operational use of the affected artifacts are refused | guard implemented ([document 29](29-security-gate.md)); correction: open | before any operational use of ARM64 (the slot check Lambda, C4) |
| 0.8-114 | **Shared recipes in the original project** (D-125): DuckDB with S3 access and a minimal PyArrow | requirements handed over; implemented and authorized there | **required before the next candidate** |
| 0.8-115 | **Differential security check for pull requests, apart from the operational gate** (D-126, [ADR 0017](adr/0017-integration-and-operation-gates.md)): baseline of known occurrences, one database for both sides, owner's review for changes to it; `operational-security` required on the exact commit by `gate.py` and `candidate.py` | implemented offline | required for any merge while the baseline has a blocking finding |
| 0.8-116 | **SHA-256 of what is really installed, in every baseline** (D-127): each wheel and its native files, DuckDB extensions, JARs and system packages of each image and architecture, kept by the `images` workflow also for `main`, so that "already in `main`" is shown by bytes and not by version. In the first baseline 49 of the 126 occurrences rest on the version alone. The DuckDB extensions also need a fixed hash in the build | open | **required before the next baseline is accepted** |
| 0.8-117 | **Authenticity of the vulnerability sources** (D-127): today the OSV database and the KEV catalog are fetched over HTTPS and their SHA-256 is recorded. That is integrity: it shows which bytes were used and that both sides of a comparison used the same ones. It does not show who produced them: no signature is verified. Establish what each source offers (signature, attestation, signed commits, a second independent copy), verify it, and refuse a source that fails; where nothing is offered, record the accepted limit | open | **decision required before the next baseline is accepted** |
| 0.8-11 | Restore the watchdog reservation (`watchdog_reserved_concurrency = 1`) after the account Lambda quota is raised above 10 (D-75) | owner quota request; apply approval | best effort, before C2 |
| 0.8-12 | G1, G2, A-70, A-71 (IAM part): tag-conditioned removals, no tag removal, EC2 tags only at creation, default VPC and permanent-resource denies, shared denies as the managed policy `pdr-github-guardrails`, leases, the untagged default security group. **Implemented offline 2026-12-11** ([evidence](evidence/v0.8.0/iam-g1-g2-offline.md)); finding F1 (`ecs:DeregisterTaskDefinition` has no resource type) | plan reviewed 2026-12-11 (D-78, [evidence](evidence/v0.8.0/guardrails-plan-g1g2.md)): 6 add, 6 change, 0 destroy; it found three refresh reads missing from the cleanup role, fixed before any apply. Apply under separate authorization | C1 |

## Planned initiative — Experimental Evidence Framework (EEF)

Status: registered on 2026-12-12 (D-90). **Formalized and adopted offline on 2026-12-13**
([ADR 0012](adr/0012-eef-adoption.md), 0.8-39). The registration text below is kept as written.
State of the items (offline; no resource, no permission, no authenticated call):

| Item | State |
|---|---|
| EEF-01 | done: ADR 0012 (the design reuses GCP's EEF kit 1.0.0, vendored unchanged) |
| EEF-02 | done: the shared contract is `pdr.cec/1.0`; the AWS indicator list is its collection profile |
| EEF-03 | partial: candidate identity, Terraform plan, image record (scan, SBOM, provenance), workflow run; GitHub job timings not yet |
| EEF-04 | partial, with the existing permissions only: Step Functions history, task logs, tag inventory. CloudTrail events, an IAM snapshot and CloudWatch metrics are not collected; each needs a separate decision (0.8-38 for metrics) |
| EEF-05 | not started: waits for 0.8-05 |
| EEF-06 | done: `eef.core.report` (HTML, Markdown, CSV, SVG) in every package |
| EEF-07 | done: collection in the campaign stages (#54); real use only inside an authorized campaign |

**Objective.** Collect the experimental evidence automatically, so each campaign yields technical
documentation, charts, reports and reproducible artifacts for future international publications
(the multicloud article of D-88). Figures stay labelled measured, estimate or hypothesis; negative
results are kept; providers are not ranked (D-88).

**Position in the roadmap.** After the guardrails, the lease, the cleanup and the watchdog are
stable; **before C1** (owner's placement). This is a planning position only: it adds no gate to
C1 and changes no campaign authorization criterion (D-72, D-89, `release-gates.json`, the C1
preflight stay as they are). D-88 sends new work to after C1 unless there is a material reason;
the validity of the evidence is one of the reasons it lists.

**Dependencies.**

| Dependency | Items | Why |
|---|---|---|
| Guardrails stable | 0.8-12, 0.8-18, 0.8-33 | the collectors' read permissions sit inside the frozen guardrails scope (D-88) |
| Lease and campaign controller stable | 0.8-14, 0.8-19 | the evidence stage runs inside the controller's lease |
| Cleanup stable | 0.8-04, 0.8-26 | evidence is exported and verified before Destroy (ADR 0008) |
| Watchdog stable | 0.8-13 | its dry-run decisions are evidence of the lifecycle |
| Cost Explorer assessment | 0.8-05 | permissions, price per request and tag activation are decided there |
| Shared evidence contract | GCP and Azure implementations | one contract, platform facts per provider |
| Owner's design approval | EEF-01 | nothing is implemented before it |

**Sources to integrate** (all read-only; each one's permissions and price are assessed in EEF-01,
gross list prices, never free tier).

| Source | Evidence | Note |
|---|---|---|
| AWS CloudWatch | task and Lambda logs, metrics of the campaign window | sanitized before leaving the run |
| AWS CloudTrail | management events of the campaign (creation, removal, denials) | the residual audit already reads it |
| AWS IAM | role and policy snapshot, policy simulation results | Access Analyzer stays 0.8-08 |
| Amazon ECS | task definitions by digest, task timings, stop reasons | ARNs as digests, never as values |
| Amazon RDS | engine, class, parameters, events | no endpoints published |
| Amazon S3 | artifact manifests (B2, SHA-256), evidence bucket inventory | |
| AWS Step Functions | execution histories and state timings | |
| AWS Cost Explorer | billed cost of the campaign, kept apart from the estimate | subject to 0.8-05 (permissions and cost) |
| Terraform | versions, plan JSON, outputs as digests | |
| GitHub Actions | run IDs, commit SHAs, job timings, artifacts | |
| Tests and security scanners | unit and offline IaC tests, `tools/security/scan.py` reports, waivers | |

**Reuse, not re-implementation:** the upstream-format evidence package of
`tools/lifecycle/evidence.py` (ADR 0008, D-50), `tools/security/sanitize.py`, `cost/estimate.py`,
`tools/release/gate.py`, the equivalence and regression reports, the records under
`docs/evidence/`, the platform facts `platform.aws.*` of the [workload contract](06-workload-contract.md)
and the time methodology of D-88.

**Shared contract.** The evidence contract is shared with the GCP and Azure implementations: the
same structure and fact names, with provider facts under `platform.<provider>.*` and AWS
particularities (CloudTrail, IAM evaluation, Cost Explorer latency) as AWS facts. No upstream
semantics change.

| Item | What | Gate | Before |
|---|---|---|---|
| EEF-01 | Design and ADR: alternatives and recommendation, source inventory, permissions and price per source, what is reused | owner approval | EEF-02 to EEF-07 |
| EEF-02 | Versioned evidence contract, shared with GCP and Azure | owner approval; alignment with the other implementations | EEF-03 |
| EEF-03 | Offline collectors: GitHub Actions, Terraform, tests and scanners (no AWS) | EEF-01 approval | C1 |
| EEF-04 | AWS read-only collectors (CloudWatch, CloudTrail, IAM, ECS, RDS, S3, Step Functions), tested on moto and fixtures | EEF-01 approval; any IAM change and any real call separately (D-88) | C1 |
| EEF-05 | Cost Explorer collection | 0.8-05 approval | the first real Cost Explorer query |
| EEF-06 | Reports and charts generated from the package, reproducible | EEF-01 approval | C1 |
| EEF-07 | Evidence stage of the campaign controller; real use only inside an authorized campaign | EEF-01 approval | C1 |

Risks: wider read permissions (least privilege, reviewed per source); API costs; identifiers
leaking into reports (the sanitizer runs before any export); delay to C1; changes of the shared
contract on the other providers' side.

## Blocked releases (summary)

- **v0.5.0 (upstream v3.6.0).** Review release notes against the compatibility matrix; adopt the
  released evidence format, change batch, terminology and compiler changes and identity changes
  as they are; rerun the local equivalence; update sizing and the benchmark price from the
  released evidence. No duplication, no paid benchmark.
- **v0.6.0 (upstream v3.7.0).** Persistent API state, Bulk Export, database persistence (HAPI),
  consent, load testing: validate networking, persistence and orchestration against what was
  actually released; local regression and failure-recovery tests.
- **v0.7.0 (upstream v3.9.0, D-68; v3.8.0 assessed within it).** Authorization server per the upstream ADR (neither Keycloak nor the
  custom server chosen here in advance; upstream ADR 0012 kept its own server, hardened); freeze the upstream commit; final profiles; new pricing
  snapshot; [execution plan](16-execution-plan.md) approved for planning under D-71.
- **v0.8.0.** Smoke test first (C1), destroy and audit, then the benchmark (C2) and reliability
  (C3) under explicit authorization, same datasets, seeds, gates and workloads; ≤ 24 hours each.
  - C1 covers the pipeline and the SMART key writer (A-79).
  - The HAPI restart persistence checks (Patient Access, Provider Access) and the API recovery
    paths are mandatory in C3.
  - The release requires all of them ([document 16](16-execution-plan.md)).
- **v0.9.0.** ARM64 vs x86, Spot vs On-Demand, right-sizing, storage, API throughput, recovery
  (C4); baseline results preserved; thresholds unchanged.
- **v1.0.0.** Consolidated deliverables, with production-like validation distinguished from
  regulated production readiness.

## Continuity classification

This classification tracks open and evidenced portions of the existing items.
The [implementation log](15-upstream-v3.9.0-impact.md#9-implementation-log-v070-local-d-68)
records exact run SHAs and results.

| Class | Existing work |
|---|---|
| A — Local and actionable | A-62: verify both unseeded functional cases and the four matched CDC and scale cases under D-70. Prepare v0.7.0 evidence and the execution-plan draft within D-68. |
| B — Implemented, validation open | A-53: run the strengthened package and image configuration assertions on both architectures. A-62: confirm the revised gate on the final runtime candidate. |
| C — Approval required | v0.7.0 security architecture and release review; Phase 12 integration design after the upstream release. |
| D — Phase 12 dependency | Reuse the upstream auditor, fixtures and profile/mapping versions after upstream release and validation. |
| E — AWS authorization required | C1–C4, including C3 and any registry publication; live validation of A-55, A-57 to A-59, and the A-53 fixed digest prerequisite for C3. |
| F — Evidenced | v0.6.0 release (D-67), A-52 local proxy (D-66), A-49 local HAPI persistence, A-53 prior derivative builds and scans, A-62 scale and regression at `a9f09e3`. |
| G — Environment limitation | Local scans and builds require the Docker socket. The full integration campaign has resource and fixture prerequisites. CI artifacts are available for read-only diagnosis before starting a new campaign. |
