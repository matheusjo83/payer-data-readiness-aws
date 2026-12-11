# v0.7.0 experimental execution plan

**Status: draft for owner review.** v0.7.0 covers integration and planning with
an AWS spend ceiling of USD 0.00. Cloud execution begins only under a separate
authorization for v0.8.0 or later. This draft records the inputs and decisions
for that review.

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
  owner for review. The presence of this plan file only records the draft.

## Proposed sequence after authorization

| Campaign | Workload and control | Recorded estimate with contingency | Planning allocation |
|---|---|---:|---:|
| C1 smoke | [Smoke profile](../infra/terraform/profiles/smoke.tfvars.json), synthetic 1×. Validate workload, live permissions and first cleanup | USD 2.16 | USD 3 |
| C2 benchmark | [Benchmark profile](../infra/terraform/profiles/benchmark.tfvars.json), 1×, 10× and 30×, three runs each on x86 On-Demand; three 1× PostgreSQL sidecar controls | USD 9.83 | USD 12 |
| C3 reliability and load | API workloads at 1×, authorization, failure/recovery and k6; separate authorization and validated fixed k6 digest required | USD 8.70 | USD 10 |
| C4 optimization | ARM64 and Spot, one factor changed at a time after the baseline is accepted, under its own authorization | USD 8.85 | USD 10 |

The [cost estimate](02-cost-estimate.md) records a gross us-east-1 planning
total of USD 29.54, with a USD 15 reserve. These figures are estimates under the
snapshot inputs. Record the actual campaign window, measured usage and billed
cost separately. Apply the approved per-campaign limit and the earlier of its
approved deadline or 24 hours after deployment. The separate task-storage
control in the methodology needs its own sizing and cost reconciliation
before it is added to the authorized C2 workload. Escalate overruns or a failed
preflight to the owner before starting or extending a campaign.

For C1, exercise creation and cleanup first. Capture live OIDC and IAM
controls, runtime PostgreSQL and wal2json versions, CDC slot behavior, S3
access from the task role, and SMART key delivery with least privilege. Verify
Patient Access and Provider Access persistence after HAPI restarts and
validate the required recovery paths. A passing C1 and a clean residual audit
are prerequisites to proposing C2 execution.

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
