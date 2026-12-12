# Guardrails plan from `main` at `e5183ae` (F-12 included), M-pre and apply proposal

> **Applied 2026-12-12 (D-83)** ([apply record](guardrails-apply-e5183ae.md)). This plan is
> consumed; any later change needs a new plan.

Recorded 2026-12-12. **Plan and simulation only.** No apply, import, `state rm`,
`force-unlock`, destroy or backend change. No policy, role, repository or resource was changed.
This plan replaces the `0b7ca07` plan ([record](guardrails-plan-main-0b7ca07.md)), which is
obsolete; its results stay as recorded.

The raw plan, its JSON, the extracted policies and the raw simulation results are kept outside
the repository, in a folder with owner-only permissions. The copies used for this record have the
account, every ARN, the state bucket name and the VPC IDs replaced.

**Neither the plan nor the simulation shows that the permissions work in AWS.** IAM decides
real requests only when a role makes them (R9; [validation matrix](../../20-iam-validation-matrix.md)).

## 1. Before the plan (measured)

| Check | Result |
|---|---|
| Commit | `main` at `e5183ae` (merge of #35, F-12) |
| Gates | `main` CI green at `e5183ae`: `checks`, `lint`, `security`, `terraform`, `adapters` (the five checks the `protect-main` ruleset requires) and `mutations`. The ruleset also forbids deletion and non-fast-forward pushes and requires pull requests |
| Source | `git archive e5183ae` of `infra/terraform` and `lifecycle`, copied over the working directory (the previous copy kept beside it). After the copy every file matched the archive. Differences from `0b7ca07`: only the F-12 files (`iam-guardrails` `main.tf`, `github.tf`, the new `nat-endpoint-protection.json`, its test; `cleanup.py` and `watchdog.py`) |
| Identity | the owner's local profile (SSO). Its account is the one in the state (compared locally, not printed) |
| Toolchain | Terraform 1.17.3, `hashicorp/aws` 6.75.0, `hashicorp/archive` 2.8.1. Dependency lock file unchanged |
| Init | `terraform init -input=false` only. No `-reconfigure`, no `-upgrade`, no migration |
| State | the current state object is the one written by the first apply (2026-12-11 03:18Z); every later version is a lock file of a plan, each followed by a delete marker. **No lock is held** (the latest lock version is a delete marker). No state write since the apply |
| Lambda source | eight files packaged from `lifecycle/` (`fake.py` and caches excluded). Compared with `0b7ca07`: `cleanup.py` and `watchdog.py` differ (F-12); the six others are identical |

## 2. Plan result (measured)

Run 2026-12-12 03:53:25Z to 03:53:37Z: **`Plan: 14 to add, 8 to change, 0 to destroy`**
(`0b7ca07`: 8 to add, 8 to change, 0 to destroy).

| Action | Resource | Compared with the `0b7ca07` plan |
|---|---|---|
| Add | managed policy `pdr-github-guardrails` | identical |
| Add (5) | its attachment to deploy, cleanup, run, audit and publish | identical |
| **Add (new)** | **managed policy `pdr-github-network-guardrails`**, path `/pdr/`, 1,435 characters | new (F-12): the six statements, identical to `nat-endpoint-protection.json` |
| **Add (5, new)** | **its attachment to deploy, cleanup, run, audit and publish** | new (F-12) |
| Change (5) | inline policies of the five GitHub roles | identical (the inline update waits for both attachments) |
| Change | the watchdog's inline policy | as in `0b7ca07`, **plus the six F-12 statements**; no statement removed or changed |
| Change | **`aws_lambda_function.watchdog`**: `source_code_hash` only | a new hash (F-12 code) |
| Change | state bucket policy (W4) | identical |
| Add (2) | **`pdr-images/pipeline` repository and its lifecycle policy** (A-81) | identical |
| Unchanged (22) | the OIDC provider, the boundary, the six roles and their trust policies, the budget, the alert topic, the state bucket and its other configuration, the watchdog schedule (`DISABLED`) and log group | the same 22 addresses |
| Replace or destroy | **none** | — |

**Lambda.** Only `source_code_hash` changes (`last_modified` unknown, as for any code update).
Runtime `python3.12`, handler, `arm64`, 256 MB, 120 s, role and reserved concurrency (`-1`)
equal before and after. Environment identical: only `PDR_REGISTRY_URI`; **no
`PDR_WATCHDOG_MODE`, so the handler stays in dry-run.** The schedule is a no-op and stays
`DISABLED`.

**Repository.** Unchanged from `0b7ca07`: `pdr-images/pipeline`, tags `IMMUTABLE`,
`force_delete = false`, `pdr:lifecycle = permanent`, scan on push, AES256; lifecycle: untagged
images expire after one day, the two most recent `v*` images kept, other tagged images expire
after 14 days. **An apply of this plan creates the registry.**

**Drift:** the same 13 benign entries as before, at the same addresses.

**Preserved decisions** (compared statement by statement with the `0b7ca07` plan):
G1 and G2 (`pdr-github-guardrails`, the inline policies), A-70 and A-71 (the same documents),
A-81 (registry and its denies), W1, W2 (watchdog statements unchanged, six added) and W4 (bucket
policy and lease denies identical). **A-80 stays deferred:** the `run` role has no statement on
`leases/*`. The OIDC provider is a no-op; no permanent resource is replaced or removed; the
registry file stays protected (D17, D18, R3, A1, W9, S5 below).

**Cost (estimate):** IAM, the Lambda code update and the plan's own calls: no charge. The
persistent guardrail stack with the registry: USD 0.24 a month before contingency, **USD 0.31
with it** (`python cost/estimate.py`, unchanged by F-12).

**Integrity** (SHA-256 of the files kept outside the repository):

| File | SHA-256 |
|---|---|
| plan binary | `11c3f9fe5957a0b1e124d8d705c79fc65e3b1f5f83a18afaa37b459d1be6d548` |
| plan JSON | `9d85079e7aca16a99f29eff75dda545c0b8a5fde87f8fd6029a68fd3c9403324` |
| Lambda archive built by the plan | `5635071cb63012ca3c2387780883764a4c60ae4d0c249752561d74a4ecd3d928` |
| list of the eight source files with their hashes | `919b7051d620af3599523909d187a416c64b6e3b74b890076c4632043f17a81e` |
| sanitized plan log | `1011063bacda370b516619377135cf1083acb29a30db8b82cfa2525258f90d32` |
| sanitized simulation results | `b47c47989997255d269191c6581948e44039960da9922df141fc6872bed62ffa` |

**Validity.** Valid only while `infra/terraform/` and the eight packaged files are unchanged on
`main` and the remote state is unchanged. Any later change needs a new plan before an apply.

## 3. IAM simulation M-pre (measured)

Run 2026-12-12 03:54:07Z to 03:57:26Z (three W12 probes afterwards), `iam simulate-custom-policy` only. Policies as for
`0b7ca07`, with `pdr-github-network-guardrails` added to each GitHub role and the new watchdog
inline policy.

**Result: 170 scenarios.** The 95 earlier scenarios, unchanged (same contexts, same
expectations): **95 of 95 as expected**. The 75 new F-12 scenarios: **71 as expected; four
differ (V72 to V75): the known default-VPC limitation, kept apart below.**

### The 95 earlier scenarios

Every decision is identical to `0b7ca07` except **W12**, now `explicitDeny`. **This is not the
default-VPC protection.** W12's context has the deployment ID `smoke-20261211t0000z`, which
`campaign.new_deployment_id` does not produce (its form is `<profile>-<MMDDHHMM>-<token>`), and
no `Name`. Three F-12 denies match it: `DenyNatEndpointMalformedDeployment`,
`DenyNatEndpointWithoutName` and `DenyNatEndpointForeignName` (a negated operator is true when
the key is absent). Measured by three further simulations of the watchdog's planned policy with
W12's context: without the malformed-ID deny, still denied; without the malformed-ID and the
no-`Name` denies, still denied; **without all six F-12 denies, allowed**, as in `0b7ca07`.
The F-12 scenarios use well-formed identifiers (`smoke-12121100-ab12`,
`pdr-smoke-12121100-ab12-nat`) so that each case varies one property only. The earlier contexts
and expectations were not changed, to keep the comparison.

### The F-12 scenarios

For deploy, cleanup and the watchdog, on both actions (F1 to F60):

| Case | Expected | Simulated (6 of 6) |
|---|---|---|
| legitimate (project, well-formed deployment ID and `Name`) | allowed | allowed |
| project tag missing / wrong | explicitDeny | explicitDeny |
| deployment tag missing / malformed | explicitDeny | explicitDeny |
| both tags missing | explicitDeny | explicitDeny |
| `Name` missing / foreign | explicitDeny | explicitDeny |
| permanent | explicitDeny | explicitDeny |
| another deployment, well formed | allowed (IAM cannot tell deployments apart; the code keeps it) | allowed |

Also: run, audit and publish cannot remove a legitimate NAT gateway (F61 to F63, implicit
deny); another region is refused (F64, F65); the tags F-12 reads cannot be added or removed on an
existing resource (F66 to F71).

### The default-VPC limitation (V72 to V75), kept apart

With legitimate tags and `ec2:Vpc` set to the default VPC, `DeleteNatGateway` and
`DeleteVpcEndpoints` are **allowed** for cleanup and the watchdog. The expectation states the
designed protection and was not changed; the result confirms F-12: **the simulator does not show
a direct default-VPC protection for these two actions**, and the official reference lists no
`ec2:Vpc` key for them. What keeps a resource of the default VPC: it lacks the project's tags,
deployment ID and `Name` (the F-12 denies), and the code refuses any NAT gateway or endpoint
outside a known, non-default VPC of the deployment, fail closed. **This is not a new divergence
and not a weaker protection than the `0b7ca07` plan**: the same limitation, now with the tag
denies in front. Whether it blocks the apply is the owner's decision.

**Limits of the simulator:** as in the `0b7ca07` record, section 3.

## 4. Scenarios added or changed

Resources show `<account>` and `<default-vpc>` in place of identifiers; the region us-east-1 is
omitted from the context. A bold decision differs from the expectation. The 94 other earlier
scenarios are listed in the `0b7ca07` record, section 4, with identical decisions.

| ID | Group | Principal | Action | Resource | Context | Expected | Simulated |
|---|---|---|---|---|---|---|---|
| W12 | W1 | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | ec2:Vpc=(the default VPC), pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| F1 | F-12: legitimate | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | allowed | allowed |
| F2 | F-12: project tag missing | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F3 | F-12: project tag wrong | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=other-project, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F4 | F-12: deployment tag missing | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F5 | F-12: deployment ID malformed | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F6 | F-12: both tags missing | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F7 | F-12: Name missing | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12 | explicitDeny | explicitDeny |
| F8 | F-12: Name foreign | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=nat-gateway-1 | explicitDeny | explicitDeny |
| F9 | F-12: permanent | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat, pdr:lifecycle=permanent | explicitDeny | explicitDeny |
| F10 | F-12: another deployment, well formed | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ff00, Name=pdr-smoke-12121100-ff00-nat | allowed (IAM cannot tell deployments apart; the code keeps it) | allowed |
| F11 | F-12: legitimate | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | allowed | allowed |
| F12 | F-12: project tag missing | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F13 | F-12: project tag wrong | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=other-project, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F14 | F-12: deployment tag missing | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F15 | F-12: deployment ID malformed | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F16 | F-12: both tags missing | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F17 | F-12: Name missing | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12 | explicitDeny | explicitDeny |
| F18 | F-12: Name foreign | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=nat-gateway-1 | explicitDeny | explicitDeny |
| F19 | F-12: permanent | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat, pdr:lifecycle=permanent | explicitDeny | explicitDeny |
| F20 | F-12: another deployment, well formed | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ff00, Name=pdr-smoke-12121100-ff00-nat | allowed (IAM cannot tell deployments apart; the code keeps it) | allowed |
| F21 | F-12: legitimate | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | allowed | allowed |
| F22 | F-12: project tag missing | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F23 | F-12: project tag wrong | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=other-project, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F24 | F-12: deployment tag missing | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F25 | F-12: deployment ID malformed | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F26 | F-12: both tags missing | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F27 | F-12: Name missing | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12 | explicitDeny | explicitDeny |
| F28 | F-12: Name foreign | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=nat-gateway-1 | explicitDeny | explicitDeny |
| F29 | F-12: permanent | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat, pdr:lifecycle=permanent | explicitDeny | explicitDeny |
| F30 | F-12: another deployment, well formed | deploy | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ff00, Name=pdr-smoke-12121100-ff00-nat | allowed (IAM cannot tell deployments apart; the code keeps it) | allowed |
| F31 | F-12: legitimate | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | allowed | allowed |
| F32 | F-12: project tag missing | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F33 | F-12: project tag wrong | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=other-project, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F34 | F-12: deployment tag missing | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F35 | F-12: deployment ID malformed | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F36 | F-12: both tags missing | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F37 | F-12: Name missing | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12 | explicitDeny | explicitDeny |
| F38 | F-12: Name foreign | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=nat-gateway-1 | explicitDeny | explicitDeny |
| F39 | F-12: permanent | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat, pdr:lifecycle=permanent | explicitDeny | explicitDeny |
| F40 | F-12: another deployment, well formed | deploy | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ff00, Name=pdr-smoke-12121100-ff00-nat | allowed (IAM cannot tell deployments apart; the code keeps it) | allowed |
| F41 | F-12: legitimate | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | allowed | allowed |
| F42 | F-12: project tag missing | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F43 | F-12: project tag wrong | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=other-project, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F44 | F-12: deployment tag missing | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F45 | F-12: deployment ID malformed | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F46 | F-12: both tags missing | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F47 | F-12: Name missing | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12 | explicitDeny | explicitDeny |
| F48 | F-12: Name foreign | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=nat-gateway-1 | explicitDeny | explicitDeny |
| F49 | F-12: permanent | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat, pdr:lifecycle=permanent | explicitDeny | explicitDeny |
| F50 | F-12: another deployment, well formed | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ff00, Name=pdr-smoke-12121100-ff00-nat | allowed (IAM cannot tell deployments apart; the code keeps it) | allowed |
| F51 | F-12: legitimate | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | allowed | allowed |
| F52 | F-12: project tag missing | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F53 | F-12: project tag wrong | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=other-project, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F54 | F-12: deployment tag missing | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F55 | F-12: deployment ID malformed | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F56 | F-12: both tags missing | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F57 | F-12: Name missing | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12 | explicitDeny | explicitDeny |
| F58 | F-12: Name foreign | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=nat-gateway-1 | explicitDeny | explicitDeny |
| F59 | F-12: permanent | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat, pdr:lifecycle=permanent | explicitDeny | explicitDeny |
| F60 | F-12: another deployment, well formed | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ff00, Name=pdr-smoke-12121100-ff00-nat | allowed (IAM cannot tell deployments apart; the code keeps it) | allowed |
| F61 | F-12: role without removals | run | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | implicitDeny | implicitDeny |
| F62 | F-12: role without removals | audit | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | implicitDeny | implicitDeny |
| F63 | F-12: role without removals | publish | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | implicitDeny | implicitDeny |
| F64 | F-12: other region | cleanup | `ec2:DeleteNatGateway` | `ec2:us-west-2:natgateway/nat-0sim` | RequestedRegion=us-west-2, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F65 | F-12: other region | watchdog | `ec2:DeleteNatGateway` | `ec2:us-west-2:natgateway/nat-0sim` | RequestedRegion=us-west-2, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | implicitDeny | implicitDeny |
| F66 | F-12: tag change | deploy | `ec2:CreateTags` | `ec2:us-east-1:natgateway/nat-0sim` | TagKeys=Name, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | implicitDeny | implicitDeny |
| F67 | F-12: tag change | deploy | `ec2:CreateTags` | `ec2:us-east-1:natgateway/nat-0sim` | TagKeys=pdr:deployment-id, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F68 | F-12: tag change | cleanup | `ec2:DeleteTags` | `ec2:us-east-1:natgateway/nat-0sim` | TagKeys=pdr:project, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F69 | F-12: tag change | cleanup | `ec2:CreateTags` | `ec2:us-east-1:natgateway/nat-0sim` | TagKeys=Name, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny | explicitDeny |
| F70 | F-12: tag change | watchdog | `ec2:CreateTags` | `ec2:us-east-1:natgateway/nat-0sim` | TagKeys=Name, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | implicitDeny | implicitDeny |
| F71 | F-12: tag change | watchdog | `ec2:DeleteTags` | `ec2:us-east-1:natgateway/nat-0sim` | TagKeys=pdr:project, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | implicitDeny | implicitDeny |
| V72 | default VPC (no ec2:Vpc key) | cleanup | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | ec2:Vpc=(the default VPC), pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny (not representable: limitation) | **allowed** |
| V73 | default VPC (no ec2:Vpc key) | cleanup | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | ec2:Vpc=(the default VPC), pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny (not representable: limitation) | **allowed** |
| V74 | default VPC (no ec2:Vpc key) | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | ec2:Vpc=(the default VPC), pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny (not representable: limitation) | **allowed** |
| V75 | default VPC (no ec2:Vpc key) | watchdog | `ec2:DeleteVpcEndpoints` | `ec2:us-east-1:vpc-endpoint/vpce-0sim` | ec2:Vpc=(the default VPC), pdr:project=payer-data-readiness, pdr:deployment-id=smoke-12121100-ab12, Name=pdr-smoke-12121100-ab12-nat | explicitDeny (not representable: limitation) | **allowed** |

## 5. Real validation proposal (level A, not authorized)

As in the [F-12 record](f12-nat-endpoint-protection.md), section 7: a temporary role with the
planned policies, `DryRun` calls against resources in a disposable, non-default VPC (S3 gateway
endpoints, no charge; one private NAT gateway for minutes), never against the default VPC;
acceptance: the legitimate case returns `DryRunOperation`, every negative case
`UnauthorizedOperation`; cost under USD 0.05 (estimate). It needs its own authorization.

## 6. Consolidated apply proposal (for the owner's decision)

**Scope: one apply of this saved plan** (`14 to add, 8 to change, 0 to destroy`), from the same
working directory, with the same variables, after checking that `main`, the sources and the state
are unchanged (otherwise a new plan). It covers:

- **Guardrails and IAM:** `pdr-github-guardrails` and `pdr-github-network-guardrails` with ten
  attachments; the five inline policies; the watchdog's policy (W1, W2, W4 statements, F-12).
- **W4:** the state bucket policy, which binds every principal, administrators and break-glass
  included: a lease write without `If-Match` or `If-None-Match` is refused from the apply on.
- **F-12:** the six denies for the GitHub roles and the watchdog.
- **Lambda:** code update only; stays in dry-run; the schedule stays `DISABLED`.
- **Registry: the apply creates `pdr-images/pipeline` and its lifecycle policy.** This needs
  its own explicit approval; A-81's conceptual approval is not an authorization to create it.
  Retention: untagged images one day; two most recent `v*` kept; other tagged images 14 days;
  `force_delete = false`, `permanent`.

**Order (Terraform's graph):** the managed policies, then their attachments, then the inline
policies (`depends_on` on both attachments); the Lambda code, the bucket policy and the registry
independently.

**Recurring cost (estimate):** USD 0.31 a month with contingency; the registry stores nothing
until an image is published (then about USD 0.20 a month for two releases). Within the USD 50
budget; the C1 allocation of USD 3 is not used.

**Partial-apply risks and recovery:**
- An interruption after the attachments and before the inline policies leaves the roles with
  their earlier, wider inline policies plus the new denies: never more permission. A re-apply of
  a new plan converges.
- An interruption before the attachments: the earlier state, unchanged.
- The bucket policy alone applied with the old Lambda code: the deployed watchdog is disabled
  and does not write leases.
- The registry created and the rest failed: an empty repository, no cost; kept.
- Recovery is never `destroy`, `state rm` or `force-unlock` without separate authorization; a
  state lock left behind is reported, not removed.

**Validations after the apply (each needs its own authorization unless stated):**
1. Read-only: a new plan shows no changes; Lambda hash, environment and schedule as planned;
   the repository's settings.
2. Level M: `simulate-principal-policy` against the real roles, repeating these 170 scenarios.
3. Level A1: conditional lease writes (W4), A2 for the session policies.
4. Level A for F-12: the dry-run proposal in section 5.

**Still not authorized by this proposal:** image publication, environments or secrets,
operational workflows, the watchdog's activation, destructive validations, deploy, C1 to C3.
