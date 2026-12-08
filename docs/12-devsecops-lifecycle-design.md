# AWS v0.4.0 design: DevSecOps, FinOps and lifecycle controls

Status: **approved** as recommended (2026-12-08): decisions D-36 to D-44 (former A-28 to A-36, §4). Scope: items 0.4-01 to 0.4-14 of [04-release-plan.md](04-release-plan.md).
Constraints: AWS spend USD 0.00; nothing deployed; no credentials anywhere; free GitHub-hosted CI
only; upstream v3.5.0 unchanged. Every control is exercised against a **fake cloud**, never AWS.

## 1. What v0.4.0 must prove

Release gate v0.4.0 (`release-gates.json`): CI green, security scans, policy tests, the lifecycle
simulated on its four paths (success, failure, cancellation, timeout), the release gate check, and
**deployment blocked by default**. Evidence: lifecycle simulation reports, scan reports, release
gate check output. What stays unverifiable until an authorized campaign (v0.8.0): real IAM
permissions, OIDC federation, creating and destroying real resources, billing data, the watchdog
against real APIs.

## 2. What already exists (v0.1.0–v0.3.0)

`check_repo.py` refuses `terraform plan/apply`, `id-token: write` and AWS credential actions in
workflows, and account IDs, ARNs, endpoints and keys anywhere; Terraform offline checks with
TFLint and Checkov; the GitHub OIDC deploy role and permissions boundary in `iam-guardrails`
(v0.2.0, never applied); the watchdog **stub** and its disabled schedule; Syft SBOMs per image
(v0.3.0); the cost model, price snapshot and `cost/estimate.py`; ADR 0008 (lifecycle, teardown,
watchdog). *Corrected 2026-12-08:* this section first listed upstream's evidence packages
(`scripts/evidence.py`) as part of v3.5.0; they are not (compatibility matrix: the format is on
upstream `main`, adopted in v0.5.0). See §7.

## 3. Alternatives and recommendations

### 3.1 Lint and static analysis in CI (0.4-01)

| Option | For | Against |
|---|---|---|
| **A. Ruff (Python), ShellCheck (shell), actionlint and zizmor (workflows), pinned by version and checksum like the Terraform toolchain** | Fast, offline after install; zizmor finds workflow injection and over-broad permissions, the main CI attack surface here | Four more tools to pin |
| B. CodeQL (free for public repositories) | Deeper data-flow analysis | Results live in GitHub's UI, not in the repository's evidence; slower |
| C. Only what exists | Nothing to add | Workflows and shell unchecked |

**Recommendation: A**, CodeQL optional later. Findings fail CI; a waiver needs a reason in place.

### 3.2 Dependency and container scanning (0.4-03, 0.4-04)

| Option | For | Against |
|---|---|---|
| **A. OSV-Scanner on every pinned requirement (this repository's and upstream's), Grype on the Syft SBOMs already produced per image; one waiver file with reason, owner and expiry date** | Both read pinned files and SBOMs offline-friendly (vulnerability database downloaded); Grype reuses v0.3.0's SBOMs, so what is scanned is what was built | Upstream's pins are scanned but not changed here (CLAUDE.md): a finding there becomes a waiver plus an upstream note, not a fix |
| B. Trivy for everything | One tool | Duplicates Checkov for IaC; separate SBOM path |
| C. pip-audit | PyPA tool | Python only |

Dependabot: **alerts and security updates for this repository's own pins and GitHub Actions only**
(it would propose bumping upstream's pins, which is not allowed). Turning it on is a repository
setting: listed for the owner (§5). **Recommendation: A**, gates: no unwaived high (dependencies)
or critical (images) finding; a waiver past its expiry date fails CI.

### 3.3 OIDC and deploy workflow templates (0.4-02, 0.4-07)

| Option | For | Against |
|---|---|---|
| **A. Templates outside `.github/workflows/`** (`infra/github/templates/`): the deploy workflow with `id-token: write` and the credentials step, never runnable from where they are; tests check the trust policy (`sub` pinned to repository and environment, `aud` sts) and that the template matches the role | Deploy unreachable by construction: GitHub never loads the file; `check_repo.py` keeps refusing OIDC in real workflows | Moving it into place at v0.8.0 is a reviewed change |
| B. Workflow present with `if: false` | Visible in Actions | One edit from running; `check_repo.py` would need an exception |

**Recommendation: A.** The real lifecycle workflow (3.4) has a deploy job whose backend is `fake`
and which **cannot** select `aws`: preflight refuses while the release gate says
`cloud_deployment_permitted: false` (test `deploy-blocked-by-default`).

### 3.4 Lifecycle workflow, simulated (0.4-06, 0.4-07, 0.4-09)

| Option | For | Against |
|---|---|---|
| **A. Stages as Python (`tools/lifecycle/`) behind a backend interface; backend `fake` = the moto emulator holding the campaign's tagged resources; the GitHub workflow `lifecycle.yml` runs the stages as jobs** | Tests run every path locally; the workflow proves GitHub's own semantics (`if: always()`, cancellation, `timeout-minutes`) on free runners; the same stage code later gets an `aws` backend | Terraform is not exercised by the simulation (deploy creates the fake resources directly) |
| B. `terraform apply` against moto | Exercises Terraform | Terraform against an emulator is fragile, and CLAUDE.md keeps `apply` out entirely |
| C. Workflow only, no local tests | Simple | Paths hard to test; slow feedback |

Stages: Preflight → Deploy → Smoke → Benchmark → Export → Destroy → Audit → Reconcile. Export runs
on success, failure, cancellation and timeout; Destroy after Export whatever happened; Audit after
Destroy. The four paths are scenarios of the workflow (`workflow_dispatch` input): `failure` makes
Benchmark fail; `timeout` exceeds a step's `timeout-minutes`; `cancel` has the run cancel itself
through the API (`actions: write`, this run only), so GitHub's real cancellation is what is tested.
Preflight checks: release gate, account and region inputs (placeholders), estimate within the
authorized amount (`cost/estimate.py`), inputs verified (`inputs.lock.json`), no other active
campaign (registry in the fake). Approval: a GitHub environment `aws-campaign` (the name the deploy
role's trust policy already uses, `modules/iam-guardrails`; first written `campaign` here) with a required reviewer
on the Deploy job (repository setting, §5); in the simulation it guards the fake deploy too.
**Recommendation: A.**

### 3.5 Release gate check (0.4-08)

| Option | For | Against |
|---|---|---|
| **A. `tools/release/gate.py VERSION` in CI on tag push and as a required step before `gh release create`**: status authorized, previous release released, upstream SHA in `upstream.lock` equal to the required one, spend recorded ≤ maximum (0 before v0.8.0), each required test mapped to a CI job that passed on the tagged commit, each required evidence file present | Machine-checked; negative tests for each condition | A tag can still be pushed by hand; the check marks it red and the release is not created |
| B. Plus tag protection rules | Blocks the tag itself | Repository setting; optional (§5) |

**Recommendation: A** (B optional). Applied retroactively to v0.1.0–v0.3.0 as a check of the check.

### 3.6 Evidence export and reconciliation (0.4-10)

**Recommendation:** no new package format. The AWS facts (image digests, Fargate platform version,
task CPU model and limits, RDS engine version, region, task ARN **digests** never ARNs) are added
to upstream's evidence package through its own extension points if it has them, otherwise as a
sidecar file referenced by digest; the reconciliation record of [02-cost-estimate.md §6](02-cost-estimate.md)
becomes a JSON Schema (`schemas/reconciliation.schema.json`) with a validator and tests. The
package is verified (SHA-256 sums) outside the fake cloud before Destroy may start.

### 3.7 Watchdog, destroy and residual audit (0.4-11, 0.4-12)

Watchdog code replaces the stub: **dry-run by default** (it reports what it would do); acting needs
an explicit mode that v0.4.0 never sets. Selection rule (ADR 0008): `pdr:project` and
`pdr:deployment-id` tags matching a registry entry **and** `pdr:expires-at` passed. Destroy wrapper:
`terraform destroy` on the campaign state (tested with a fake `terraform` binary; never run against
AWS), then the tag-scoped sweep. Residual audit: the per-service listing of ADR 0008. Tests with moto:
planted leftovers found; untagged, foreign-tagged, unregistered and unexpired resources never
selected or listed. **Recommendation:** as described; boto3 only, no new dependency.

### 3.8 Cost meter (0.4-13)

A function from the running inventory (task size × seconds, database class × hours, S3 bytes) and
the price snapshot to an estimated spend; states `normal`, `restricted` at USD 20, `shutdown` at
USD 35 (`cost-model.json` guardrails). In the simulation the fake inventory crosses both
thresholds; `shutdown` triggers Export then Destroy. Packaged as Lambda code for v0.8.0, run as a
step in the simulation. **Recommendation:** as described.

### 3.9 Sanitizer (0.4-14)

| Option | For | Against |
|---|---|---|
| **A. One module with the patterns of `check_repo.py` (account IDs, ARNs, endpoints, access keys, tokens), replacing each value by a stable placeholder (`<account-1>`, `<arn-3>`) and counting replacements per kind** | Shared patterns: what the repository check refuses is what the sanitizer removes; stable placeholders keep logs readable | Pattern-based: an unforeseen shape passes; a planted-value test suite limits that |
| B. Allowlist of fields in structured evidence | Precise | Logs are not structured |

**Recommendation: A**, applied to every evidence file and log before upload; the evidence carries
the counts. Upstream's own redaction (v3.5.0) runs first and is not changed.

## 4. Decisions requested

| ID | Proposal | Recommendation |
|---|---|---|
| A-28 | Ruff, ShellCheck, actionlint and zizmor, pinned, in CI (3.1) | Accept |
| A-29 | OSV-Scanner on pins, Grype on the SBOMs, one expiring waiver file; Dependabot only for this repository's pins and Actions (3.2) | Accept |
| A-30 | OIDC deploy workflow as a non-runnable template; lifecycle deploy backend `fake` only while the gate forbids cloud deployment (3.3) | Accept |
| A-31 | Lifecycle stages in Python behind a backend interface, moto as the fake cloud, `lifecycle.yml` exercising GitHub's real failure, cancellation and timeout semantics (3.4) | Accept |
| A-32 | Release gate check in CI on tags and before every release (3.5) | Accept |
| A-33 | AWS facts added to upstream's evidence package (no new format); reconciliation as JSON Schema (3.6) | Accept |
| A-34 | Watchdog dry-run by default; destroy wrapper and residual audit tested with moto and a fake `terraform` (3.7) | Accept |
| A-35 | Cost meter with `restricted` at USD 20 and `shutdown` at USD 35 from the price snapshot (3.8) | Accept |
| A-36 | Pattern sanitizer sharing `check_repo.py`'s patterns, stable placeholders and counts (3.9) | Accept |

## 5. Repository settings for the owner (not changed by Claude)

These are GitHub settings of the repository, outside its files; each is free for a public
repository. They are listed, not applied: (1) an `aws-campaign` environment with the owner as required
reviewer; (2) Dependabot alerts and security updates; (3) optionally, tag protection for `v*`.
The simulation and its tests do not depend on them; the release notes will say which were set.

## 6. Not verifiable in v0.4.0

Real IAM permissions and OIDC federation; real resource creation, destruction and their timing;
AWS-side deletion delays; billing data and the reconciliation against it; the watchdog and the cost
meter against real APIs and real prices; Step Functions and ECS behaviour under the lifecycle.

## 7. As built (2026-12-08)

What differs from §3, and what was measured. Figures are measured unless labelled.

- **Evidence (D-41).** Upstream v3.5.0 has no evidence package format (§2 corrected), so the
  fallback of 3.6 applies: the AWS facts are a sidecar, `aws-facts.json`, with every exported file
  sanitized and sealed by SHA-256 sums that are verified on a downloaded copy before Destroy
  (`tools/lifecycle/evidence.py`). Adopting upstream's format is v0.5.0 work. The reconciliation
  record is `schemas/reconciliation.schema.json`, validated by a standard-library validator that
  refuses keywords it does not implement, plus arithmetic checks (`tools/lifecycle/reconcile.py`).
- **Lifecycle simulation (D-39).** One job, one step per stage, because the fake cloud lives in
  the job's moto server; GitHub's step semantics (`if: always()`, cancellation, `timeout-minutes`)
  decide the paths, and a separate `verify` job (`if: always()`) checks them. A fifth path, the cost
  meter's preventive shutdown, was added. Measured on GitHub-hosted runners: all five paths reached
  Export, Destroy, Audit and Reconcile; the residual audit was clean and planted foreign
  resources untouched every time ([evidence](evidence/v0.4.0/lifecycle-success.md)).
- **Emulator gaps (moto 5.2.7).** ECS task status advances on every describe call by default: the
  fake cloud holds tasks in RUNNING (moto's state manager), as Fargate does. moto implements no
  deletion of RDS automated backups; they go with their instance (`DeleteAutomatedBackups`), as on
  AWS, so the sweep reports only failures of resources still present. Deleted ECS clusters stay
  listed as `INACTIVE`, as on AWS: treated as gone.
- **Watchdog (D-42).** Code in `lifecycle/pdr_lifecycle`, packaged for the guardrails root; the
  hourly schedule stays disabled and no environment is set (so no `act` mode). Two gaps found
  against the v0.2.0 IAM role, not changed here (IAM is the owner's decision, A-37): the registry
  has no storage yet and the role cannot read one; the role cannot delete load balancers
  (`elasticloadbalancing:DeleteLoadBalancer`), one of ADR 0008's hourly charges. Interface VPC
  endpoints (hourly, ADR 0004) were added to the watchdog's actions; the role already allows it.
  **Decided 2026-12-08 (D-62), validated offline only:** the role reads the registry object
  (`s3:GetObject` on `pdr-tfstate-*/registry/deployments.json`), reads and deletes load balancers
  under the tag and region conditions, and lost its `DestroyByName` statement (S3, ECR, Logs, Step
  Functions, Scheduler), which the code never used and which also matched the state bucket; the
  watchdog now inventories only EC2, ELB, RDS and ECS (`watchdog.INVENTORY`), the services of its
  actions, so its role needs no other read. The schedule stays disabled and `PDR_REGISTRY_URI` unset
  until a campaign is authorized. Not verifiable offline: whether `DeleteDBInstance` with
  `DeleteAutomatedBackups` needs another permission (smoke test).
- **Dependency scan (D-37), a negative result kept.** OSV-Scanner's own resolution of unpinned
  transitive dependencies reported versions that are not installed (pillow 9.5.0 and pyarrow 9.0.0
  where the images hold 11.3.0 and 25.0.1; 61 findings in upstream's dashboard requirements alone).
  It now scans only pinned versions (`--no-resolve`); what is installed is scanned through the
  image SBOMs with Grype. Results: [scans](evidence/v0.4.0/scans.md).
- **Equivalence correction (v0.3.0).** The release gate check, run on the v0.3.0 tag, found the tag's
  own equivalence run red. Cause: the adapted scale run always lacks the 26 `docker stats` rows of
  the two databases (343 metrics against upstream's 365-373, in every measured run), a platform
  difference documented in 11-runtime-adapters-design.md §5c but never declared as an exclusion;
  earlier verdicts accepted it only because the row count of the relation also varies between
  upstream runs (the per-relation limit stated in v0.3.0's notes). It is now an explicit row
  exclusion: the remaining rows are compared exactly and the counts must differ by exactly the
  excluded rows. See the v0.3.0 notes' correction.

