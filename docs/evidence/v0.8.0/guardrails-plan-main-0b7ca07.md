# Guardrails plan from `main` at `0b7ca07` and IAM simulation M-pre

> **Obsolete (2026-12-12).** Replaced by the plan from `e5183ae`, which includes F-12
> ([record](guardrails-plan-main-e5183ae.md)). The results below stay as recorded.

Recorded 2026-12-12. **Plan and simulation only.** No apply, import, `state rm`,
`force-unlock`, destroy or backend change. No policy, role, repository or resource was changed.
This plan replaces the `6334336` plan ([record](guardrails-plan-main-6334336.md)), which is
obsolete.

The raw plan, its JSON, the extracted policies and the raw simulation results are kept outside
the repository, in a folder with owner-only permissions. The copies used for this record have the
account, every ARN, the state bucket name and the default VPC ID replaced.

**Neither the plan nor the simulation shows that the permissions work in AWS.** IAM decides
real requests only when a role makes them (R9; [validation matrix](../../20-iam-validation-matrix.md)).

## 1. Before the plan (measured)

| Check | Result |
|---|---|
| Gates | every PR of the consolidation merged (#18, #20 to #33); `main` CI green at `0b7ca07`, every job including `mutations` (109 of 109 detected). Local run at `50b9e9b` (the same Terraform and `lifecycle/` sources as `0b7ca07`): 602 unit tests OK (37 integration skips, run by the `adapters` job), Ruff, `check_repo` (0 findings), integrity check (0 problems), `tools/terraform/check.sh` exit 0 with Checkov 0 failures in every profile |
| Source | `git archive 0b7ca07` of `infra/terraform` and `lifecycle`, copied over the approved working directory (the previous copy kept beside it). After the copy every file matched the archive |
| Identity | the owner's local profile (SSO, renewed by the owner before the run). Its account is the one in the state (compared locally, not printed) |
| Toolchain | Terraform 1.17.3, `hashicorp/aws` 6.75.0, `hashicorp/archive` 2.8.1. The dependency lock file is identical to `main` |
| Init | `terraform init -input=false` only, to install the new `image-registry` module. No `-reconfigure`, no `-upgrade`, no migration. A first attempt failed on the expired SSO token before reading the backend; nothing was written |
| Backend | unchanged: S3, key `guardrails/terraform.tfstate`, us-east-1 |
| Lambda source | eight files packaged from `lifecycle/` (`fake.py` and caches excluded). Compared with `6334336`: `cleanup.py`, `inventory.py`, `lease.py` and `watchdog.py` differ; `__init__`, `costmeter`, `tags` and `teardown` are identical |

## 2. Plan result (measured)

Run 2026-12-12 02:22:57Z to 02:23:09Z: **`Plan: 8 to add, 8 to change, 0 to destroy`**.

| Action | Resource | Compared with the `6334336` plan |
|---|---|---|
| Add | managed policy `pdr-github-guardrails` | three statements added: `DenyImagePushExceptPublish`, `DenyImageRegistryChanges` (A-81) and `DenyUnconditionalLeaseWrites` (W4) |
| Add (5) | its attachment to deploy, cleanup, run, audit and publish | identical |
| Change (4) | inline policies of deploy, cleanup, run and audit | identical |
| Change | inline policy of publish | `PushImages` now on `repository/pdr-images/*` (A-81); otherwise identical |
| Change | the watchdog's inline policy | W1 and W2: `DestroyTaggedOnly` requires `pdr:deployment-id`; added `DenyPermanentRemoval`, `DenyDefaultVpcContents`, `ActivityList`, `ActivityRead`, `DenyLeaseDeletion`, `DenyUnconditionalLeaseWrites` |
| Change | **`aws_lambda_function.watchdog`**: `source_code_hash` only | new hash (archive of the eight files) |
| Change | **state bucket policy** (W4) | new: `DenyUnconditionalLeaseWrites`, `DenyLeaseCreateExceptIfAbsent`, `DenyWildcardLeaseOverwrite`, `DenyLeaseDeletion` for every principal; `DenyInsecureTransport` unchanged |
| Add (2) | **`pdr-images/pipeline` repository and its lifecycle policy** (A-81) | new |
| Unchanged (22) | the OIDC provider, the boundary, the six roles and their trust policies, the budget, the alert topic, the state bucket and its other configuration, the watchdog schedule (`DISABLED`) and log group | the same resource addresses as the no-ops of `6334336`, less the state bucket policy |
| Replace or destroy | none | — |

**The Lambda change.** Only `source_code_hash` changes; `last_modified` becomes unknown, as for
any code update. Runtime `python3.12`, handler, `arm64`, 256 MB, 120 s, role, storage, logging,
tracing and reserved concurrency (`-1`) are equal before and after. The environment is identical:
only `PDR_REGISTRY_URI`, **no `PDR_WATCHDOG_MODE`, so the handler stays in dry-run.** The schedule
is a no-op and stays `DISABLED`.

**The repository.** `pdr-images/pipeline`: tags `IMMUTABLE`, scan on push, AES256,
`force_delete = false`, tags `pdr:lifecycle = permanent`. Lifecycle: untagged images expire after
one day, the two most recent `v*` images are kept, other tagged images expire after 14 days. Only
`pipeline` is in the module's default list. An apply of this plan **creates the registry**, which
needs its own authorization (A-81; not authorized now).

**Drift:** the same 13 benign entries as the `6334336` plan, at the same addresses.

**For a future apply (not authorized):**
- As before, no `depends_on` orders the attachments before the inline shrink. A partial apply
  would leave a GitHub role with fewer permissions, never more. A re-apply converges.
- The bucket policy binds every principal, administrators and break-glass included. A lease write
  without `If-Match` or `If-None-Match` is refused from the apply on. The deployed watchdog is
  disabled, and the package that writes leases conditionally is in the same apply.

**Cost (estimate):** IAM, the Lambda code update and the plan's own calls: no charge. The
persistent guardrail stack with the registry: USD 0.24 a month before contingency, **USD 0.31 with
it** (`python cost/estimate.py`), of which the registry is USD 0.20 for two retained releases. An
empty repository stores nothing; the registry cost starts with the first published image.

**Integrity** (SHA-256 of the files kept outside the repository):

| File | SHA-256 |
|---|---|
| plan binary | `468e2a16f2e10c3af63f088d4288b1b919cac2bba8f36f7314c8c8c3789fcc7e` |
| plan JSON | `bb0e24ab91de84f8c9d177913b53c869d684b9e138855d3a4cba9c4ebc21a538` |
| Lambda archive built by the plan | `a332158a6f84c8c56a321f076e4b06413b30ceec65e55b3629f8f3e310f0828a` |
| list of the eight source files with their hashes | `16b73567b1b1040477cde4a68efefa8c3bc3027b1d498f7b9953268511dcc8f6` |
| sanitized plan log | `097cad3e27f7c4864c5e0a22b723cf6772fc834e515df2b4ae9b527bc7b16e56` |
| sanitized simulation results | `3ea6de970f0074294ebd10d9c7a234e98bdfa752761aacf2e383f954dfb40479` |

**Validity.** This plan is valid only while `infra/terraform/` and the eight packaged files of
`lifecycle/pdr_lifecycle/` are unchanged on `main` and the remote state is unchanged. Any later
change to them needs a new plan before an apply.

## 3. IAM simulation M-pre (measured)

Run 2026-12-12 02:24:51Z to 02:27:02Z, AWS CLI 2.43.3, `iam simulate-custom-policy` only.

**Policies:** the planned documents from the plan JSON:
- each GitHub role: its inline policy plus `pdr-github-guardrails`;
- the watchdog: its inline policy alone (the managed policy is not attached to it);
- the state bucket policy as a resource policy, for a caller whose own policy allows `s3:*`
  (an administrator-like principal; the bucket policy binds every principal);
- the cleanup template's `plan` and `verify` session policies, each alone.

**Changes from the `6334336` scenarios:**
- expectations corrected after that run: D2, C5 and C13 expect the explicit deny of
  `DenyOtherRegions`; D11 is kept as the one-resource case and D11b adds the default VPC's ARN;
- W1, W2 and W4 are now in the plan, so W4, W5, W6, W8 and W12 expect a deny, W11 an allow;
- new: D20b/D20c, C11b, W7b (conditional lease writes allowed), P4 to P7 (registry), W11b,
  W11c, W13, W14 (W2 scope), B1 to B8 (bucket policy).

**Result:** 95 scenarios. **94 matched the expected decision. One differed: W12, a weaker
protection than designed (finding F-12 below).**

| Group | Scenarios | What they show |
|---|---|---|
| Region | D1, D2, C5, C13, W3 | us-east-1 allowed; other regions explicitly denied for the GitHub roles, implicitly for the watchdog |
| Project and deployment ownership | D7–D9, C1–C3, C16–C17, R1–R2, W1–W2, W4 | removals need `pdr:project` **and** `pdr:deployment-id`, now for the watchdog too (W4, W1 applied) |
| Permanent resources | D10, D21–D23, C4, C21, W5 | explicit denies, now for the watchdog too (W5) |
| Default VPC | D11, D11b, D12, C20, W12 | explicit deny by ARN and by `ec2:Vpc`, **except W12** |
| State and registry file | D17–D18, C6, C8–C9, R3, A1, W9 | unchanged |
| Leases (W4) | D19–D20c, C10–C11b, W7–W8, B1–B8 | a write needs `If-None-Match: *` (create) or `If-Match` with an ETag; unconditional writes, `If-Match: *`, `If-None-Match` other than `*`, deletes, version deletes and plain HTTP are refused, by the role policies and by the bucket policy for every principal |
| Image registry (A-81) | P1–P7 | publish pushes to `pdr-images/*` only; other roles cannot push; nobody changes or deletes the repositories or their settings |
| Tag protection | D3–D6, C14–C15, A2 | unchanged |
| Identity | D13–D16, D24, C18–C19 | unchanged |
| Broad scope (F1) | C12–C13 | unchanged |
| Watchdog scope (W1, W2) | W6, W11–W11c, W13–W14 | the twelve removals of W1 are gone (W6); Step Functions reads only on tagged `pdr-*` state machines, no stop |
| Session policies | S1–S9 | unchanged |

### Finding F-12: `ec2:Vpc` does not apply to `DeleteNatGateway` or `DeleteVpcEndpoints`

- W12 (the watchdog, `ec2:DeleteNatGateway`, `ec2:Vpc` = the default VPC) was simulated
  **allowed**. The watchdog's `DenyDefaultVpcContents` uses the same `ArnEquals` form as the
  guardrails' statement that denies C20.
- Probes with a minimal policy (allow `ec2:*`, deny `ec2:*` with `ec2:Vpc` = the default VPC):
  `DeleteSecurityGroup` and `DeleteSubnet` **denied**; `DeleteNatGateway` and
  `DeleteVpcEndpoints` **allowed**. The cleanup role's `DeleteNatGateway` with the full planned
  policies is also allowed.
- Reading (hypothesis): the simulator does not supply `ec2:Vpc` for these two actions, which
  matches the key not being among their condition keys. If AWS behaves the same, the default-VPC
  deny does not protect NAT gateways or VPC endpoints, for the watchdog nor for the GitHub roles.
  Only a real request (level A or C) shows it.
- What still protects them: the removal statements need `pdr:project` and `pdr:deployment-id`
  (W1), `pdr:lifecycle = permanent` is denied, and the code checks the deployment before acting.
  A NAT gateway or endpoint in the default VPC that the project did not create has no such tags.
- Not changed here. Options for the owner: keep the tag protection as the control and
  document the limit; or deny these two actions on resources without the project's tags. Either
  way it changes the plan, so it should be decided before an apply.

**Limits of the simulator** (they apply to every row): session policies are not intersected with
the role (A2 needed); the bucket policy was simulated only for the lease scenarios B1 to B8;
`pdr-boundary` was not simulated; the operator supplies the context keys (a real request may
carry others, or several resources, as D11 and F-12 show); S3 bucket ABAC, service-side calls and
SCPs are not simulated; conditional-write semantics remain S3 behaviour (level A1).

Levels M after the apply, A1, A2 and C remain each under their own authorization.

## 4. Scenarios

Resources show `<account>`, `<default-vpc>` and `pdr-tfstate-<redacted>` in place of the
identifiers; `pdr-tfstate-sim` is a synthetic name; the region us-east-1 is omitted from the
context. A bold decision differs from the expectation.

| ID | Principal | Action | Resource | Context | Expected | Simulated |
|---|---|---|---|---|---|---|
| D1 | deploy | `ec2:CreateVpc` | `ec2:us-east-1:vpc/*` | — | allowed | allowed |
| D2 | deploy | `ec2:CreateVpc` | `ec2:us-west-2:vpc/*` | RequestedRegion=us-west-2 | explicitDeny | explicitDeny |
| D3 | deploy | `ec2:CreateTags` | `ec2:us-east-1:vpc/*` | ec2:CreateAction=CreateVpc | allowed | allowed |
| D4 | deploy | `ec2:CreateTags` | `ec2:us-east-1:vpc/vpc-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | implicitDeny | implicitDeny |
| D5 | deploy | `ec2:CreateTags` | `ec2:us-east-1:vpc/vpc-0sim` | ec2:CreateAction=CreateVpc, TagKeys=pdr:project, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| D6 | deploy | `ec2:DeleteTags` | `ec2:us-east-1:vpc/vpc-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| D7 | deploy | `ec2:DeleteSubnet` | `ec2:us-east-1:subnet/subnet-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed | allowed |
| D8 | deploy | `ec2:DeleteSubnet` | `ec2:us-east-1:subnet/subnet-0sim` | pdr:project=other-project, pdr:deployment-id=x | implicitDeny | implicitDeny |
| D9 | deploy | `ec2:DeleteSubnet` | `ec2:us-east-1:subnet/subnet-0sim` | pdr:project=payer-data-readiness | implicitDeny | implicitDeny |
| D10 | deploy | `ec2:DeleteSubnet` | `ec2:us-east-1:subnet/subnet-0sim` | pdr:lifecycle=permanent, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| D11 | deploy | `ec2:CreateSubnet` | `ec2:us-east-1:subnet/*` | ec2:Vpc=(the default VPC) | allowed (simulator: one resource at a time) | allowed |
| D11b | deploy | `ec2:CreateSubnet` | `ec2:us-east-1:vpc/<default-vpc>` | — | explicitDeny | explicitDeny |
| D12 | deploy | `ec2:DeleteVpc` | `ec2:us-east-1:vpc/<default-vpc>` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| D13 | deploy | `iam:CreateRole` | `iam::role/pdr/pdr-smoke-task` | iam:PermissionsBoundary=iam policy/pdr/pdr-boundary | allowed | allowed |
| D14 | deploy | `iam:CreateRole` | `iam::role/pdr/pdr-smoke-task` | — | implicitDeny | implicitDeny |
| D15 | deploy | `iam:CreateRole` | `iam::role/pdr-other` | iam:PermissionsBoundary=iam policy/pdr/pdr-boundary | explicitDeny | explicitDeny |
| D16 | deploy | `iam:CreateUser` | `iam::user/x` | — | explicitDeny | explicitDeny |
| D17 | deploy | `s3:PutBucketPolicy` | `s3:::pdr-tfstate-sim` | — | explicitDeny | explicitDeny |
| D18 | deploy | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/registry/deployments.json` | — | explicitDeny | explicitDeny |
| D19 | deploy | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | explicitDeny | explicitDeny |
| D20 | deploy | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | explicitDeny | explicitDeny |
| D20b | deploy | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | if-none-match=* | allowed | allowed |
| D20c | deploy | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | if-match="etag-sim" | allowed | allowed |
| D21 | deploy | `lambda:UpdateFunctionCode` | `lambda:us-east-1:function:pdr-watchdog` | — | explicitDeny | explicitDeny |
| D22 | deploy | `budgets:ModifyBudget` | `budgets::budget/pdr` | — | explicitDeny | explicitDeny |
| D23 | deploy | `sns:SetTopicAttributes` | `sns:us-east-1:pdr-guardrails-alerts` | — | explicitDeny | explicitDeny |
| D24 | deploy | `iam:PassRole` | `iam::role/pdr/pdr-smoke-task` | iam:PassedToService=ec2.amazonaws.com | implicitDeny | implicitDeny |
| C1 | cleanup | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed | allowed |
| C2 | cleanup | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness | implicitDeny | implicitDeny |
| C3 | cleanup | `rds:DeleteDBInstance` | `rds:us-east-1:db:other-db` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | implicitDeny | implicitDeny |
| C4 | cleanup | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:lifecycle=permanent, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| C5 | cleanup | `rds:DeleteDBInstance` | `rds:us-west-2:db:pdr-smoke-db` | RequestedRegion=us-west-2, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| C6 | cleanup | `s3:DeleteBucket` | `s3:::pdr-tfstate-sim` | — | explicitDeny | explicitDeny |
| C7 | cleanup | `s3:DeleteBucket` | `s3:::pdr-smoke-sim-evidence` | — | allowed | allowed |
| C8 | cleanup | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/campaigns/smoke.tflock` | — | allowed | allowed |
| C9 | cleanup | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/campaigns/smoke/terraform.tfstate` | — | implicitDeny | implicitDeny |
| C10 | cleanup | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | explicitDeny | explicitDeny |
| C11 | cleanup | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | explicitDeny | explicitDeny |
| C11b | cleanup | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | if-match="etag-sim" | allowed | allowed |
| C12 | cleanup | `ecs:DeregisterTaskDefinition` | `*` | — | allowed | allowed |
| C13 | cleanup | `ecs:DeregisterTaskDefinition` | `*` | RequestedRegion=us-west-2 | explicitDeny | explicitDeny |
| C14 | cleanup | `ec2:CreateTags` | `ec2:us-east-1:vpc/vpc-0sim` | ec2:CreateAction=CreateVpc, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| C15 | cleanup | `rds:RemoveTagsFromResource` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| C16 | cleanup | `ecs:StopTask` | `ecs:us-east-1:task/pdr-smoke/abc` | — | allowed | allowed |
| C17 | cleanup | `ecs:StopTask` | `ecs:us-east-1:task/other/abc` | — | implicitDeny | implicitDeny |
| C18 | cleanup | `iam:DeleteRole` | `iam::role/pdr/pdr-smoke-task` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed | allowed |
| C19 | cleanup | `iam:DeleteRole` | `iam::role/pdr/pdr-github-deploy` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| C20 | cleanup | `ec2:DeleteSecurityGroup` | `ec2:us-east-1:security-group/sg-0sim` | ec2:Vpc=(the default VPC), pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| C21 | cleanup | `scheduler:DeleteSchedule` | `scheduler:us-east-1:schedule/default/pdr-watchdog-hourly` | — | explicitDeny | explicitDeny |
| R1 | run | `ecs:RunTask` | `ecs:us-east-1:task-definition/pdr-smoke-pipeline:1` | ecs:cluster=ecs cluster/pdr-smoke | allowed | allowed |
| R2 | run | `ecs:RunTask` | `ecs:us-east-1:task-definition/pdr-smoke-pipeline:1` | ecs:cluster=ecs cluster/other | implicitDeny | implicitDeny |
| R3 | run | `s3:PutObject` | `s3:::pdr-tfstate-sim/registry/deployments.json` | — | explicitDeny | explicitDeny |
| A1 | audit | `s3:PutObject` | `s3:::pdr-tfstate-sim/registry/deployments.json` | — | explicitDeny | explicitDeny |
| A2 | audit | `ec2:CreateTags` | `ec2:us-east-1:vpc/vpc-0sim` | ec2:CreateAction=CreateVpc | explicitDeny | explicitDeny |
| P1 | publish | `ecr:PutImage` | `ecr:us-east-1:repository/pdr-images/pipeline` | PrincipalArn=iam role/pdr/pdr-github-publish | allowed | allowed |
| P2 | publish | `ecr:PutImage` | `ecr:us-east-1:repository/other` | PrincipalArn=iam role/pdr/pdr-github-publish | implicitDeny | implicitDeny |
| P3 | publish | `ecr:PutLifecyclePolicy` | `ecr:us-east-1:repository/pdr-images/pipeline` | PrincipalArn=iam role/pdr/pdr-github-publish | explicitDeny | explicitDeny |
| P4 | publish | `ecr:DeleteRepository` | `ecr:us-east-1:repository/pdr-images/pipeline` | PrincipalArn=iam role/pdr/pdr-github-publish | explicitDeny | explicitDeny |
| P5 | publish | `ecr:PutImage` | `ecr:us-east-1:repository/pdr-pipeline` | PrincipalArn=iam role/pdr/pdr-github-publish | implicitDeny (old repository name) | implicitDeny |
| P6 | deploy | `ecr:PutImage` | `ecr:us-east-1:repository/pdr-images/pipeline` | PrincipalArn=iam role/pdr/pdr-github-deploy | explicitDeny | explicitDeny |
| P7 | cleanup | `ecr:BatchDeleteImage` | `ecr:us-east-1:repository/pdr-images/pipeline` | PrincipalArn=iam role/pdr/pdr-github-cleanup | explicitDeny | explicitDeny |
| W1 | watchdog | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed | allowed |
| W2 | watchdog | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=x | implicitDeny | implicitDeny |
| W3 | watchdog | `rds:DeleteDBInstance` | `rds:us-west-2:db:pdr-smoke-db` | RequestedRegion=us-west-2, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | implicitDeny | implicitDeny |
| W4 | watchdog | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness | implicitDeny | implicitDeny |
| W5 | watchdog | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:lifecycle=permanent, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| W6 | watchdog | `ec2:DeleteVpc` | `ec2:us-east-1:vpc/vpc-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | implicitDeny | implicitDeny |
| W7 | watchdog | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | explicitDeny | explicitDeny |
| W7b | watchdog | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | if-match="etag-sim" | allowed | allowed |
| W8 | watchdog | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | explicitDeny | explicitDeny |
| W9 | watchdog | `s3:PutObject` | `s3:::pdr-tfstate-sim/registry/deployments.json` | — | implicitDeny | implicitDeny |
| W10 | watchdog | `cloudwatch:PutMetricData` | `*` | cloudwatch:namespace=Other | implicitDeny | implicitDeny |
| W11 | watchdog | `states:ListExecutions` | `states:us-east-1:stateMachine:pdr-smoke` | pdr:project=payer-data-readiness | allowed | allowed |
| W11b | watchdog | `states:ListExecutions` | `states:us-east-1:stateMachine:pdr-smoke` | — | implicitDeny | implicitDeny |
| W11c | watchdog | `states:ListExecutions` | `states:us-east-1:stateMachine:other` | pdr:project=payer-data-readiness | implicitDeny | implicitDeny |
| W12 | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | ec2:Vpc=(the default VPC), pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | **allowed** |
| W13 | watchdog | `states:ListStateMachines` | `*` | — | allowed | allowed |
| W14 | watchdog | `states:StopExecution` | `states:us-east-1:execution:pdr-smoke:x` | — | implicitDeny | implicitDeny |
| B1 | admin+bucket | `s3:PutObject` | `s3:::pdr-tfstate-<redacted>/leases/smoke.json` | SecureTransport=true | explicitDeny | explicitDeny |
| B2 | admin+bucket | `s3:PutObject` | `s3:::pdr-tfstate-<redacted>/leases/smoke.json` | SecureTransport=true, if-none-match=* | allowed | allowed |
| B3 | admin+bucket | `s3:PutObject` | `s3:::pdr-tfstate-<redacted>/leases/smoke.json` | SecureTransport=true, if-none-match="etag-sim" | explicitDeny | explicitDeny |
| B4 | admin+bucket | `s3:PutObject` | `s3:::pdr-tfstate-<redacted>/leases/smoke.json` | SecureTransport=true, if-match="etag-sim" | allowed | allowed |
| B5 | admin+bucket | `s3:PutObject` | `s3:::pdr-tfstate-<redacted>/leases/smoke.json` | SecureTransport=true, if-match=* | explicitDeny | explicitDeny |
| B6 | admin+bucket | `s3:DeleteObject` | `s3:::pdr-tfstate-<redacted>/leases/smoke.json` | SecureTransport=true | explicitDeny | explicitDeny |
| B7 | admin+bucket | `s3:DeleteObjectVersion` | `s3:::pdr-tfstate-<redacted>/leases/smoke.json` | SecureTransport=true | explicitDeny | explicitDeny |
| B8 | admin+bucket | `s3:PutObject` | `s3:::pdr-tfstate-<redacted>/leases/smoke.json` | SecureTransport=false, if-match="etag-sim" | explicitDeny | explicitDeny |
| S1 | session-plan | `ec2:DescribeVpcs` | `*` | — | allowed | allowed |
| S2 | session-plan | `ec2:DeleteVpc` | `ec2:us-east-1:vpc/vpc-0sim` | — | implicitDeny | implicitDeny |
| S3 | session-plan | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | implicitDeny | implicitDeny |
| S4 | session-verify | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | allowed | allowed |
| S5 | session-verify | `s3:PutObject` | `s3:::pdr-tfstate-sim/registry/deployments.json` | — | allowed | allowed |
| S6 | session-verify | `s3:PutObject` | `s3:::pdr-tfstate-sim/campaigns/smoke/terraform.tfstate` | — | implicitDeny | implicitDeny |
| S7 | session-verify | `ec2:DeleteVpc` | `ec2:us-east-1:vpc/vpc-0sim` | — | implicitDeny | implicitDeny |
| S8 | session-verify | `ec2:RunInstances` | `ec2:us-east-1:instance/*` | — | implicitDeny | implicitDeny |
| S9 | session-verify | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | — | implicitDeny | implicitDeny |
