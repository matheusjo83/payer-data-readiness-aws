# v0.7.0 experimental execution plan

**Status: approved for v0.7.0 planning under D-71 (2026-12-10).** v0.7.0 covers
integration and planning with an AWS spend ceiling of USD 0.00. Cloud execution
requires separate authorization for v0.8.0 or later.

## Release evidence and preflight

- Freeze upstream v3.9.0 at `7920c4dc87def9495260f6d7a12c0d84548b59f4`.
  Record the final AWS commit, the two input locks and the exact image digests
  and SBOMs. Use synthetic datasets only.
- At the final runtime commit, retain the regression result and the four 1×
  equivalence cases: matched CDC and scale, each on x86_64 and arm64. Reference
  and repeat control use the released upstream. Require both unseeded CI
  functional cases, the adapted proxy proofs and HAPI restart persistence. Existing evidence follows
  [the implementation log](15-upstream-v3.9.0-impact.md#9-implementation-log-v070-local-d-68).
- Review the [security requirements](08-security-requirements.md), the
  task/role/secret matrix in the [D-69 design](15-upstream-v3.9.0-impact.md#10-the-smart-client-keys-on-aws-a-58-d-68-d-69),
  and validation reports on the final runtime commit. Confirm private RDS with
  verified TLS, task-scoped secret access and no direct read by the general
  pipeline role. Verify the A-52 proxy is confined to the test profile.
  Preserve the k6 Critical gate and the upstream finding, and validate the
  fixed derivative digest before permitting C3.
- Reconcile the selected deployment profiles and pricing snapshot with the
  final sizing. The amounts below use the committed cost model and snapshot.
  Bring the refreshed estimate, evidence and release gate output to the
  owner for review before any authorized cloud campaign.

## Proposed sequence after authorization

| Campaign | Workload and control | Recorded estimate with contingency | Planning allocation |
|---|---|---:|---:|
| C1 smoke | [Smoke profile](../infra/terraform/profiles/smoke.tfvars.json), synthetic 1×. Pipeline workload and the SMART key writer; live permissions; first cleanup and independent audit (A-79) | USD 2.48 | USD 4 (D-102; USD 3 under D-72) |
| C2 benchmark | [Benchmark profile](../infra/terraform/profiles/benchmark.tfvars.json), 1×, 10× and 30×, three runs each on x86 On-Demand; three 1× PostgreSQL sidecar controls | USD 9.83 | USD 11 (D-102; USD 12 before) |
| C3 reliability and load | API workloads at 1×, authorization, **HAPI restart persistence for Patient Access and Provider Access (mandatory, moved from C1 by A-79)**, failure/recovery and k6; separate authorization and validated fixed k6 digest required | USD 8.70 | USD 10 |
| C4 optimization | ARM64 and Spot, one factor changed at a time after the baseline is accepted, under its own authorization | USD 8.85 | USD 10 |

The [cost estimate](02-cost-estimate.md) records a gross us-east-1 planning
total of USD 29.86 (29.54 before B2, D-89, added the C1 data preparation), with a USD 15 reserve. These figures are estimates under the
snapshot inputs. Record the actual campaign window, measured usage and billed
cost separately. Apply the approved per-campaign limit and the earlier of its
approved deadline or 24 hours after deployment. The separate task-storage
control in the methodology needs its own sizing and cost reconciliation
before it is added to the authorized C2 workload. Escalate overruns or a failed
preflight to the owner before starting or extending a campaign.

For C1, exercise creation and cleanup first. Capture live OIDC and IAM
controls, runtime PostgreSQL and wal2json versions, CDC slot behavior, S3
access from the task role, and SMART key delivery with least privilege. A
passing C1 and a clean residual audit are prerequisites to proposing C2
execution.

**C1 scope (A-79, D-81).** The smoke profile deploys the `pipeline` and `utility`
services only, with no API service, so HAPI cannot run in C1. C1 runs:
- the pipeline workload;
- the SMART key writer step (`fhir-clients`), its post-step storing the keys in
  Secrets Manager.

**Moved to C3, where they are mandatory:**
- Patient Access and Provider Access persistence after HAPI restarts;
- the API recovery paths.

C1 evidence does not claim HAPI validation. **The final scope is not reduced:**
release v0.8.0 still requires every check in the table below.

| Check | C1 | C2 | C3 |
|---|---|---|---|
| Creation, lease, registry, destroy, independent audit, no residual | **required** | required | required |
| Live OIDC trust and role permissions (level C of the IAM matrix) | **required** for the roles C1 uses | required | required |
| Pipeline workload (`lakehouse-full-refresh`) on the smoke profile | **required** | at 1×, 10×, 30× | — |
| PostgreSQL and wal2json versions, CDC slot behaviour, task-role S3 access | **required** | required | — |
| SMART key writer and least-privilege key delivery | **required** (writer and storage) | — | required (delivery to the API) |
| HAPI restart persistence, Patient Access and Provider Access | not run (no API service) | — | **required** |
| API recovery paths, authorization, failure checks | not run | — | **required** |
| k6 load (fixed derivative digest) | — | — | **required** |
| Benchmark timings, controls and resource measurements | — | **required** | — |

**Second planned C1 execution** (owner's financial controls, 2026-12-11). It is allowed only
when every condition holds:
- execution 1 passed;
- its independent audit completed with no residual;
- it used at most 5 infrastructure hours;
- `E1 + max(1.08, E1) + 0.30 ≤ 3.00`, with E1 the larger of the estimate at
  the measured hours and the billed amount.

The controller enforces these conditions at preflight ([document 22, section 8](22-campaign-controller.md)).
Any further run is a retry and needs a new authorization. The C1 allocation is USD 4 since D-102
(USD 3 under D-72; C2 USD 12 to 11), and the USD 50 total and USD 15 reserve do not change. All figures are estimates at list prices until reconciled with
billing.

For C2, follow the [experimental methodology](09-experimental-methodology.md)
for seeds, workload comparability, control results, timings and resource
measurements. Preserve the existing quality thresholds. Retain the
input and post-CDC fingerprints and any failed or incomplete runs. For C3,
keep performance evidence separate from the isolated outage proof. The
A-52 proxy proof tests the application's behavior under a local interruption.
Any AWS failure experiment has its own approved hypothesis and scope.

## Evidence and closure

Apply the [lifecycle policy](07-lifecycle-policy.md) on success, failure,
cancellation or timeout. Export and verify sanitized artifacts before removing
campaign resources. Record checksums, run and commit IDs, test outcomes and
limitations, Terraform evidence, lifecycle events and actual costs. Keep the
watchdog available until the residual audit is clean. Restrict cleanup to the
registered scope and report unresolved resources and charges. Submit the
reconciled cost and evidence package for owner review before any later campaign.

The Phase 12 audit proposal remains a later integration dependency. It
requires a validated upstream release and review of its impact before
changing the baseline or campaign workload.
