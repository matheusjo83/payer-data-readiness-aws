# C1 smoke — authorization and readiness

Checked 2026-12-10 from released AWS v0.7.0 at `5498330` (upstream v3.9.0).
The owner authorized C1 in the connected experiment account under D-72, using
the smoke profile in us-east-1. The committed estimate is USD 2.16 with
contingency, within the USD 3 planning allocation. C2, C3 and C4 have separate
authorization scopes. No resource was created, updated or deleted in this
preflight, and no campaign cost was incurred.

| Check | Observed result |
|---|---|
| AWS session | STS accepted the named terminal profile. The default credential lookup returned no credentials. Account and role identifiers were suppressed. |
| AWS OIDC and project inventory | IAM returned zero GitHub Actions OIDC providers. The regional tagging API returned zero resources for the project tag in us-east-1. This query does not establish account-wide inventory or replace a deployment audit. |
| GitHub protected environment | `aws-campaign` was absent. The approved protected OIDC path cannot start from a local CLI session alone. |
| Cost model and cached inputs | The smoke estimate reproduced as USD 2.16 against the USD 3 allocation. All 50 checksum-locked files in the local staging cache matched. |
| Live lifecycle | The cloud campaign workflow remains a template. Its referenced `tools/lifecycle/campaign.py` executor does not exist. The deploy, evidence export, cleanup and residual audit cannot run end to end. |
| Release and campaign scopes | v0.8.0 remains blocked. The recorded C1 approval is limited to that campaign. Global v0.8.0 authorization would also require benchmarks and other evidence outside C1. |

## Offline changes

The preflight now reports an unset AWS spend authorization as a blocked
check alongside the other readiness checks. The watchdog Lambda receives
the D-62 registry URI from the guardrails state bucket. Its schedule remains
disabled and its handler defaults to dry-run while the live controller and
registry initialization are being prepared.

The local lifecycle and watchdog suite passed 11 tests. The Terraform
budget-guardrails module passed four mocked tests, including the registry
URI, disabled schedule and dry-run default.

## Remaining C1 prerequisites

Implement C1-only live preflight, register the deployment before applying
Terraform, and verify the evidence export, teardown and residual audit
paths against mocked failures. Prepare protected GitHub OIDC and validate the
guardrails registry and watchdog path. Validate digest-pinned smoke images,
task configuration and account binding before opening a cloud deployment
window. Keep the release gate for the v0.8.0 artifact separate from the
campaign preflight so it does not require results from the very run it admits.
Use the [approved execution plan](../../16-execution-plan.md) and
[lifecycle policy](../../07-lifecycle-policy.md) as the acceptance criteria.

**Update 2026-12-11 (A-79, D-81).** C1's acceptance criteria are:
- the pipeline workload and the SMART key writer passed;
- live permissions held;
- destroy succeeded;
- the independent audit found no residual.

C1 does not validate HAPI: the smoke profile has no API service. HAPI restart persistence and the
API recovery paths are mandatory in C3 (document 16, C1 scope).
