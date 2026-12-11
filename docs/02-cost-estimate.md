# Cost estimate and FinOps model

Status: **estimate, for review** (AWS v0.1.0). Nothing here is measured or billed.
**Authorized AWS expenditure for AWS v0.1.0 through v0.7.0: USD 0.00.**

## 1. How the estimate is built

| Item | Value |
|---|---|
| Region | us-east-1 (US East, N. Virginia) |
| Price source | AWS Price List Bulk API, public offer files (no account access) |
| Offer publication dates | 2026-11-25 to 2026-12-07 (per offer in `cost/prices.us-east-1.json`, each with the SHA-256 of its source file) |
| Price basis | Gross public On-Demand list price, before free tier, credits, discounts and taxes |
| Contingency | 30% on every scenario |
| Reproduce | `python tools/pricing/extract_prices.py download --dir <cache>` then `extract --dir <cache>`; `python cost/estimate.py --json cost/estimate.json` |

Files:

- [`cost/prices.us-east-1.json`](../cost/prices.us-east-1.json): 62 unit prices; each has its SKU,
  usage type, unit, description and effective date. An item whose filter matches no SKU or two
  different prices fails the extraction instead of being guessed.
- [`cost/cost-model.json`](../cost/cost-model.json): every campaign and projection as priced lines
  (category, cost class, service, price key, quantity expression over named parameters, basis).
- [`cost/estimate.json`](../cost/estimate.json): the computed result.

Not in the Price List, so priced at their upper bound: **Fargate Spot and EC2 Spot** (variable
prices; priced at On-Demand).

## 2. Campaigns against the planning allocations

The version-gated plan allocates a proposed USD 50 for the first complete experimental cycle:
smoke test 3, main benchmark 12, optimization 10, reliability and load testing 10, contingency
reserve 15. These are planning figures, not prices; spending any of it requires explicit
authorization (AWS v0.8.0 onward).

| Campaign | Release | Infra hours | Subtotal | +30% contingency | Total | Allocation | Within allocation |
|---|---|---:|---:|---:|---:|---:|---|
| C1-smoke: Minimal smoke test and cleanup validation | v0.8.0 | 6 | 1.66 | 0.50 | **2.16** | 3.00 | yes |
| C2-benchmark: Consolidated benchmark: 1x, 10x, 30x, three runs each (x86, On-Demand) | v0.8.0 | 11 | 7.56 | 2.27 | **9.83** | 12.00 | yes |
| C2-benchmark-v350-timings: Sensitivity: the same benchmark if the integrated upstream keeps v3.5.0 performance | v0.8.0 | 15 | 10.99 | 3.30 | **14.29** | 12.00 | **NO** |
| C3-reliability: Pipeline, FHIR APIs, authorization, reliability and load at 1x | v0.8.0/v0.9.0 | 10 | 6.69 | 2.01 | **8.70** | 10.00 | yes |
| C4-optimization: ARM64 and Spot experiments | v0.9.0 | 10 | 6.81 | 2.04 | **8.85** | 10.00 | yes |
| Planned campaigns (sensitivity lines excluded) | | | | | **29.54** | 35.00 + 15.00 reserve | |

Findings:

- **Every planned campaign fits its allocation**, with its own 30% contingency, and the USD 15
  reserve is untouched. Every campaign is also under the USD 10 target for an initial complete
  campaign. The benchmark (USD 9.83) is below it since the re-pricing from upstream v3.6.0 below.
- **The benchmark's run times now come from a released upstream (2026-12-08, estimate).** Upstream
  v3.6.0 released the speedup this plan depended on (item 8.2) with its consolidated benchmark
  (item 8.8): whole benchmark medians 83.8 s, 238.7 s and 482.5 s at 1x, 10x and 30x in the
  release stage, against 96 s, 284 s and 737 s assumed from `main` before. With the same 5x
  allowance (rounded up to 0.01 h instead of a quarter hour), the variable processing of C2 falls
  from USD 1.47 to 0.95 and C2 from 10.48 to 9.77; C4 and alternatives B to D follow. The
  infrastructure window, and so the RDS charge, is unchanged on purpose: the databases' hours
  depend on deployment, loading and the run plan, not on the dbt build. The task shape stays
  4 vCPU / 16 GB although the 30x peak memory rose from 8.5 to 9.7 GB (with 20 GB the benchmark
  would cost USD 10.62 at the earlier run times; see the
  [v0.5.0 impact assessment](13-upstream-v3.6.0-impact.md)). With v3.5.0's run times (30x median
  5,704 s) the plan would cost USD 14.21: kept as a sensitivity line, no longer a planning risk.
  AWS v0.7.0 still re-prices the campaigns from the released upstream evidence of the release it
  freezes (risk R-05).
- **The SMART client keys add eight secrets (A-58, D-68; 2026-12-09, estimate).** Each campaign
  now holds the RDS-managed secrets plus one Secrets Manager secret per SMART client key
  (`infra/smart-keys.json`), prorated over the infrastructure window: about USD 0.03 (C1) to
  0.05 (C2) more per campaign with contingency; requests stay within the priced allowance (one
  `GetSecretValue` per key per task start).
- **RDS is the largest line in every campaign** (34–53% of each before contingency). The design
  levers are the infrastructure window (hours the databases exist) and the instance class. The
  benchmark uses non-burstable db.m7g.large so CPU credits add neither cost nor variance; the
  smoke and reliability campaigns use burstable t4g with the CPU-credit charge priced at its worst case.
- **Fargate compute is small**: the nine benchmark runs plus three controls cost about USD 0.95.
- **The most uncertain lines are S3 requests and CloudWatch Logs** (DuckDB's range reads and
  DuckLake's file writes; HAPI's log volume). They are estimates to be replaced by measured values
  after the smoke test.
- Earlier drafts used SSE-KMS on S3, which priced about USD 0.30–0.45 per campaign of KMS requests;
  SSE-S3 removes that (ADR 0006).

The benchmark on each architecture alternative (same run plan):

| Alternative | Subtotal | Total +30% |
|---|---:|---:|
| A. One EC2 host running the upstream Compose stack | 2.80 | **3.65** |
| B. Serverless hybrid (recommended) | 7.56 | **9.83** |
| C. Extended AWS-managed services | 12.11 | **15.75** |
| D. High-availability profile | 16.94 | **22.03** |

Persistent guardrail stack between campaigns (state bucket, watchdog Lambda and schedule, and from
A-81 the image registry `pdr-images`): about USD 0.31 per month with contingency (0.24 before it).
The registry is USD 0.20 of that, an upper bound: two retained pipeline releases at the measured
1.0 GB uncompressed each ([document 26](26-image-registry.md)). Without the registry: USD 0.05.

## 3. Monthly projections

Built from resource configurations and usage, **not** by multiplying a campaign by 30. Gross list
price per month, by cost class. One-time deployment costs (image builds in GitHub Actions, the
first deployment) are not modeled separately: deployment hours are inside each scenario's
infrastructure window, and the class is kept for the reconciliation.

| Projection | Fixed | Variable | Storage | Network | Observability | One-time | Subtotal | Total +30% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| M1: Daily batch operation (10x volume) | 24.16 | 6.06 | 2.76 | 37.40 | 2.00 | 0.00 | 72.38 | **94.09** |
| M2: Continuous API operation (1x data, low traffic) | 212.73 | 5.84 | 7.13 | 46.95 | 8.50 | 0.00 | 281.15 | **365.50** |
| M3: Medium-scale operation (30x, daily batch and API) | 472.26 | 50.33 | 25.30 | 66.30 | 26.50 | 0.00 | 640.69 | **832.90** |
| M4: High-availability production-like profile (30x) | 926.96 | 62.01 | 58.95 | 120.05 | 49.00 | 0.00 | 1,216.97 | **1,582.06** |

Observations: in M1 the NAT gateway (needed once the tasks run in private subnets around the
clock) costs more than the compute; continuous API operation is dominated by always-on tasks and
the databases, not by request volume. The monthly simulator is the same script. For a what-if run,
override any scenario parameter without editing the model, for example
`python cost/estimate.py --set M2-continuous-api.hapi_tasks=4` (repeatable; the value may be an
expression over the scenario's committed parameters, such as `infra_hours*1.5`). The output lists
every override, and an overridden run is never written over `cost/estimate.json`. Example
(estimate): M2 with four HAPI tasks instead of two is USD 476.08 per month with contingency,
against 365.50.

## 4. Excluded from the figures

- Taxes: depend on the billing entity and the account's country; applied after the estimate and
  never assumed to be zero.
- Currency conversion and card or bank fees, when the account is billed in another currency.
- Free tier and credits: **not assumed**. AWS free-tier terms changed for accounts created after
  July 2025, and eligibility depends on the account; any free-tier discount or credit appears only
  in the reconciliation, apart from the gross cost.
- AWS Support plans; GitHub Actions minutes (free standard runners for public repositories, to be
  confirmed for this repository's visibility); engineering time.

## 5. Preventive cost controls (designed in v0.1.0, built in v0.2.0–v0.4.0, untested on AWS)

AWS Budgets alerts are evaluated on billing data that arrives hours later; they are **not** a
real-time cap, and nothing in this design claims that the USD 50 ceiling is guaranteed by them.
Controls, in the order they act:

1. **Before deployment (preflight).** The estimate for the requested profile must be within the
   campaign's authorized amount; the account ID and region must match the authorization; the
   release gate must allow cloud deployment. Otherwise the workflow stops.
2. **By construction (Terraform and IAM).** Allowlisted instance classes and task sizes
   (validated variables; IAM conditions such as `rds:DatabaseClass` and `ec2:InstanceType` on the
   deployment role); maximum task count per state machine; Step Functions `TimeoutSeconds` on
   every task and on every execution; ECS task stop timeouts; RDS without public access, Multi-AZ,
   read replicas or snapshot retention in experiment profiles.
3. **While running (cost meter).** A Lambda computes the campaign's estimated spend every 15
   minutes from what is running (task-seconds by size, database-hours by class, S3 bytes) times the
   pricing snapshot. At an estimated **USD 20** it sets the campaign state to `restricted`, and the
   state machines skip optional steps; at an estimated **USD 35** it starts the preventive shutdown:
   evidence export, then destroy.
4. **Billing alerts.** One AWS Budget for the campaign's cost allocation tag with notifications at
   **USD 5, 10, 20 and 35** (actual and forecasted) to an SNS topic and e-mail. They confirm the
   meter; they do not replace it.
5. **Lifetime.** Every resource carries `pdr:expires-at` (at most 24 hours after deployment). An
   independent watchdog, in a separate Terraform state, deletes expired experiment resources by
   tag and deployment ID if the lifecycle workflow did not (ADR 0008).

## 6. Reconciliation record (per campaign, after billing data is available)

Machine-readable, one record per priced line, so estimate and bill can be compared line by line:
region; pricing reference date; service and SKU; resource configuration; runtime; request counts;
storage consumed; data scanned; network transfer; estimated cost; **actual reconciled cost** (Cost
Explorer by the campaign's cost allocation tag, and the Cost and Usage Report where enabled);
free-tier discount; credits (apart); gross list-price cost and net billed cost apart; and the unit
costs: per million records processed, per GB processed, per thousand API requests. Schema and
workflow: AWS v0.4.0 (item 0.4-10).
