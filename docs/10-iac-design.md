# AWS v0.2.0 — Infrastructure as Code: design for approval

Status: **approved** 2026-12-07 (D-20 to D-25 in [05-approvals.md](05-approvals.md)). Upstream baseline v3.5.0. Scope: backlog items
0.2-01 to 0.2-14 in [04-release-plan.md](04-release-plan.md), implementing
[ADR 0007](adr/0007-infrastructure-as-code.md) and the network, storage, encryption and lifecycle
decisions (ADRs 0004–0006, 0008). **AWS spend USD 0.00:** no `terraform apply`, no `terraform
plan` against a real account, no AWS credentials anywhere, locally or in CI. The decisions in
section 6 were approved as recommended.

## 1. What v0.2.0 must prove, and what it cannot

Must prove offline: every module formats, validates and plans with mocked providers for every
deployment profile; the safety properties of the design hold on the planned values (no inbound
`0.0.0.0/0`, no NAT unless asked, no wildcard admin IAM, OIDC `sub` pinned, deletes conditioned on
tags, tags on everything, sizes from allowlists, log retention set, schedules disabled); a wrong
account or region fails before any resource is planned; and each profile maps to a cost estimate.

Cannot prove offline (carried to the v0.2.0 release notes and to the smoke test, v0.8.0): IAM
policy evaluation, service quotas, RDS parameter acceptance on PostgreSQL 16, wal2json
availability (R-01), real resource ordering and eventual consistency, and any cost.

## 2. Finding that changes the plan (negative result)

ADR 0007 and items 0.2-03, 0.2-04 and 0.2-10 assume **policy tests with OPA/conftest on a plan
produced with mocked providers**. That plan cannot be produced. Verified against the Terraform
documentation (v1.17.x, read 2026-12-07):

- `terraform test` has no option that writes a plan file or plan JSON (its options are `-cloud-run`,
  `-filter`, `-json`, `-junit-xml`, `-test-directory`, `-verbose`, `-parallelism`,
  `-run-parallelism`; `-json` is test results, `-verbose` prints to the terminal).
- `mock_provider` "can only be used with the terraform test language"; plain `terraform plan`
  needs a real provider configuration.

A plan JSON would therefore need either a real provider configuration (fake credentials and
endpoints redirected to an unreachable address) or an emulator. Section 4.2 compares the options.

## 3. Toolchain (versions as of 2026-12-07, latest releases)

| Tool | Version | Use | Where |
|---|---|---|---|
| Terraform | 1.17.3 (`.terraform-version`) | fmt, validate, test with mocks | local and CI |
| AWS provider | 6.75.0, `~> 6.75`, lock file for linux_amd64, linux_arm64, darwin_arm64 | — | — |
| TFLint + AWS ruleset | 0.66.0 + 0.50.0 | lint, invalid instance types, deprecated arguments | local and CI |
| Checkov | 3.4.14 (pip, pinned) | static security scan of the HCL | local and CI |
| hashicorp/setup-terraform | v4.0.1, pinned by commit SHA | CI install | CI |

None of these tools is installed on the development machine yet. Locally they would be fetched
into a git-ignored `.tools/` directory by a script that verifies the published SHA-256 checksums;
nothing is installed system-wide.

## 4. Alternatives and recommendations

### 4.1 Module source

| Option | For | Against |
|---|---|---|
| **A. Own thin modules in the repository** | Every resource visible and tested; only what the design needs; no third-party release cadence; policies written once against our inputs | More code to write (≈12 small modules) |
| B. Community registry modules (`terraform-aws-modules/*`) | Less code; widely used | Many resources and defaults we do not use; their variables change between major versions; harder to assert the safety properties; another supply-chain dependency |

**Recommendation: A.** The modules are small and the safety properties are the point of the release.

### 4.2 Offline policy testing

| Option | How | For | Against |
|---|---|---|---|
| **A. `terraform test` assertions with `mock_provider`** | One test file per module and per root; `assert` blocks on planned values; `expect_failures` for validations and preconditions; `override_data` for account and region | Zero network by construction; runs per profile; same language as the code | Assertions in HCL, less expressive than Rego for "for every resource" rules; mocks return unknown computed values unless `override_during = plan` |
| B. Plan JSON with fake credentials + conftest/OPA | Provider configured with fake keys, `skip_*` flags and endpoints pointed at an unreachable local address; `terraform plan -out`, `show -json`, Rego policies | Whole-plan rules in Rego; the plan JSON is a reviewable artifact | A real provider in a no-AWS project: one misconfigured endpoint and a call leaves the machine; data sources must be removed or faked; a third language (Rego) |
| C. Emulator (LocalStack) | Plan and even apply against an emulator | Closest to a real deployment | Heavy; emulator coverage of IAM, RDS and Step Functions is partial; some features need a paid tier; results do not prove AWS behavior |

**Recommendation: A, plus static scanning (4.3) for the whole-configuration rules.** The rules
that need "every resource" scope (tags, no inbound `0.0.0.0/0`) are enforced twice: by Checkov on
the HCL and by module-level assertions on the planned values. JSON artifacts that are not plans
(Step Functions definitions, IAM policy documents rendered with `jsonencode`) are checked with
Python `unittest`, the language the repository already uses, instead of adding Rego. This
**supersedes the conftest part of ADR 0007**; proposed as ADR 0009.

### 4.3 Static scanning

| Option | For | Against |
|---|---|---|
| **A. TFLint (AWS ruleset) + Checkov** | TFLint catches invalid instance classes and deprecated arguments; Checkov has the broadest AWS policy set (IAM, S3, RDS, ECS, network) and runs on HCL | Two tools |
| B. TFLint + Trivy config scanning | Single binary for misconfiguration | Narrower IAM coverage than Checkov for this design |
| C. Checkov only | One tool | Misses provider-level validity checks |

**Recommendation: A.** Every finding is fixed or waived inline with a reason and the waiver is
counted in the release notes.

### 4.4 Deployment profiles

| Option | For | Against |
|---|---|---|
| **A. `profiles/<name>.tfvars.json`** | Readable by Python: a unit test cross-checks each profile against `cost/cost-model.json` (instance class, task sizes, counts, hours), so the cost estimate and the infrastructure cannot drift apart | JSON is less pleasant to edit than HCL |
| B. `profiles/<name>.tfvars` (HCL) | Conventional | The cost cross-check would need an HCL parser |

**Recommendation: A.** Profiles: `local` (mocks only), `smoke` (C1), `standard`, `benchmark` (C2),
`ha` (M4, optional). Each maps to a cost scenario in `cost/profiles.json`, with `--set` overrides
where the profile differs.

### 4.5 Guard against deployment (until v0.4.0 gates it, v0.8.0 authorizes it)

Recommendation, all enforced by `tools/checks/check_repo.py` and tested:

- No workflow runs `terraform plan` or `terraform apply` outside `terraform test`, requests
  `id-token: write`, or uses `aws-actions/configure-aws-credentials`.
- Backend `s3` declared with no bucket, key or region in the repository (partial configuration
  supplied at deploy time); offline runs use `terraform init -backend=false`.
- Test fixtures use only two documented placeholder account IDs (twelve ones and twelve twos),
  the single allowlisted exception to the 12-digit scan.
- The watchdog Lambda (0.2-12) is packaged from a stub that logs and deletes nothing; the real code
  is v0.4.0.

## 5. Layout

```
infra/terraform/
  modules/  network  security-groups  iam  s3  ecr  rds  ecs  observability
            step-functions  scheduler  alb  budget-guardrails
  roots/    guardrails  campaign        # separate state, ADR 0007
  profiles/ local smoke standard benchmark ha (.tfvars.json)
  tests/    <root>/*.tftest.hcl         # module tests live in modules/<m>/tests/
cost/profiles.json                      # profile -> cost scenario + overrides
tools/terraform/install.sh              # pinned, checksum-verified, into .tools/
```

Work order: 0.2-01 skeleton and toolchain; 0.2-02/03 network and security groups; 0.2-04 IAM;
0.2-05/06/07 S3, ECR, RDS; 0.2-08/09 ECS and observability; 0.2-10 Step Functions and scheduler
(placeholder definitions until v0.3.0); 0.2-11 ALB; 0.2-12 guardrails; 0.2-13 profiles and cost
mapping; 0.2-14 CI. Each step lands with its tests green.

## 6. Decisions requested

| ID | Proposal | Recommendation |
|---|---|---|
| A-13 | Own thin modules, no community registry modules (4.1) | Accept |
| A-14 | Offline policy tests as `terraform test` assertions with mocks, plus Python for JSON artifacts; conftest/OPA on plan JSON dropped as infeasible (4.2); ADR 0009 supersedes that part of ADR 0007 | Accept |
| A-15 | TFLint with the AWS ruleset and Checkov, findings fixed or waived with a reason (4.3) | Accept |
| A-16 | Profiles as `.tfvars.json`, cross-checked against the cost model (4.4) | Accept |
| A-17 | Toolchain pinned as in section 3; local tools in `.tools/` with checksum verification | Accept |
| A-18 | Deployment guards in the repository checks (4.5) | Accept |
