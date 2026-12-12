# GitHub OIDC trust and IAM role separation (D-73)

Status: **accepted by the owner, 2026-12-11 (D-73).** V-1 was resolved by the authorized
authentication check ([evidence](evidence/v0.8.0/v1-oidc-check.md)). The only AWS calls so far
were that check's STS calls. No Terraform plan or apply against AWS, import or IAM change was
made. AWS spend remains USD 0.00.

- Approvals: [D-73](05-approvals.md#d-73-github-oidc-trust-and-iam-role-separation).
- Decision record: [ADR 0010](adr/0010-github-oidc-trust-and-role-separation.md).
- Backlog: [v0.8.0 items](04-release-plan.md#aws-v080--c1-prerequisites-and-open-items).

## 1. Scope

On 2026-12-10 the owner set up by hand, in the experiment account:

- a GitHub OIDC provider;
- an IAM role with no policies;
- two repository variables.

This document reconciles that setup with the approved architecture: ADR 0007, D-24, D-25, D-38,
D-62 and D-72. It adds:

- an isolated authentication check (`.github/workflows/aws-oidc-check.yml`);
- one GitHub role per responsibility, each in its own trust boundary;
- fixes to the guardrail IAM module and the campaign permissions boundary;
- capped and cached Cost Explorer access;
- the plan to import the provider.

The hand-made role authorizes nothing: no C1 provisioning, C2, C3, C4 or release v0.8.0.

## 2. Observed facts

| Fact | Source | Label |
|---|---|---|
| Repository public, user-owned. Owner ID `139911423`, repository ID `1487703066` | GitHub REST `GET /users/matheusjo83` and `GET /repos/...` (`id`, `owner.id`), 2026-12-10 | measured |
| OIDC settings: `use_default: true`, `use_immutable_subject: true`, `sub_claim_prefix: repo:matheusjo83@139911423/payer-data-readiness-aws@1487703066` | GitHub REST `GET .../actions/oidc/customization/sub`, 2026-12-10 | measured. The prefix matches both IDs above |
| No deployment environment exists | GitHub REST `GET .../environments`, 2026-12-10 | measured |
| Repositories created after 2026-07-15 use `repo:OWNER@OWNER-ID/REPO@REPO-ID:...`. This repository was created on 2026-12-07 | [GitHub OIDC reference](https://docs.github.com/en/actions/reference/security/oidc) | documented |
| A job that references an environment gets `sub = <prefix>:environment:<name>`. The branch form applies "only if the job doesn't reference an environment" | same | documented. The immutable prefix with an environment is inferred (the immutable example shows only the branch form) |
| GitHub environment features on the Free plan for public repositories: required reviewers, branch policies, environment secrets and variables | [Deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments) | documented |
| "If you enable [Prevent self-review], users who initiate a deployment cannot approve the deployment job" | [Managing environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) | documented |

## 3. Divergences from the plan and resolution

| # | Manual setup | Plan | Resolution |
|---|---|---|---|
| 1 | Trust on repository and branch `main` | Subject pinned to environment `aws-campaign` | A branch subject never matches an environment job, and the name-based subject does not match the immutable format. Replace it with the JSON in section 11 (owner) |
| 2 | Role `github-payer-data-readiness-aws`, path `/` | `pdr-github-*`, path `/pdr/` | Option A: kept temporarily as the permission-less authentication role, removed afterwards (section 11.6) |
| 3 | OIDC provider by hand | Created by the guardrails root | Imported, never recreated (section 10) |
| 4 | Variable `AWS_ROLE_ARN` | `vars.PDR_DEPLOY_ROLE_ARN` | Role ARNs are **environment secrets**. A variable used as an action input is printed resolved in a public log, and the ARN contains the account ID |
| 5 | Variable `AWS_REGION` | us-east-1 fixed in code and policies | Delete it |
| 6 | — | `vars.PDR_ACCOUNT_ID` in the preflight | Secret `PDR_ACCOUNT_ID` in the environment `aws-preflight`, which no role trusts |
| 7 | No environment | `aws-campaign` with a reviewer | Section 11 |
| 8 | Budget USD 50 | 35 allocated + 15 reserve. C1 USD 3 (D-72) | Unchanged. C1 estimate with the Cost Explorer cap: USD 2.26 (section 13) |

## 4. Roles and trust boundaries

| Role (path `/pdr/` unless noted) | Trusted `sub` (environment) | Trusted `job_workflow_ref` (on `main`) | Environment reviewer |
|---|---|---|---|
| temporary authentication role (by hand, path `/`) | `aws-campaign` | `aws-oidc-check.yml` | owner |
| `pdr-github-deploy`: deploy, registry registration | `aws-campaign` | `campaign.yml` | owner |
| `pdr-github-cleanup`: destroy, sweep, deregistration (remove only) | `aws-campaign-cleanup` | `campaign.yml`, `cleanup.yml` | none |
| `pdr-github-run`: smoke, benchmark, evidence export | `aws-campaign-run` | `campaign.yml` | none |
| `pdr-github-audit`: residual audit, cost reconciliation | `aws-audit` | `campaign.yml`, `reconcile.yml` | none |
| `pdr-github-publish`: images by digest | `aws-publish` | `publish.yml` | owner |
| `pdr-watchdog` (independent) | none: Lambda service principal, own account | — | — |

Roles that share one trust policy do not isolate the workflows that use them. Three layers keep
these roles apart:

1. **Environment (`sub`), evaluated by IAM for certain.** Each Terraform-managed role has its own
   environments, and no environment is trusted by two of them (tested). Only the temporary role
   shares `aws-campaign` with the deploy role (section 5).
2. **Workflow (`job_workflow_ref`), evaluation pending V-1.** The condition fails closed: if IAM
   did not evaluate the key, or the token lacked it, `StringEquals` would deny.
3. **Repository rule.** `check_repo.py` confines every `aws-*` environment to the workflow files
   its role trusts (`AWS_ENVIRONMENTS`). Unknown `aws-*` environments are refused, and so is an
   environment used by another workflow. Changes reach `main` only through the owner.

**The reviewer stays on the actions that create.** Deploy (`aws-campaign`) and publish need the
owner's approval. Cleanup, run and audit have no reviewer: their roles cannot create anything
(cleanup) or start only work on existing campaign resources (run). They are bound to their
workflows on `main`. Cleanup no longer uses the deploy role, so credentials that can build or
run code are never available without approval.

## 5. V-1: does IAM evaluate `job_workflow_ref`?

| Statement | Source | What it settles |
|---|---|---|
| GitHub Actions tenancy claim "sub or job_workflow_ref". Required claims "`token.actions.githubusercontent.com:sub` or `token.actions.githubusercontent.com:job_workflow_ref`" | [IAM OIDC secure-by-default](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_oidc_secure-by-default.html) (verbatim) | AWS accepts the key name for GitHub's provider |
| "IAM checks the role trust policy condition to verify that the condition key `token.actions.githubusercontent.com:sub` is present" | [Create a role for OIDC](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html) (verbatim) | Every role here includes `sub` |
| GitHub table on the IAM condition-keys page: row `job_workflow_ref`, "Available in session: No" | [IAM condition keys](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_iam-condition-keys.html) | **not verified verbatim** (the fetch returned a summary) |
| "Support for custom claims for OIDC is unavailable in AWS." | [GitHub: OIDC in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) (verbatim) | GitHub lists `job_workflow_ref` among its custom claims. Contradicts the AWS rows above |
| "`job_workflow_ref`: For jobs using a reusable workflow, the ref path to the reusable workflow." | [GitHub OIDC reference](https://docs.github.com/en/actions/reference/security/oidc) (verbatim) | Presence in a non-reusable workflow's token is **not documented** |

Conclusion: the claims GitHub **issues** and the keys IAM **evaluates** cannot be reconciled from
the documentation. `sub` is both issued and evaluated. `job_workflow_ref` is named by AWS but
called unavailable by GitHub, and its presence in tokens of non-reusable workflows is not
documented. **Resolved on 2026-12-11.** Run 48700735970 assumed the temporary role under the full trust, so IAM
evaluates `job_workflow_ref` for this repository's non-reusable workflow
([evidence](evidence/v0.8.0/v1-oidc-check.md)). The binding stays, and the alternatives below are
not needed. Before the run: the policy was not weakened: the binding stays (`bind_workflow =
true`) and fails closed. The authentication check verifies it for real, since the temporary
role's trust includes the key.

Secure alternatives if V-1 fails (each one needs the owner's decision, none applied):

- **(a) Environment confinement as the workflow boundary.** `bind_workflow = false`, plus the
  repository rule of section 4 (already in place) and a dedicated environment for every workflow
  that holds a role. The check would get its own environment, for example `aws-oidc-check`, so no
  environment is shared by two roles.
- **(b) Workflow identity in `sub`.** Customize the repository's subject template with
  `include_claim_keys` (`repo`, `context`, `job_workflow_ref`), which IAM evaluates as part of
  `sub`. This affects every workflow of the repository. It also depends on the claim being
  present, so it needs the same verification.
- **(c) Reusable workflows.** Move each AWS job into a reusable workflow, where GitHub documents
  `job_workflow_ref`.

Diagnosis if the check fails: the temporary role has no permissions. So, with the owner's
approval, a second run against a `sub`-only trust on that role isolates whether `sub` (the
immutable environment form) or `job_workflow_ref` caused the denial. No permissioned role is
ever relaxed for diagnosis.

## 6. Permissions by role

All GitHub roles carry the same explicit Deny statements:

- IAM writes on anything other than campaign roles (`role/pdr/pdr-{local,smoke,standard,benchmark,ha}-*`);
- escalation (users, keys, policy versions, boundary removal, OIDC providers, `sts:AssumeRole`, Organizations, Account);
- any action on the watchdog's function, schedule and log group;
- budget, Cost Explorer settings and CloudTrail writes;
- the alert topic;
- state bucket deletion, configuration and version deletion;
- registry deletion;
- regions other than us-east-1.

Roles other than deploy and cleanup are also denied every state and registry write.

| Capability | temp | deploy | cleanup | run | audit | publish | watchdog |
|---|---|---|---|---|---|---|---|
| `sts:GetCallerIdentity` | yes, no policy needed | yes | yes | yes | yes | yes | — |
| Inventory reads | — | yes | yes | ECS, Step Functions, logs | yes, plus IAM roles | — | EC2, ELB, RDS, ECS |
| Create or change campaign VPC, RDS, ECS, S3, logs, Step Functions, schedules, Lambda, ECR repos | — | yes (us-east-1, `pdr-*`) | — | — | — | — | — |
| Delete campaign resources | — | yes | **yes (only verbs: Delete, Detach, Disassociate, Revoke, Release, Deregister, Remove)** | — | — | — | tagged hourly charges (D-62) |
| Stop tasks and executions | — | — | yes | yes | — | — | tagged tasks |
| Create campaign roles | — | only with `pdr-boundary` | — | — | — | — | — |
| `iam:PassRole` | — | campaign roles → ECS, Step Functions, Lambda, Scheduler | — | campaign roles → ECS tasks, **never `*-exec-*` (key roles)** | — | — | — |
| Campaign state `campaigns/*` | — | read, write, delete `.tflock` | read, write | denied | denied | denied | — |
| Registry | — | read, write | read, write | read | read | denied | read |
| Run work (`RunTask`, `StartExecution`) | — | — | — | yes | — | — | — |
| Input and evidence buckets | — | (all campaign buckets) | delete | read, write | — | — | — |
| Push images | — | — | — | — | — | push to `repository/pdr-*` | — |
| `ce:GetCostAndUsage` (charged) | — | — | — | — | yes, capped (section 9) | — | — |
| Secret values | never | never | never | never | never | never | never |

The cleanup policy is derived from the deploy policy by keeping only reading and removing verbs,
so the two cannot drift apart.

**Leases (A-71).** Deploy, cleanup and the watchdog may read and write `leases/*` in the state
bucket; audit may read; no role may delete a lease (`DenyRegistryDeletion`). The table above
gives the role's ceiling. In `cleanup.yml` (PRs #11 and #12, not runnable yet) each job has a
different scope ([document 19, section 12.6](19-cleanup-workflow-design.md)):

- **plan**: read only (an `inline-session-policy` with read actions alone);
- **execute**: the role's own policy, that is the authorized and controlled removals, under the
  lease and the code's cross-check;
- **verify**: resource reads plus the two operational writes it needs, `s3:PutObject` on the
  registry object and on `leases/*`. It cannot create or delete any campaign resource.

These session policies are checked statically against the stages' recorded calls; IAM has not
evaluated them. The watchdog's
lease use and two proposed changes to its policy (W1 narrowing to its six actions, W2 Step
Functions reads) are in [document 21](21-watchdog-lease-integration.md), not applied.

## 7. R3: delegation through campaign roles, and the boundary

The deploy role must create roles, Lambda functions, state machines and schedules. That makes it,
in effect, able to run code under any campaign role it defines. These are the paths and what
bounds them:

| Path | Before | Now |
|---|---|---|
| Deploy writes a campaign role's identity policy with broad actions | capped by the boundary, whose `Resource` is `*` (state, other buckets, any secret, any ECR image, the watchdog's invocation) | the boundary denies, by `NotResource`: data outside campaign buckets (state and registry reads included), secrets other than `rds!*` and `pdr-*`, images outside `repository/pdr-*`, and work (`RunTask`, `InvokeFunction`, `StartExecution`) outside campaign definitions. Passing non-campaign roles and touching the watchdog are denied |
| Deploy creates a role without the boundary, or removes or changes it | `CreateRole` only with condition `iam:PermissionsBoundary = pdr-boundary` (an absent boundary fails the condition). `DeleteRolePermissionsBoundary` denied | same. Plus: `pdr-boundary` is not a campaign role, so every IAM write to it (`CreatePolicyVersion`, `DeletePolicy`, `SetDefaultPolicyVersion`) is denied to all GitHub roles. `PutRolePermissionsBoundary` can set only the same ARN. Campaign roles have no IAM write in their boundary except `PassRole` (now restricted) |
| A campaign role escalates by passing another role (the watchdog's, a GitHub role) | boundary allowed `iam:PassRole` on `*` | the boundary denies passing anything but campaign roles; GitHub roles deny it too |
| The run role starts a key family's task with an overridden command and reads the keys from the logs | possible: `PassRole` on all campaign roles, `RunTask` with overrides, `logs:GetLogEvents` | the run role is denied passing `*-exec-*` roles. Without them a key family's task cannot start; only the states role passes them, by exact ARN (D-69) |
| A GitHub role chains into a campaign role | no `sts:AssumeRole` allowed | explicitly denied on every GitHub role |
| **Residual R3a:** deploy creates or updates a campaign role whose **trust** names an outside principal (another account, another OIDC subject) | — | IAM has no condition key on trust content, and a standalone account has no SCP. Bounded by the boundary above (campaign scope only), short-lived, and to be detected by an IAM Access Analyzer external-access check in the residual audit (backlog 0.8-08) |
| **Residual R3b:** deploy sets a campaign bucket policy that grants an outside principal | — | resource policies are not limited by the boundary. Campaign data is synthetic. Same detection (Access Analyzer covers S3 bucket policies) |

Watchdog independence: the Lambda service is its only trust. No permissions boundary applies to
it. Every GitHub role is denied writes to its role, its scheduler role, its function, schedule and
log group. Bounded campaign roles cannot invoke it.

## 8. The authentication check (`aws-oidc-check.yml`)

**Retired (0.8-03, 2026-12-11).** The check ran once (V-1, run 48700735970,
[evidence](evidence/v0.8.0/v1-oidc-check.md)). The workflow, its exception in `check_repo.py`
and the exception's mutation tests were removed in one reviewed change; `tests/test_oidc_check.py`
now refuses the exception's return. This section is kept as the record of what V-1 ran.

| Requirement | How | Enforced by |
|---|---|---|
| Manual only | `workflow_dispatch` without inputs; no other trigger | `oidc_check_findings`, 36 mutations in `tests/test_oidc_check.py` |
| Environment `aws-campaign`, `main` only | `environment:`; `if: github.ref == 'refs/heads/main'`; environment branch policy; trust on `sub` and `job_workflow_ref` | same, `environment_findings`, GitHub, IAM |
| Actions pinned by SHA, no checkout | only `aws-actions/configure-aws-credentials@dc15517b…` (v6.3.2) | same |
| 900-second credentials, one attempt | `role-duration-seconds: 900`, `retry-max-attempts: 1` | same |
| Only `aws sts get-caller-identity` explicitly | one `aws` command. No interpreter, `curl`, `gh`, `docker`, `bash -c`, `eval` or Terraform | same |
| No ARN, account ID or credentials in logs or artifacts | ARN from an environment secret (masked). `mask-aws-account-id: true`. No `echo`/`printf` of a variable, no workflow command, outputs, summary, `GITHUB_ENV`, tracing, `output-credentials` or artifacts | same |

Calls by the pinned action, read from its source at `dc15517b`:

1. GitHub's OIDC token endpoint;
2. `sts:AssumeRoleWithWebIdentity`, without session tags;
3. `sts:GetCallerIdentity`, which validates the credentials, then masks the account and ARN and
   sets them as step outputs.

The workflow's own call is the fourth. The action logs the role's unique ID (`AROA…`), which is
neither an account ID nor an ARN (R2).

## 9. Cost Explorer

`tools/lifecycle/billing.py` and `tests/test_billing.py` implement these rules:

- **Price.** USD 0.01 per paginated request on the primary billing view (list price,
  [pricing](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/), read
  2026-12-10, estimate).
- **Cap.** At most **10 requests** per campaign (USD 0.10). The request that would exceed the cap
  is refused before it is sent, and the cap holds across processes.
- **Cache.** Complete answers are cached by the hash of the request. A partial answer is never
  cached.
- **Billing lag.** No query before 24 h after the window ends. Answers before 72 h are marked
  provisional. AWS documents a refresh "at least once every 24 hours", with some data later.
- **Not a shutdown mechanism.** The cost meter, the budget alerts and the watchdog act during
  the campaign. None of them imports this module (tested).
- **Access.** Only `pdr-github-audit` may call `ce:GetCostAndUsage`, from `campaign.yml` or the
  deferred `reconcile.yml`.
- **Filter.** By the `pdr:deployment-id` cost allocation tag, which must be activated before the
  campaign. The dedicated account's total is the fallback.
- **Pending before any real query (backlog 0.8-05):**
  - add the Cost Explorer price to the price snapshot and a line to `cost/cost-model.json`;
  - activate the tag;
  - write `reconcile.yml`.

  No real query was made.

## 10. Importing the OIDC provider

`roots/guardrails/imports.tf`, variable `import_existing_oidc_provider` (default `false`). The
steps, each with the owner's approval:

1. Read-only check of the provider: URL `https://token.actions.githubusercontent.com`, client IDs
   exactly `sts.amazonaws.com`, current tags.
2. `terraform plan -var import_existing_oidc_provider=true`. Expected: `1 to import`, no replace or
   destroy. The only acceptable in-place change is the default tags. Any client ID or thumbprint
   difference stops the procedure.
3. Apply only after the plan is approved. Later plans keep the default `false`.
4. Rollback: `terraform state rm module.iam.aws_iam_openid_connect_provider.github`, which does
   not touch AWS.

Offline evidence: `tests/guard.tftest.hcl` plans the import with an overridden resource.

## 11. Manual configuration (owner)

### 11.1 Trust policy of the temporary role (replace the current one)

`${ACCOUNT_ID}` stands for the experiment account. Type it only in the AWS console, never in
the repository.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::${ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": "repo:matheusjo83@139911423/payer-data-readiness-aws@1487703066:environment:aws-campaign",
          "token.actions.githubusercontent.com:job_workflow_ref": "matheusjo83/payer-data-readiness-aws/.github/workflows/aws-oidc-check.yml@refs/heads/main"
        }
      }
    }
  ]
}
```

Keep the role without any permission policy and with a maximum session of 1 hour (the default).

### 11.2 Environment `aws-campaign` (Settings → Environments → New environment)

| Setting | Value |
|---|---|
| Name | `aws-campaign` |
| Required reviewers | on; reviewer: `matheusjo83` |
| Prevent self-review | **off** (the sole operator must be able to approve their own run) |
| Wait timer | off |
| Allow administrators to bypass configured protection rules | **off** |
| Deployment branches and tags | "Selected branches and tags", one rule: branch `main` (no tags) |
| Environment secret `PDR_OIDC_CHECK_ROLE_ARN` | the temporary role's ARN, `arn:aws:iam::${ACCOUNT_ID}:role/github-payer-data-readiness-aws` |
| Environment variables | none |

### 11.3 Secrets (names and expected values)

| Secret | Scope | Value | When |
|---|---|---|---|
| `PDR_OIDC_CHECK_ROLE_ARN` | environment `aws-campaign` | ARN of `github-payer-data-readiness-aws` | removed by the owner 2026-12-11 (11.6, step 1) |
| `PDR_DEPLOY_ROLE_ARN` | environment `aws-campaign` | output `github_role_arns.deploy` of the guardrails root | added by the owner 2026-12-11, after 11.6 ([evidence](evidence/v0.8.0/github-environments.md)) |
| `PDR_CLEANUP_ROLE_ARN` | environment `aws-campaign-cleanup` | `github_role_arns.cleanup` | added by the owner 2026-12-11 |
| `PDR_RUN_ROLE_ARN` | environment `aws-campaign-run` | `github_role_arns.run` | added by the owner 2026-12-11 |
| `PDR_AUDIT_ROLE_ARN` | environment `aws-audit` | `github_role_arns.audit` | added by the owner 2026-12-11 |
| `PDR_PUBLISH_ROLE_ARN` | environment `aws-publish` | `github_role_arns.publish` | when `publish.yml` is approved |
| `PDR_ACCOUNT_ID` | environment `aws-preflight` | the 12-digit experiment account | before `campaign.yml` is moved into place |

Other environments, all limited to branch `main`:

- `aws-campaign-cleanup`, `aws-campaign-run`, `aws-audit`, `aws-preflight`: no reviewer.
- `aws-publish`: reviewer as in 11.2.

Create them only when their secrets exist.

### 11.4 To remove

- Repository variables `AWS_ROLE_ARN` and `AWS_REGION` (Settings → Secrets and variables →
  Actions → Variables).
- No repository-level secrets for AWS.

### 11.5 Sequence

1. AWS console, IAM → Roles → `github-payer-data-readiness-aws` → Trust relationships → Edit:
   paste 11.1 with the account ID. Confirm that Permissions shows no policy and the maximum
   session is 1 hour.
2. AWS console, IAM → Identity providers → `token.actions.githubusercontent.com`: confirm the
   audience is exactly `sts.amazonaws.com`. Change nothing.
3. GitHub: delete the variables in 11.4.
4. GitHub: create `aws-campaign` as in 11.2, with the secret `PDR_OIDC_CHECK_ROLE_ARN`.
5. Keep the repository public. On the Free plan, private repositories lose required reviewers.
6. Stop. The authentication run needs its own authorization after this commit reaches `main`.

### 11.6 Retiring the temporary role (after the guardrails roles pass their checks)

1. Delete `PDR_OIDC_CHECK_ROLE_ARN`. **Done by the owner, 2026-12-11** (verified through the
   GitHub API: `aws-campaign` holds no secret).
2. Remove `aws-oidc-check.yml` and its exception in one reviewed change. **Done 2026-12-11**
   (PR #6, merged as `50d3166`).
3. Confirm the role has no policy, then delete it. **Done by the owner, 2026-12-11** (console:
   no policy, no permissions boundary; `DeleteRole` at 12:23:39 UTC; `iam:GetRole` now returns
   `NoSuchEntity`).
4. Check CloudTrail for `AssumeRoleWithWebIdentity` on it after the last approved run, and record
   the result. The last approved run, and the only one, is 48700735970 (2026-12-11, 02:46 UTC).
   **Done 2026-12-11:** one assumption, by that run, and none after it in any enabled region up
   to 12:41 UTC, past the delivery delay
   ([evidence](evidence/v0.8.0/temporary-role-retirement.md)).
5. Never delete the provider. Kept: present, client ID `sts.amazonaws.com`, no change since the
   guardrails apply (read-only check, 2026-12-11).

Add `PDR_DEPLOY_ROLE_ARN` to `aws-campaign` only after step 1. Until then the temporary role and
the deploy role would share that environment, and their separation would rest on V-1.

## 12. Credential expiry and cleanup independence

- Every OIDC job assumes its own role when it starts (`role-duration-seconds: 3600`, the role
  maximum). Export, destroy and audit therefore never depend on the benchmark's session.
- Every job except benchmark has `timeout-minutes` of 55 or less, so it ends within its session
  (tested). Destroy was 90 minutes and is now 55. A destroy that runs out of time leaves the audit
  to report residuals, the watchdog to remove hourly charges, and `cleanup.yml` to finish.
- **Mandatory before C2 (backlog 0.8-06): benchmark credentials.** The 600-minute benchmark job
  exceeds the 1-hour session. Options:
  - **(a) Recommended:** split it into jobs of 55 minutes or less (per factor and run), each with
    fresh credentials.
  - **(b)** In-job refresh: request a new OIDC token and call `AssumeRoleWithWebIdentity` before
    expiry.
  - **(c)** Raise the run role's maximum session (up to 12 h). Least preferred.
- **Emergency cleanup is never blocked by an approval:**
  - `pdr-github-cleanup` in the reviewer-free `aws-campaign-cleanup`, also from `cleanup.yml`
    (manual dispatch; implemented offline as a not-runnable template, PRs #11 and #12, backlog 0.8-04;
    moving it into place needs its own authorization);
  - the independent watchdog (Lambda, hourly, its own role);
  - the owner's local break-glass session.
- Reconciliation runs later from `reconcile.yml` with the audit role, so it needs no live campaign
  credentials.

## 13. Cost estimate (gross list prices, estimates)

| Item | Estimate | Allocation |
|---|---:|---:|
| Authentication check, one run | USD 0.00 (STS and IAM have no list price; GitHub-hosted runners free for public repositories; to be confirmed on the bill) | — |
| C1 committed estimate | USD 2.16 | — |
| C1 Cost Explorer cap (10 × USD 0.01) | USD 0.10 | — |
| **C1 updated estimate** | **USD 2.26** | **USD 3 (D-72)** |
| C1–C4 with caps | USD 29.94 | USD 35 + 15 reserve = **USD 50** |
| Guardrail stack, monthly | USD 0.05 | — |

`cost/cost-model.json` does not include the cap yet (backlog 0.8-05, before any real query).

## 14. Verification results (2026-12-10, local)

- **Unit tests, system Python:** 374 run, 102 skipped (no optional dependencies). Before this work: 367 run, 102 skipped.
- **Unit tests, scratch venv with `tools/requirements-dev.txt` pins** (duckdb, moto, boto3,
  psycopg; Python 3.14, CI uses 3.12): 374 run, **29 skipped**, all others OK.
  - 28 skipped tests are integration tests.
  - 1 is the docker-shim test that skips when a real Docker CLI is installed. This is by design,
    and CI covers it.
- **Integration tests (`PDR_INTEGRATION=1`): 28 of 28 OK** on fresh local containers. Setup:
  `postgres:16` at the pinned digest (legacy, catalog), upstream's legacy image (slot drill), and
  moto on loopback. `psql` came from the same pinned image through a wrapper, because no client
  is installed on this host. CI uses Ubuntu's client.
  - Earlier attempts failed only because of the harness, and the failures are kept in the work
    log: the wrapper called the project's docker shim, it could not see `-f` files, and a reused
    container kept state.
- **`tools/regression/lineage.py --check`:** OK.
- **`tools/terraform/check.sh`:** exit 0. `iam-guardrails` 14 of 14 runs, guardrails root 4 of 4;
  TFLint clean; Checkov 0 failed.
- **Mutation runs:** every planted regression in the IAM, boundary, cleanup, run and trust rules
  was detected.
- **`test_oidc_check`:** 36 widenings of the check refused, plus the environment-confinement
  tests. Ruff, actionlint and zizmor (auditor) report no findings.

## 15. Residual risks

- **V-1, resolved 2026-12-11.** IAM evaluates `job_workflow_ref` (section 5). The negative cases
  (another workflow, branch or environment) are enforced offline, not exercised against IAM.
- **R2.** The action logs the role unique ID (`AROA…`), which the sanitizer does not cover. It
  was observed in the public log of the V-1 run.
- **R3a, R3b.** Trust and resource policies on campaign resources can name outside principals.
  Detection via Access Analyzer is pending (0.8-08).
- **R4.** Benchmark credential expiry, mandatory before C2 (0.8-06).
- **R5.** Service-linked roles (ECS, RDS, ELB) are created or confirmed by the owner at bootstrap.
- **R6.** The state key convention `campaigns/<deployment id>.tfstate` binds the C1 controller.
- **R7.** `publish.yml`, `cleanup.yml` and `reconcile.yml` are not written. Their roles trust
  files that cannot run until approved.
- **R8.** Environment rules depend on repository settings: administrator bypass, visibility.
- **R9.** The policies have not been evaluated by IAM. C1 verifies them, then they are narrowed
  from CloudTrail.
- **F-12 (D-82, 2026-12-12).** `ec2:DeleteNatGateway` and `ec2:DeleteVpcEndpoints` have no
  `ec2:Vpc` key, so the default-VPC deny cannot reach them. A second managed policy,
  `pdr-github-network-guardrails` (attached to the five GitHub roles, restated in the watchdog's
  policy), denies both actions on any resource without the project tag, a well-formed deployment
  ID and a campaign `Name`, one statement per condition. IAM cannot tell one deployment from
  another nor see the VPC: the code checks both, fail closed. The default-VPC protection of these
  two actions is not guaranteed by the tags alone
  ([record](evidence/v0.8.0/f12-nat-endpoint-protection.md)).

## 16. Next approval gate

Done:

- the D-73 commit;
- PR #1, merged as `dbfc777`;
- the owner's manual set-up;
- the `protect-main` ruleset;
- V-1 (0.8-01, passed 2026-12-11);
- D-73 accepted;
- the guardrails root (section 10, 0.8-02): provider imported, roles, boundary, watchdog and
  budget applied, state migrated (2026-12-11,
  [evidence](evidence/v0.8.0/guardrails-apply.md));
- the temporary role retired (section 11.6, 0.8-03, 2026-12-11,
  [evidence](evidence/v0.8.0/temporary-role-retirement.md));
- environments `aws-campaign-cleanup`, `aws-campaign-run` and `aws-audit` created, and the four
  role secrets added by the owner, validated read-only (2026-12-11,
  [evidence](evidence/v0.8.0/github-environments.md)).

Next, each under separate authorization:

1. G1, G2, A-70 and A-71 (IAM part) on the guardrails roles: implemented offline (backlog 0.8-12,
   [evidence](evidence/v0.8.0/iam-g1-g2-offline.md)). The shared denies become the managed
   policy `pdr-github-guardrails`, and section 6 is superseded where the evidence differs. Next:
   a guardrails plan, then an apply, each under separate authorization.
2. `cleanup.yml` (0.8-04) and the lease protocol (A-71): offline, on a separate branch
   ([document 19](19-cleanup-workflow-design.md), D-76, D-77).
3. The watchdog in act mode (proposal), then the remaining C1 gates of D-76.
