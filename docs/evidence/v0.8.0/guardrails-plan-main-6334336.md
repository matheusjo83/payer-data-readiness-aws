# Guardrails plan from `main` at `6334336` and IAM simulation M-pre (D-80)

Recorded 2026-12-11. **Plan and simulation only.** No apply, import, `state rm`,
`force-unlock`, destroy or backend change. No policy, role or resource was changed.

The raw plan, its JSON, the extracted policies and the raw simulation results are kept outside
the repository, in a folder with owner-only permissions. The copies used for this record have the
account, every ARN, the state bucket name and the default VPC ID replaced.

**Neither the plan nor the simulation shows that the permissions work in AWS.** IAM decides
real requests only when a role makes them (R9; [validation matrix](../../20-iam-validation-matrix.md)).

## 1. Before the plan (measured)

| Check | Result |
|---|---|
| Source | `git archive 6334336` of `infra/terraform` and `lifecycle`, outside the repository. Nine files in the approved working directory differed from it (two in the guardrails module tests, the network module and the campaign root, which the guardrails root does not use, and `fake.py`, `inventory.py`). They were replaced, and `lease.py` and `cleanup.py` added. The originals are kept beside the directory. After the copy, every file matched the archive. No unmerged change was included |
| Identity | the owner's local profile, an assumed role. Its account is the one in the state (compared locally, not printed) |
| Toolchain | Terraform 1.17.3, `hashicorp/aws` 6.75.0, `hashicorp/archive` 2.8.1. The dependency lock file is identical to `main` |
| Backend | unchanged: S3, key `guardrails/terraform.tfstate`, us-east-1, encryption on, S3 lock file |
| State | one object version, written at 03:18:53Z by the migration, serial 1, 22 managed resources. No lock object present: the latest version of the lock key is a delete marker, as after the two D-78 plans |
| Lambda source | eight files packaged from `lifecycle/` (`fake.py` and `__pycache__` excluded): `__init__`, `cleanup`, `costmeter`, `inventory`, `lease`, `tags`, `teardown`, `watchdog`. The SHA-256 of each file is kept with the plan |

## 2. Plan result (measured)

Run 2026-12-11 15:40:40Z to 15:40:54Z: **`Plan: 6 to add, 7 to change, 0 to destroy`**, as the
hypothesis of [document 20, section 5](../../20-iam-validation-matrix.md).

| Action | Resource | Compared with the D-78 plan at `ab90077` |
|---|---|---|
| Add | managed policy `pdr-github-guardrails` | identical |
| Add (5) | its attachment to deploy, cleanup, run, audit and publish | identical |
| Change (5) | the inline policies of the five GitHub roles | identical |
| Change | the watchdog's inline policy (lease statement) | identical |
| Change | **`aws_lambda_function.watchdog`**: `source_code_hash` only | new |
| Unchanged (24) | the same 24 as before, including the GitHub OIDC provider, the boundary, the six roles and their trust policies, the budget, the alert topic, the state bucket and its six configuration resources, the watchdog schedule (`DISABLED`) and log group | identical |
| Replace or destroy | none | — |

**The Lambda change, attribute by attribute.**
- Changed: `source_code_hash`. It equals the SHA-256 of the archive the plan built, which holds
  the eight files above.
- `last_modified` becomes unknown, as for any code update.
- Unchanged:
  - runtime `python3.12`, handler, `arm64`, 256 MB, timeout 120 s;
  - role, ephemeral storage, logging and tracing;
  - reserved concurrency (`-1`, D-75).
- Environment: identical; only `PDR_REGISTRY_URI` is set. **No `PDR_WATCHDOG_MODE`, so the
  handler stays in dry-run.**
- Schedule: unchanged and `DISABLED`.
- Behaviour change: only through `inventory.py`, which adds VPC attributes to the inventory.
  `lease.py` and `cleanup.py` are packaged but not imported by the handler.

**Drift:** the same 13 benign entries as the D-78 plan, at the same addresses.

**Order of the IAM changes:**
- Terraform creates the managed policy and its attachments, and updates the inline policies, in
  one apply. No `depends_on` orders the attachment before the inline shrink.
- A partial apply, where the inline policies shrank but the attachment failed, would leave a
  GitHub role **without** the eight shared denies until a re-apply. Its allowances would shrink
  at the same time, so it would have fewer permissions, not more.
- No campaign runs during an apply, so the exposure is none in practice. A re-apply converges.

**Cost (estimate):**
- IAM: no charge.
- The Lambda code update: no charge; the deployment-package storage is negligible.
- The plan's own API calls: no charge.
- The guardrails stack stays at USD 0.04 a month (USD 0.05 with contingency), from
  `python cost/estimate.py`.

**Integrity** (SHA-256 of the files kept outside the repository):

| File | SHA-256 |
|---|---|
| plan binary | `4f8f281b5008350cc0387ec2f7b9fee736adac2b543d0b5046d86462eeb114e4` |
| plan JSON | `e47f6fc243ce3dab66f81d8a3eed89c72dd82463aa1ee721ebba6fdabac55730` |
| Lambda archive built by the plan | `beb0af5971297a870331fd0551506bf2e5c58e1f81df01f5766e6973f37259fd` |
| list of the eight source files with their hashes | `943ab8ae02aad695cdbf6e0a3facfd7e8f2db0a3fd764f4527632b4735157119` |
| sanitized plan log | `b197a6c53e4182bbaf4e68246e8622e75a791ee03b0f8ac143c9ce381c1b0876` |

**Validity.**
- This plan is valid only while:
  - `infra/terraform/` and the eight files of `lifecycle/pdr_lifecycle/` are unchanged on `main`;
  - the remote state is the version recorded above.
- The watchdog integration (D-79) changes `watchdog.py` and the watchdog policy (W1, W2). Once
  merged, it invalidates this plan.
- A plan made after the merges is needed before any apply that includes them.

## 3. IAM simulation M-pre (measured)

Run 2026-12-11 15:43:14Z to 15:45:00Z, AWS CLI 2.43.3, `iam simulate-custom-policy` only.

**Policies:** the planned documents from the plan JSON:
- each GitHub role: its inline policy plus `pdr-github-guardrails`;
- the watchdog: its inline policy alone, since the managed policy is not attached to it;
- the cleanup template's `plan` and `verify` session policies, each simulated alone.

**Scenario construction:**
- the deployment `smoke-20261211t0000z` and the bucket `pdr-tfstate-sim` are synthetic names;
- the account and the default VPC ARN were built inside the session from the planned policies,
  and never printed.

**Result:** 74 scenarios.
- 70 matched the expected decision.
- **4 differed. None is a weaker protection:**
  - **D2, C5, C13** (a request in us-west-2): expected an implicit deny, simulated an
    **explicit** deny. The shared `DenyOtherRegions` uses `NotAction` and denies every action
    outside us-east-1 except the global services. The expectation was wrong; the policy is
    stronger than it assumed.
  - **D11** (`ec2:CreateSubnet` on `subnet/*` with `ec2:Vpc` = the default VPC): simulated
    `allowed`, because the simulator evaluates one resource at a time. AWS also authorizes the
    VPC resource for `CreateSubnet`. With the default VPC's ARN as the resource, the simulation
    gives an **explicit deny** (`DenyDefaultVpc`). The same holds for `CreateSecurityGroup`
    (allowed on `security-group/*`, explicit deny on the default VPC's ARN), while
    `RunInstances` and `AuthorizeSecurityGroupIngress` with `ec2:Vpc` are denied directly.
    Whether `ec2:Vpc` is set on the new subnet in a real request is shown only by a real call
    (level A or C).

| Group | Scenarios | What they show |
|---|---|---|
| Region | D1, D2, C5, C13, W3 | us-east-1 allowed; other regions denied, explicitly for the GitHub roles and implicitly for the watchdog |
| Project and deployment ownership | D7–D9, C1–C3, C16–C17, R1–R2, P1–P2, W1–W2 | removals need `pdr:project` **and** `pdr:deployment-id` for the GitHub roles; names `pdr-*`; foreign clusters, repositories and tasks refused |
| Permanent resources | D10, D21–D23, C4, C21, P3 | `pdr:lifecycle = permanent`, the watchdog function and schedule, budgets, the alert topic, registry settings: explicit denies |
| Default VPC | D11 (see above), D12, C20 | explicit deny by ARN and by `ec2:Vpc` |
| State and registry | D17–D18, C6, C8–C9, R3, A1 | bucket configuration and registry deletion denied; campaign lock delete allowed, campaign state delete refused; run and audit cannot write the registry |
| Leases | D19–D20, C10–C11, W7–W8 | Get and Put allowed; delete denied explicitly for the GitHub roles and implicitly for the watchdog |
| Tag protection | D3–D6, C14–C15, A2 | `CreateTags` only with `ec2:CreateAction`; control-tag rewrite on a tagged resource and every tag removal explicitly denied |
| Identity | D13–D16, D24, C18–C19 | campaign roles only with `pdr-boundary` and under `role/pdr/pdr-<profile>-*`; users and other roles explicitly denied; `PassRole` only to the four services |
| Broad scope (F1) | C12–C13 | `ecs:DeregisterTaskDefinition` on `*`, us-east-1 only: the code's ARN, family and deployment checks are the only finer control, as documented |
| Session policies | S1–S9 | plan: reads only; verify: reads plus `PutObject` on the registry and `leases/*`, nothing else; no create, delete or campaign-state write |

**Findings for the watchdog** (W4, W5, W6, W12; these were the expected results):
1. Its removal statement requires `pdr:project` but **not** `pdr:deployment-id` (W4).
2. It is **not** covered by the managed guardrails policy. So it has no permanent-resource deny
   (W5) and no default-VPC deny (W12).
3. It still holds the twelve removals that W1 drops (W6).
4. It cannot read Step Functions until W2 (W11).

The handler's code checks the deployment and the permanent tag before acting. The policy does
not enforce them. The W1 implementation (D-79: "keep the project, deployment, region and
permanent-resource protections") adds the deployment-id condition and a permanent-resource deny
to the watchdog's own policy.

**Limits of the simulator** (they apply to every row):
- **Session policies:** they are not intersected with the role. S1 to S9 evaluate the session
  policies alone. The effective permission is the intersection, which needs level A2.
- **Resource policies:** the state bucket's policy (deny without TLS) was not included.
  `aws:SecureTransport` is not part of these scenarios.
- **Boundaries:** `pdr-boundary` applies to the roles the deploy role creates, not to these six,
  and it was not simulated.
- **Context keys:** the operator supplies them. A real request may carry different keys (for
  example `ec2:Vpc` on a new subnet), or several resources (D11).
- **Bucket tags:** S3 bucket ABAC is not simulated (gap G-c). Buckets are protected by name.
- **Service-side calls:** RDS deleting its managed secret, and forward access sessions, are not
  simulated.
- **Not covered:** conditional-write semantics (`If-Match`, `If-None-Match`) are S3 behaviour
  (level A1).
- **SCPs:** none are known for this account; the simulation does not query AWS Organizations.

Levels M after the apply, A1, A2 and C remain each under their own authorization.

## 4. Scenarios

Resources show `<account>` and `<default-vpc>` in place of the identifiers; the region
us-east-1 is omitted from the context. A bold decision differs from the expectation (section 3).

| ID | Principal | Action | Resource | Context | Expected | Simulated |
|---|---|---|---|---|---|---|
| D1 | deploy | `ec2:CreateVpc` | `ec2:us-east-1:vpc/*` | — | allowed | allowed |
| D2 | deploy | `ec2:CreateVpc` | `ec2:us-west-2:vpc/*` | RequestedRegion=us-west-2 | implicitDeny | **explicitDeny** |
| D3 | deploy | `ec2:CreateTags` | `ec2:us-east-1:vpc/*` | ec2:CreateAction=CreateVpc | allowed | allowed |
| D4 | deploy | `ec2:CreateTags` | `ec2:us-east-1:vpc/vpc-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | implicitDeny | implicitDeny |
| D5 | deploy | `ec2:CreateTags` | `ec2:us-east-1:vpc/vpc-0sim` | ec2:CreateAction=CreateVpc, TagKeys=pdr:project, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| D6 | deploy | `ec2:DeleteTags` | `ec2:us-east-1:vpc/vpc-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| D7 | deploy | `ec2:DeleteSubnet` | `ec2:us-east-1:subnet/subnet-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed | allowed |
| D8 | deploy | `ec2:DeleteSubnet` | `ec2:us-east-1:subnet/subnet-0sim` | pdr:project=other-project, pdr:deployment-id=x | implicitDeny | implicitDeny |
| D9 | deploy | `ec2:DeleteSubnet` | `ec2:us-east-1:subnet/subnet-0sim` | pdr:project=payer-data-readiness | implicitDeny | implicitDeny |
| D10 | deploy | `ec2:DeleteSubnet` | `ec2:us-east-1:subnet/subnet-0sim` | pdr:lifecycle=permanent, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| D11 | deploy | `ec2:CreateSubnet` | `ec2:us-east-1:subnet/*` | ec2:Vpc=(the default VPC) | explicitDeny | **allowed** |
| D12 | deploy | `ec2:DeleteVpc` | `ec2:us-east-1:vpc/<default-vpc>` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| D13 | deploy | `iam:CreateRole` | `iam::role/pdr/pdr-smoke-task` | iam:PermissionsBoundary=iam policy/pdr/pdr-boundary | allowed | allowed |
| D14 | deploy | `iam:CreateRole` | `iam::role/pdr/pdr-smoke-task` | — | implicitDeny | implicitDeny |
| D15 | deploy | `iam:CreateRole` | `iam::role/pdr-other` | iam:PermissionsBoundary=iam policy/pdr/pdr-boundary | explicitDeny | explicitDeny |
| D16 | deploy | `iam:CreateUser` | `iam::user/x` | — | explicitDeny | explicitDeny |
| D17 | deploy | `s3:PutBucketPolicy` | `s3:::pdr-tfstate-sim` | — | explicitDeny | explicitDeny |
| D18 | deploy | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/registry/deployments.json` | — | explicitDeny | explicitDeny |
| D19 | deploy | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | explicitDeny | explicitDeny |
| D20 | deploy | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | allowed | allowed |
| D21 | deploy | `lambda:UpdateFunctionCode` | `lambda:us-east-1:function:pdr-watchdog` | — | explicitDeny | explicitDeny |
| D22 | deploy | `budgets:ModifyBudget` | `budgets::budget/pdr` | — | explicitDeny | explicitDeny |
| D23 | deploy | `sns:SetTopicAttributes` | `sns:us-east-1:pdr-guardrails-alerts` | — | explicitDeny | explicitDeny |
| D24 | deploy | `iam:PassRole` | `iam::role/pdr/pdr-smoke-task` | iam:PassedToService=ec2.amazonaws.com | implicitDeny | implicitDeny |
| C1 | cleanup | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed | allowed |
| C2 | cleanup | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness | implicitDeny | implicitDeny |
| C3 | cleanup | `rds:DeleteDBInstance` | `rds:us-east-1:db:other-db` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | implicitDeny | implicitDeny |
| C4 | cleanup | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:lifecycle=permanent, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | explicitDeny | explicitDeny |
| C5 | cleanup | `rds:DeleteDBInstance` | `rds:us-west-2:db:pdr-smoke-db` | RequestedRegion=us-west-2, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | implicitDeny | **explicitDeny** |
| C6 | cleanup | `s3:DeleteBucket` | `s3:::pdr-tfstate-sim` | — | explicitDeny | explicitDeny |
| C7 | cleanup | `s3:DeleteBucket` | `s3:::pdr-smoke-sim-evidence` | — | allowed | allowed |
| C8 | cleanup | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/campaigns/smoke.tflock` | — | allowed | allowed |
| C9 | cleanup | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/campaigns/smoke/terraform.tfstate` | — | implicitDeny | implicitDeny |
| C10 | cleanup | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | explicitDeny | explicitDeny |
| C11 | cleanup | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | allowed | allowed |
| C12 | cleanup | `ecs:DeregisterTaskDefinition` | `*` | — | allowed | allowed |
| C13 | cleanup | `ecs:DeregisterTaskDefinition` | `*` | RequestedRegion=us-west-2 | implicitDeny | **explicitDeny** |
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
| P1 | publish | `ecr:PutImage` | `ecr:us-east-1:repository/pdr-pipeline` | — | allowed | allowed |
| P2 | publish | `ecr:PutImage` | `ecr:us-east-1:repository/other` | — | implicitDeny | implicitDeny |
| P3 | publish | `ecr:PutLifecyclePolicy` | `ecr:us-east-1:repository/pdr-pipeline` | — | explicitDeny | explicitDeny |
| W1 | watchdog | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed | allowed |
| W2 | watchdog | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=x | implicitDeny | implicitDeny |
| W3 | watchdog | `rds:DeleteDBInstance` | `rds:us-west-2:db:pdr-smoke-db` | RequestedRegion=us-west-2, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | implicitDeny | implicitDeny |
| W4 | watchdog | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:project=payer-data-readiness | allowed (no deployment-id condition) | allowed |
| W5 | watchdog | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | pdr:lifecycle=permanent, pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed (no permanent-resource deny) | allowed |
| W6 | watchdog | `ec2:DeleteVpc` | `ec2:us-east-1:vpc/vpc-0sim` | pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed (removed by W1) | allowed |
| W7 | watchdog | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | allowed | allowed |
| W8 | watchdog | `s3:DeleteObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | implicitDeny | implicitDeny |
| W9 | watchdog | `s3:PutObject` | `s3:::pdr-tfstate-sim/registry/deployments.json` | — | implicitDeny | implicitDeny |
| W10 | watchdog | `cloudwatch:PutMetricData` | `*` | cloudwatch:namespace=Other | implicitDeny | implicitDeny |
| W11 | watchdog | `states:ListExecutions` | `states:us-east-1:stateMachine:pdr-smoke` | — | implicitDeny (W2 not applied) | implicitDeny |
| W12 | watchdog | `ec2:DeleteNatGateway` | `ec2:us-east-1:natgateway/nat-0sim` | ec2:Vpc=(the default VPC), pdr:project=payer-data-readiness, pdr:deployment-id=smoke-20261211t0000z | allowed (no default-VPC deny) | allowed |
| S1 | session-plan | `ec2:DescribeVpcs` | `*` | — | allowed | allowed |
| S2 | session-plan | `ec2:DeleteVpc` | `ec2:us-east-1:vpc/vpc-0sim` | — | implicitDeny | implicitDeny |
| S3 | session-plan | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | implicitDeny | implicitDeny |
| S4 | session-verify | `s3:PutObject` | `s3:::pdr-tfstate-sim/leases/smoke.json` | — | allowed | allowed |
| S5 | session-verify | `s3:PutObject` | `s3:::pdr-tfstate-sim/registry/deployments.json` | — | allowed | allowed |
| S6 | session-verify | `s3:PutObject` | `s3:::pdr-tfstate-sim/campaigns/smoke/terraform.tfstate` | — | implicitDeny | implicitDeny |
| S7 | session-verify | `ec2:DeleteVpc` | `ec2:us-east-1:vpc/vpc-0sim` | — | implicitDeny | implicitDeny |
| S8 | session-verify | `ec2:RunInstances` | `ec2:us-east-1:instance/*` | — | implicitDeny | implicitDeny |
| S9 | session-verify | `rds:DeleteDBInstance` | `rds:us-east-1:db:pdr-smoke-db` | — | implicitDeny | implicitDeny |
