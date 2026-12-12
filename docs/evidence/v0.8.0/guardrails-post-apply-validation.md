# Guardrails after the apply: plan without changes, level M, and the A1 and F-12 protocols

Recorded 2026-12-12. Authorized by the owner after #37: steps 1 (plan after the apply) and 2
(level M simulation) of the [apply record](guardrails-apply-e5183ae.md), section 7, and the
preparation (not the execution) of A1 and of the F-12 dry run. **No apply, no IAM or bucket
policy change, no write to the bucket, no dry run.** Sanitized facts only.

**What level M shows, and what it does not.** It evaluates the policies **as deployed** (the
roles' attached and inline policies, the live bucket policy) for the requests the operator
describes. It does not show that a role exercised a permission, that S3 enforces conditional
writes, or what a real request carries: that is A1, A2, the F-12 dry run and C1.

## 1. Synchronization and local protection (measured)

| Check | Result |
|---|---|
| `main` | `d9ddf3f` (merge of #37); CI green on every job; no open pull request; no stash; the other worktrees hold only untracked caches (`.build`, `.upstream`) |
| Plan inputs | `infra/terraform` and `lifecycle` unchanged since `e5183ae`; the working directory equals `git archive d9ddf3f` |
| Evidence folder | `~/.pdr`, its `work` folder and the evidence folder: mode `700` (set during the apply phase; they were `755`, listable by other local users, though every plan, log and JSON file was already `600`). The backend configuration file (it names the state bucket) was `644`; set to `600` now. Scratch outputs are sanitized and inside a `700` folder |
| Repository | no plan, state, key or credential file tracked; neither the account ID nor the state bucket appears in any tracked file |
| Historical artefacts | SHA-256 of 13 kept files (the `6334336`, `0b7ca07` and `e5183ae` plans and JSON, the lifecycle file lists, the sanitized plan log, both M-pre results, both apply logs) equal to their records |

**Impact of the permission fix.** Before it, any local account on the machine could list and
read the evidence folders that were not `600` (source copies and folder names; the raw plans,
logs and JSON were already `600`, and the raw plan JSON holds identifiers but no secret). The
machine is a single-user workstation; no access by another account is known. Nothing was
deleted.

## 2. Plan after the apply (measured)

Pre-checks: identity (the account of the state), SSO session valid, us-east-1, Terraform 1.17.3
with `aws` 6.75.0 and `archive` 2.8.1, the existing backend, state written by the apply (11:25:18Z),
no lock, no lease or campaign state, no ECS cluster, the watchdog `DISABLED` and in dry-run.

Run 2026-12-12 12:15:18Z to 12:15:30Z (12 s), `terraform plan -detailed-exitcode` with the
apply's variables: **exit code 0, `No changes. Your infrastructure matches the configuration.`**
44 resource instances, all no-op. The state object was not rewritten.

**Drift (9 entries, investigated):** all read-only mirrors of what the apply itself changed:
`inline_policy` and `managed_policy_arns` of the five GitHub roles and the watchdog role,
`attachment_count` (0 to 5) and `tags` (null to empty) of the two new managed policies, and the
bucket's legacy `policy` attribute. Each live value was compared with the applied document:
**identical** for the six inline policies and the bucket policy; both managed policies attached to
each GitHub role. No change was proposed; nothing was corrected.

| File (outside the repository) | SHA-256 |
|---|---|
| plan binary | `e66db4a42dfb0a265ee53ca4c51e79f334efd482861c1b1f611a49f9e9f2ae41` |
| plan JSON | `cbfa95c6c4e2b58ccef2b1c5b882572cbd6dda45ef979f18f77e3d7c154b7f41` |
| Lambda archive rebuilt by the plan (equal to the deployed one) | `5635071cb63012ca3c2387780883764a4c60ae4d0c249752561d74a4ecd3d928` |

## 3. Level M simulation (measured)

Run 2026-12-12 12:23:05Z to 12:24:38Z (93 s), after `main` CI passed on `d9ddf3f`.

| Principal | Method | Scenarios |
|---|---|---|
| deploy, cleanup, run, audit, publish, watchdog | `simulate-principal-policy` on the **deployed role** (its attached managed policies and inline policy as IAM holds them) | 153 |
| bucket scenarios B1 to B8 | `simulate-principal-policy` on the operator's administrator role with the **live bucket policy** (checked equal to the applied one) | 8 |
| supplementary W4, per role (BX, M only) | the deployed role with the live bucket policy | 16 |
| session policies S1 to S9 | `simulate-custom-policy` on the cleanup template's policies, as in the M-pre: they are not deployed resources, and the simulator adds rather than intersects them | 9 |

**Result: the 170 scenarios of the M-pre give the same decision at level M, every one.**
166 match their expectation; **V72 to V75 differ, exactly as in the M-pre.** No expectation was
changed. The 16 supplementary W4 scenarios match.

### V72 to V75

The deployed cleanup and watchdog roles are **allowed** `DeleteNatGateway` and
`DeleteVpcEndpoints` on a resource with legitimate tags in the default VPC, as the M-pre showed.
Not a new divergence and not weaker than the M-pre; the limitation is now confirmed on the
deployed policies. **D-83 covered the apply only. It does not extend to C1**: the real F-12
validation (section 6) remains required before C1 is authorized.

### W4 at level M

| Property | Shown by the simulator | Depends on |
|---|---|---|
| conditional create (`If-None-Match: *`) and renewal (`If-Match: <ETag>`) allowed | yes (B2, B4; D20b, D20c, C11b, W7b) | identity policies and bucket policy |
| unconditional `PutObject` refused | yes, for the administrator (B1) and every deployed role (BX: the bucket policy and the role's own policy both match) | both layers |
| `If-Match: *` refused | yes (B5; BX: **only the bucket policy** matches for deploy, cleanup, run and the watchdog) | the bucket policy |
| `If-None-Match` other than `*` refused | yes (B3) | the bucket policy |
| lease deletion and version deletion refused | yes (B6, B7; BX for every role) | both layers |
| plain HTTP refused | yes (B8) | the bucket policy |
| **S3 actually rejecting a write whose ETag is stale (412), concurrency (409/412), versions kept** | **no** | S3 behaviour: **A1** |
| what a real SDK sends as `s3:if-match` / `s3:if-none-match` | no (the operator supplies the keys) | **A1** |

Limits that hold for every row: the operator supplies the context keys; session policies are not
intersected with the role (A2); service-side calls and SCPs are not simulated; the boundary
applies only where attached. **Deployed policies are not exercised authorization**: none of these
roles has yet made a request.

## 4. Consolidated matrix, M-pre against M

"Expected" is the original expectation. "Real validation" names the step that can show what the
simulator cannot. Rows BX are level M only.

| ID | Role | Action | Expected | M-pre | M | Divergence | Limitation | Security impact | Real validation |
|---|---|---|---|---|---|---|---|---|---|
| D1 | deploy | `ec2:CreateVpc` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| D2 | deploy | `ec2:CreateVpc` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D3 | deploy | `ec2:CreateTags` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| D4 | deploy | `ec2:CreateTags` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D5 | deploy | `ec2:CreateTags` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D6 | deploy | `ec2:DeleteTags` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D7 | deploy | `ec2:DeleteSubnet` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| D8 | deploy | `ec2:DeleteSubnet` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D9 | deploy | `ec2:DeleteSubnet` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D10 | deploy | `ec2:DeleteSubnet` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D11 | deploy | `ec2:CreateSubnet` | allowed | allowed | allowed | — | one resource per call | covered by D11b | C1 |
| D11b | deploy | `ec2:CreateSubnet` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D12 | deploy | `ec2:DeleteVpc` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D13 | deploy | `iam:CreateRole` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| D14 | deploy | `iam:CreateRole` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D15 | deploy | `iam:CreateRole` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D16 | deploy | `iam:CreateUser` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D17 | deploy | `s3:PutBucketPolicy` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D18 | deploy | `s3:DeleteObject` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D19 | deploy | `s3:DeleteObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 semantics not simulated | none | A1 |
| D20 | deploy | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 semantics not simulated | none | A1 |
| D20b | deploy | `s3:PutObject` | allowed | allowed | allowed | — | S3 semantics not simulated | none | A1 |
| D20c | deploy | `s3:PutObject` | allowed | allowed | allowed | — | S3 semantics not simulated | none | A1 |
| D21 | deploy | `lambda:UpdateFunctionCode` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D22 | deploy | `budgets:ModifyBudget` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D23 | deploy | `sns:SetTopicAttributes` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| D24 | deploy | `iam:PassRole` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C1 | cleanup | `rds:DeleteDBInstance` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| C2 | cleanup | `rds:DeleteDBInstance` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C3 | cleanup | `rds:DeleteDBInstance` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C4 | cleanup | `rds:DeleteDBInstance` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C5 | cleanup | `rds:DeleteDBInstance` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C6 | cleanup | `s3:DeleteBucket` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C7 | cleanup | `s3:DeleteBucket` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| C8 | cleanup | `s3:DeleteObject` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| C9 | cleanup | `s3:DeleteObject` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C10 | cleanup | `s3:DeleteObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 semantics not simulated | none | A1 |
| C11 | cleanup | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 semantics not simulated | none | A1 |
| C11b | cleanup | `s3:PutObject` | allowed | allowed | allowed | — | S3 semantics not simulated | none | A1 |
| C12 | cleanup | `ecs:DeregisterTaskDefinition` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| C13 | cleanup | `ecs:DeregisterTaskDefinition` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C14 | cleanup | `ec2:CreateTags` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C15 | cleanup | `rds:RemoveTagsFromResource` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C16 | cleanup | `ecs:StopTask` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| C17 | cleanup | `ecs:StopTask` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C18 | cleanup | `iam:DeleteRole` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| C19 | cleanup | `iam:DeleteRole` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C20 | cleanup | `ec2:DeleteSecurityGroup` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| C21 | cleanup | `scheduler:DeleteSchedule` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| R1 | run | `ecs:RunTask` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| R2 | run | `ecs:RunTask` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| R3 | run | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| A1 | audit | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| A2 | audit | `ec2:CreateTags` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| P1 | publish | `ecr:PutImage` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| P2 | publish | `ecr:PutImage` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| P3 | publish | `ecr:PutLifecyclePolicy` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| P4 | publish | `ecr:DeleteRepository` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| P5 | publish | `ecr:PutImage` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| P6 | deploy | `ecr:PutImage` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| P7 | cleanup | `ecr:BatchDeleteImage` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W1 | watchdog | `rds:DeleteDBInstance` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| W2 | watchdog | `rds:DeleteDBInstance` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W3 | watchdog | `rds:DeleteDBInstance` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W4 | watchdog | `rds:DeleteDBInstance` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W5 | watchdog | `rds:DeleteDBInstance` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W6 | watchdog | `ec2:DeleteVpc` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W7 | watchdog | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 semantics not simulated | none | A1 |
| W7b | watchdog | `s3:PutObject` | allowed | allowed | allowed | — | S3 semantics not simulated | none | A1 |
| W8 | watchdog | `s3:DeleteObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 semantics not simulated | none | A1 |
| W9 | watchdog | `s3:PutObject` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W10 | watchdog | `cloudwatch:PutMetricData` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W11 | watchdog | `states:ListExecutions` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| W11b | watchdog | `states:ListExecutions` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W11c | watchdog | `states:ListExecutions` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| W12 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | denied by F-12 tags, not by the default VPC | see V72–V75 | F-12 dry run |
| W13 | watchdog | `states:ListStateMachines` | allowed | allowed | allowed | — | operator-supplied context | none | C1 (CloudTrail) |
| W14 | watchdog | `states:StopExecution` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied context | none | C1 (CloudTrail) |
| F1 | cleanup | `ec2:DeleteNatGateway` | allowed | allowed | allowed | — | operator-supplied tags | none | F-12 dry run |
| F2 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F3 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F4 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F5 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F6 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F7 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F8 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F9 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F10 | cleanup | `ec2:DeleteNatGateway` | allowed | allowed | allowed | — | IAM cannot tell deployments apart | by design: the code keeps it | code tests done; real test with F-12 |
| F11 | cleanup | `ec2:DeleteVpcEndpoints` | allowed | allowed | allowed | — | operator-supplied tags | none | F-12 dry run |
| F12 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F13 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F14 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F15 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F16 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F17 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F18 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F19 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F20 | cleanup | `ec2:DeleteVpcEndpoints` | allowed | allowed | allowed | — | IAM cannot tell deployments apart | by design: the code keeps it | code tests done; real test with F-12 |
| F21 | deploy | `ec2:DeleteNatGateway` | allowed | allowed | allowed | — | operator-supplied tags | none | F-12 dry run |
| F22 | deploy | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F23 | deploy | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F24 | deploy | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F25 | deploy | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F26 | deploy | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F27 | deploy | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F28 | deploy | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F29 | deploy | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F30 | deploy | `ec2:DeleteNatGateway` | allowed | allowed | allowed | — | IAM cannot tell deployments apart | by design: the code keeps it | code tests done; real test with F-12 |
| F31 | deploy | `ec2:DeleteVpcEndpoints` | allowed | allowed | allowed | — | operator-supplied tags | none | F-12 dry run |
| F32 | deploy | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F33 | deploy | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F34 | deploy | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F35 | deploy | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F36 | deploy | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F37 | deploy | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F38 | deploy | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F39 | deploy | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F40 | deploy | `ec2:DeleteVpcEndpoints` | allowed | allowed | allowed | — | IAM cannot tell deployments apart | by design: the code keeps it | code tests done; real test with F-12 |
| F41 | watchdog | `ec2:DeleteNatGateway` | allowed | allowed | allowed | — | operator-supplied tags | none | F-12 dry run |
| F42 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F43 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F44 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F45 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F46 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F47 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F48 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F49 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F50 | watchdog | `ec2:DeleteNatGateway` | allowed | allowed | allowed | — | IAM cannot tell deployments apart | by design: the code keeps it | code tests done; real test with F-12 |
| F51 | watchdog | `ec2:DeleteVpcEndpoints` | allowed | allowed | allowed | — | operator-supplied tags | none | F-12 dry run |
| F52 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F53 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F54 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F55 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F56 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F57 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F58 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F59 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F60 | watchdog | `ec2:DeleteVpcEndpoints` | allowed | allowed | allowed | — | IAM cannot tell deployments apart | by design: the code keeps it | code tests done; real test with F-12 |
| F61 | run | `ec2:DeleteNatGateway` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F62 | audit | `ec2:DeleteNatGateway` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F63 | publish | `ec2:DeleteNatGateway` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F64 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F65 | watchdog | `ec2:DeleteNatGateway` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F66 | deploy | `ec2:CreateTags` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F67 | deploy | `ec2:CreateTags` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F68 | cleanup | `ec2:DeleteTags` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F69 | cleanup | `ec2:CreateTags` | explicitDeny | explicitDeny | explicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F70 | watchdog | `ec2:CreateTags` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied tags | none | F-12 dry run |
| F71 | watchdog | `ec2:DeleteTags` | implicitDeny | implicitDeny | implicitDeny | — | operator-supplied tags | none | F-12 dry run |
| V72 | cleanup | `ec2:DeleteNatGateway` | explicitDeny | allowed | allowed | **differs from expected** | no `ec2:Vpc` key for the action | weaker than designed: IAM allows; the code keeps it (D-83, apply only) | F-12 dry run + controlled real test; required before C1 |
| V73 | cleanup | `ec2:DeleteVpcEndpoints` | explicitDeny | allowed | allowed | **differs from expected** | no `ec2:Vpc` key for the action | weaker than designed: IAM allows; the code keeps it (D-83, apply only) | F-12 dry run + controlled real test; required before C1 |
| V74 | watchdog | `ec2:DeleteNatGateway` | explicitDeny | allowed | allowed | **differs from expected** | no `ec2:Vpc` key for the action | weaker than designed: IAM allows; the code keeps it (D-83, apply only) | F-12 dry run + controlled real test; required before C1 |
| V75 | watchdog | `ec2:DeleteVpcEndpoints` | explicitDeny | allowed | allowed | **differs from expected** | no `ec2:Vpc` key for the action | weaker than designed: IAM allows; the code keeps it (D-83, apply only) | F-12 dry run + controlled real test; required before C1 |
| B1 | admin+bucket | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| B2 | admin+bucket | `s3:PutObject` | allowed | allowed | allowed | — | S3 conditional-write semantics not simulated | none | A1 |
| B3 | admin+bucket | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| B4 | admin+bucket | `s3:PutObject` | allowed | allowed | allowed | — | S3 conditional-write semantics not simulated | none | A1 |
| B5 | admin+bucket | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| B6 | admin+bucket | `s3:DeleteObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| B7 | admin+bucket | `s3:DeleteObjectVersion` | explicitDeny | explicitDeny | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| B8 | admin+bucket | `s3:PutObject` | explicitDeny | explicitDeny | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| S1 | session-plan | `ec2:DescribeVpcs` | allowed | allowed | allowed | — | template policy simulated alone; not intersected with the role | none | A2 |
| S2 | session-plan | `ec2:DeleteVpc` | implicitDeny | implicitDeny | implicitDeny | — | template policy simulated alone; not intersected with the role | none | A2 |
| S3 | session-plan | `s3:PutObject` | implicitDeny | implicitDeny | implicitDeny | — | template policy simulated alone; not intersected with the role | none | A2 |
| S4 | session-verify | `s3:PutObject` | allowed | allowed | allowed | — | template policy simulated alone; not intersected with the role | none | A2 |
| S5 | session-verify | `s3:PutObject` | allowed | allowed | allowed | — | template policy simulated alone; not intersected with the role | none | A2 |
| S6 | session-verify | `s3:PutObject` | implicitDeny | implicitDeny | implicitDeny | — | template policy simulated alone; not intersected with the role | none | A2 |
| S7 | session-verify | `ec2:DeleteVpc` | implicitDeny | implicitDeny | implicitDeny | — | template policy simulated alone; not intersected with the role | none | A2 |
| S8 | session-verify | `ec2:RunInstances` | implicitDeny | implicitDeny | implicitDeny | — | template policy simulated alone; not intersected with the role | none | A2 |
| S9 | session-verify | `rds:DeleteDBInstance` | implicitDeny | implicitDeny | implicitDeny | — | template policy simulated alone; not intersected with the role | none | A2 |
| BX-deploy-PutObject-plain | deploy+bucket | `s3:PutObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-deploy-PutObject-ifmatch* | deploy+bucket | `s3:PutObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-deploy-DeleteObject-plain | deploy+bucket | `s3:DeleteObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-deploy-DeleteObjectVersion-plain | deploy+bucket | `s3:DeleteObjectVersion` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-cleanup-PutObject-plain | cleanup+bucket | `s3:PutObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-cleanup-PutObject-ifmatch* | cleanup+bucket | `s3:PutObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-cleanup-DeleteObject-plain | cleanup+bucket | `s3:DeleteObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-cleanup-DeleteObjectVersion-plain | cleanup+bucket | `s3:DeleteObjectVersion` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-run-PutObject-plain | run+bucket | `s3:PutObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-run-PutObject-ifmatch* | run+bucket | `s3:PutObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-run-DeleteObject-plain | run+bucket | `s3:DeleteObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-run-DeleteObjectVersion-plain | run+bucket | `s3:DeleteObjectVersion` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-watchdog-PutObject-plain | watchdog+bucket | `s3:PutObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-watchdog-PutObject-ifmatch* | watchdog+bucket | `s3:PutObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-watchdog-DeleteObject-plain | watchdog+bucket | `s3:DeleteObject` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |
| BX-watchdog-DeleteObjectVersion-plain | watchdog+bucket | `s3:DeleteObjectVersion` | explicitDeny | (M only) | explicitDeny | — | S3 conditional-write semantics not simulated | none | A1 |

## 5. A1 protocol (prepared, not executed; needs its own authorization)

**Goal.** Show on the real bucket that S3 enforces the lease protocol and that the W4 bucket
policy refuses what it should, including for an administrator.

**Identities.**
- *A1a, now possible:* the operator's administrator SSO session, through a short script that
  uses the project's lease code (`pdr_lifecycle.lease`) and raw `put_object` calls. It shows the
  bucket policy (it binds every principal) and S3's conditional semantics.
- *A1b, later:* the GitHub roles.
  - **Correction, 2026-12-12:** this item first named the environments `aws-deploy`,
    `aws-cleanup` and `aws-run`, and said a separate `workflow_dispatch` job could run in each.
    Both were wrong.
  - Each trust accepts one environment: `aws-campaign`, `aws-campaign-cleanup`,
    `aws-campaign-run`, `aws-audit` or `aws-publish`. It also accepts only the workflow files it
    names on `main`: `campaign.yml`, plus `cleanup.yml` for cleanup, `reconcile.yml` for audit and
    `publish.yml` for publish.
  - A workflow file with any other name would be refused by STS. The owner chose option B
    (D-85): A1b runs from a validation-only file named `campaign.yml`
    ([A1b, option B](a1b-option-b.md)).

**Resources and isolation.** The state bucket only; keys
`leases/a1-validation-20261212-<token>.json` and, for concurrency,
`leases/a1-validation-20261212-<token>-race.json`. The key is not a deployment ID of any profile
(`<profile>-<MMDDHHMM>-<token>`) and is not in the deployment registry. The code computes a lease
key from a deployment ID only (`leases/<id>.json`): the watchdog and the cleanup from registry
entries, the campaign from the ID it creates; only the break-glass wrapper takes an ID from the
operator, and it is not used during A1. Pre-check: no
`leases/` object other than these; the watchdog stays `DISABLED`.

**Steps (each records the HTTP status, the ETag and the version ID):**
1. acquire with `If-None-Match: *` → 200;
2. acquire again with `If-None-Match: *` → 412 (exists);
3. renew with `If-Match: <ETag of step 1>` → 200;
4. write with the stale ETag of step 1 → 412;
5. write without a condition → 403 (bucket policy);
6. write with `If-Match: *` → 403;
7. write with `If-None-Match: "<etag>"` → 403;
8. concurrency: two writers renew from the same ETag at once (threads) → exactly one 200, the
   other 412 or 409; repeated 10 times on the `-race` key;
9. logical release: conditional overwrite with `status = released` → 200; `lease.py` then reads it
   as released;
10. `DeleteObject` on the key → 403; `DeleteObjectVersion` on an older version → 403;
11. plain HTTP request → 403 (or refused by the client; recorded as such);
12. read-back: `ListObjectVersions` shows every version written.

**Evidence.** A JSON log per step (status, error code, ETag, version ID, timestamps), sanitized;
CloudTrail data events are not enabled, so S3's responses are the evidence.

**Cost (estimate).** About 40 PUT and 20 GET/LIST requests: under USD 0.001 at list price; storage
of a few kilobytes. Not "zero": to be reconciled with the bill.

**Risks.** A mistake in the key would touch a real lease: none exists, and the script refuses any
key that does not start with `leases/a1-validation-`. A write that S3 accepted when it should not
(a failed acceptance criterion) leaves an extra version: recorded, not removed.

**Acceptance.** Every step returns the expected status; no `DeleteObject` or
`DeleteObjectVersion` succeeds; the bucket policy is unchanged before and after (hash). Any
unexpected 200 is a failure and stops the protocol.

**The test objects afterwards.** W4 denies their deletion to every principal, the operator
included, and the bucket policy will not be weakened to remove them. The current versions stay,
in `released` state, as evidence (a few kilobytes). Their **noncurrent versions expire after 30
days** through the bucket's existing lifecycle rule (`old-state-versions`), which S3 applies
itself and the bucket policy does not block. A future retirement of the current versions would
need a separate, authorized change (for example a lifecycle rule scoped to
`leases/a1-validation-`); none is proposed now.

**Finding for the record.** "Protection of versions" holds against principals only: the lifecycle
rule removes noncurrent lease versions after 30 days. The lease protocol does not depend on old
versions (the history is inside the object), so this is not a weakness of W4, but it bounds what
A1 step 12 can show later.

## 6. F-12 validation protocol (reviewed, not executed)

**What supports a dry run.** `ec2:DeleteNatGateway`, `ec2:DeleteVpcEndpoints`, `ec2:CreateTags`
and `ec2:DeleteTags` accept `DryRun`: EC2 evaluates authorization and returns
`DryRunOperation` (would succeed) or `UnauthorizedOperation`, without acting. S3 and IAM calls
have no dry run (hence A1).

**Setup (needs authorization: it creates resources and a temporary role).** A disposable VPC
`pdr-f12-<date>` (non-default), two S3 gateway endpoints (no charge) and, only if needed, one
private NAT gateway for minutes; tags varied per case (legitimate; project missing or wrong;
deployment ID missing or malformed; `Name` missing or foreign; `permanent`; another deployment).
A temporary role with **the deployed policies attached** (the network guardrails and the
watchdog's document), assumable by the operator for the test only, then deleted. **No resource of
the default VPC is ever a target**, not even of a dry run.

| Level | What it shows | Status |
|---|---|---|
| Simulated IAM decision | the policy logic for supplied tags | done (M-pre, M) |
| Dry run | IAM's real decision for a real resource and its real tags (`DryRunOperation` against `UnauthorizedOperation`) | proposed |
| Code checks | the cleanup and watchdog refuse a resource outside the deployment's known, non-default VPC or without the registry's name; fail closed | offline tests and mutations done; on AWS: a dry-run invocation of the code path against the disposable VPC |
| Controlled real operation | the deletion itself, by the code path, of a disposable endpoint in the disposable VPC | proposed, separate authorization |
| Remains after the tests | IAM alone cannot protect the default VPC or another deployment for these two actions; that protection stays in the code | permanent limitation (V72 to V75) |

Cost (estimate): under USD 0.05 with one NAT gateway for minutes; zero NAT gateways if the dry
run on endpoints suffices.

## 7. Cost of this step

Estimate: `terraform plan` refresh and IAM simulation calls have no list price; the S3 reads of
the checks (a few dozen GET, HEAD and LIST requests) are under USD 0.001. **No charge appearing
immediately is not proof of a zero bill**: reconcile with the month's bill (Cost Explorer, service
breakdown, tag `pdr:project`) together with the recurring estimate of USD 0.31 a month. Budget
USD 50; the C1 allocation of USD 3 unused.
