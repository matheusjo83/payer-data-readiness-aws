# C1, attempt 1: a real operational attempt that failed before apply (v0.8.0-rc.1)

The first operational C1 attempt under the EEF (ADR 0012, ADR 0013). **It is not a success and
not an execution of the workload.** Labels: **measured** (run records, the registry, read-only
AWS queries), **estimate**, **pending**, **not available**.

## 1. Identity

| Item | Value |
|---|---|
| Run | [49138425217](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/49138425217), `campaign.yml` on `main` at `051c272` |
| Inputs | release `v0.8.0-rc.1`, campaign `C1-smoke`, execution 1 |
| Candidate | `v0.8.0-rc.1`, code X `da0b69f58f15cb726181a02082862d65e997e622` (tag), image `pdr-images/pipeline@sha256:15c1a61b…5385b32f` |
| Deployment | `smoke-12131709-1158`, name prefix `pdr-smoke-12131709-1158` |
| Human interventions | the dispatch and the approval of the `aws-campaign` environment (owner) |

## 2. Stages (measured)

| Stage | Outcome | Time (UTC) |
|---|---|---|
| preflight | success | 17:07:53 → 17:08:23 |
| deploy | **recovery**: `terraform plan` refused `release = "v0.8.0-rc.1"` ("release must look like v0.2.0"). No apply. The plan listed only two `terraform_data` guards | 17:08:40 → 17:09:24 |
| smoke, benchmark | not run | — |
| export | refused: no lease window from the deploy | 17:09:28 → 17:09:38 |
| destroy | recovery: four services could not be listed (Lambda, KMS, logs, SQS), so nothing was removed; the lease was adopted (generation 1) | 17:09:42 → 17:10:28 |
| audit | failure: not clean (listing errors); agreement `consistent`; residual list empty | 17:10:32 → 17:10:44 |
| reconcile | failure: the registry entry stays `active` | 17:10:48 → 17:11:03 |
| report | failure; the final evidence package was produced | 17:11:06 → 17:11:16 |

Total 3 min 23 s.

**Deploy guards passed before the plan:**
- campaign known;
- images pinned by digest;
- estimate within the allocation;
- identity;
- registry free.

**Writes before the plan, by design (W4):**
- the lease;
- the registry entry;
- `campaigns/<id>.campaign.json` and `.tfvars.json`.

## 3. Causes

D1 (the release pattern in Terraform) and D2a (the inventory against the roles' read actions)
are described with their root causes in [ADR 0014](../../adr/0014-rc2-c1-corrections.md). The
same review found two more defects that this run did not reach:

- **D2b:** the audit role skips buckets it cannot read.
- **D2c:** no role may create or delete the campaign's SNS topic.

## 4. State after the run (measured, read only, 2026-12-13)

| Item | State |
|---|---|
| Administrative inventory | **0 resources** for the deployment. It ran the project's own `inventory.collect` with the owner's profile (not a campaign role), and all 13 services listed without error |
| Temporary resources | none: 0 instances, NAT gateways, VPC endpoints, non-default VPCs, ECS clusters, RDS instances, load balancers, Elastic IPs |
| Registry | one entry, `smoke-12131709-1158`, status `active`, expires 23:09:09Z |
| Lease | `leases/smoke-12131709-1158.json`, `held`, generation 1, holder the campaign run, expires 19:35:19Z |
| State bucket | `campaigns/<id>.campaign.json` and `campaigns/<id>.tfvars.json`; **no Terraform state** (the plan writes none) |
| Run | completed (no job running); no concurrent run |
| Watchdog | schedule `DISABLED` |

**Not proof of a clean environment:**
- the lease's expiry;
- the absence of state;
- the GitHub roles' inventory.

The recovery (§6) decides it.

## 5. EEF evidence (measured from the run's package)

- **Package:** `campaign-report` artifact, format "payer-data-readiness evidence package 1".
  `SHA256SUMS` verified after download; sanitization made 3 replacements; 0 problems.
- **Indicators:** 72 in all:
  - 32 measured;
  - 2 estimated;
  - 3 not applicable;
  - 35 not available.
- **C1-required:** 32 of 58 satisfied, so the package is **incomplete**. The 26 gaps are the
  planned infrastructure, the plan and apply times, every orchestration and workload indicator,
  the step results, functional quality, the published artifacts, the SMART key writer, the
  memory peak, the cost guard, the observed resources by kind and the evidence bucket's cleanup.
- **Recorded, not filled:** the gaps stay *not available*, never zero.
- **Equivalence:** NOT SHOWN EQUIVALENT is unchanged. This attempt says nothing about the
  workload on AWS.

## 6. Recovery (pending the owner)

The procedure is in [ADR 0014](../../adr/0014-rc2-c1-corrections.md) and the handoff. In short:

- **Read-only phase:** `cleanup.yml` in `plan` mode. The registry, the lease and the bucket are
  not changed by the agent.
- **Changing phase:** the existing cleanup path, under the owner's authorization, after the IAM
  correction, or break-glass under document 19 §10.

`audited-clean` comes only from the residual audit, run with an inventory that lists every
service.

## 7. Costs

| Item | Value | Level |
|---|---|---|
| Resources created | none (plan failed; the administrative inventory finds 0) | measured |
| Incremental AWS cost | about USD 0.00: S3 requests on the state bucket and API calls | estimate |
| Controller's conservative figure | USD 1.08 (the model's floor for one execution, applied to 0.021 measured hours) | estimate, a floor by design |
| Billed | pending: AWS Budgets, month to date, after AWS's billing delay; no Cost Explorer query | pending |

## 8. Retrospective

- **What the offline gates could not see:**
  - moto accepts any IAM;
  - the Terraform tests use a valid stable release;
  - no test related the code's or Terraform's AWS calls to the roles' allows and denies.
- **What worked:**
  - the identity and digest guards;
  - the plan check before apply;
  - the lease and registry ordering;
  - fail-closed recovery;
  - the final evidence package with honest gaps.
- **Rework:** a new candidate (rc.2), one code pull request, a guardrails apply, an
  authenticated read-only validation, the O-2 steps for rc.2 and a new C1. See ADR 0014.
