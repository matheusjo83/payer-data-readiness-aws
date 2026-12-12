# Manual setup: GitHub environments and the campaign secrets (D-80, item 10)

> **Done by the owner, 2026-12-12:** `aws-preflight` with `PDR_ACCOUNT_ID` (section 1) and
> `PDR_STATE_BUCKET` in `aws-campaign-run` (section 2); reconciled read-only in
> [github-environments.md](github-environments.md), last section. `aws-publish` (section 3)
> still waits for its authorization.

Status: **instructions for the owner, 2026-12-11. Nothing was created:**
- no environment or secret was created automatically;
- no secret value appears here, in a log or in a chat;
- no role trusts `aws-preflight`.

## 0. What exists today

Read from the GitHub API on 2026-12-11. Names and settings only; the API never returns secret
values.

| Environment | Rules | Admin bypass | Branches | Secrets (names) |
|---|---|---|---|---|
| `aws-campaign` | required reviewers (1 user, prevent self-review off), branch policy | off | custom | `PDR_DEPLOY_ROLE_ARN` |
| `aws-campaign-run` | branch policy | off | custom | `PDR_RUN_ROLE_ARN` |
| `aws-campaign-cleanup` | branch policy | off | custom | `PDR_CLEANUP_ROLE_ARN` |
| `aws-audit` | branch policy | off | custom | `PDR_AUDIT_ROLE_ARN` |
| `aws-preflight` | does not exist | | | |
| `aws-publish` | does not exist (A-81: not authorized yet) | | | |

The repository has one collaborator, the owner.

## 1. The `aws-preflight` environment

**What it is for.** The campaign template (`infra/github/templates/campaign.yml`) runs a
`preflight` job. That job:
- reads the account ID;
- checks the release gate, the estimate, the campaign spec and the lease coverage;
- has **no AWS credentials:** no `id-token` permission, no `role-to-assume`.

The account ID is an environment secret rather than a repository variable (document 17, row 6):
- a variable is printed in the step's input listing;
- an environment confines the secret to `main` and to the jobs that name the environment.

No IAM role trusts `aws-preflight`, so the environment can never yield AWS credentials.

**Steps** (Settings → Environments → New environment):

| Step | Setting | Value and reason |
|---|---|---|
| 1 | Name | `aws-preflight`, exactly. `check_repo.py` allows it only in `campaign.yml` |
| 2 | Deployment branches and tags | "Selected branches and tags", one rule: branch `main`, no tags. The trusted workflows run only from main |
| 3 | Required reviewers | **off**. The campaign's approval gate is `aws-campaign` (deploy), which follows immediately; a reviewer here would add a second prompt to a job with no credentials |
| 4 | Prevent self-review | not applicable (no reviewer) |
| 5 | Wait timer | off. Nothing here needs a delay; the deploy gate is the control |
| 6 | Allow administrators to bypass configured protection rules | **off**, as in every `aws-*` environment, so the branch rule binds the owner too |
| 7 | Environment secret `PDR_ACCOUNT_ID` | the 12-digit experiment account ID. Type it into the form yourself; never paste it into an issue, a pull request, a commit or a chat |
| 8 | Environment variables | none |

| Aspect | Value |
|---|---|
| Role | none: the job has no OIDC permission |
| Permissions | the job's own: `contents: read` |
| Dependencies | none to create it; it takes effect only when `campaign.yml` moves into `.github/workflows/` (a separate owner decision) |
| Timing | about 5 minutes; any time before that move |

## 2. The `PDR_STATE_BUCKET` secret

| Aspect | Value |
|---|---|
| Environment | `aws-campaign-run` (it exists) |
| Exact name | `PDR_STATE_BUCKET` |
| Value | the name of the guardrails state bucket (`pdr-tfstate-` followed by a suffix Terraform generated at creation; the suffix is not derived from the account) |
| Source in AWS | the guardrails root output `state_bucket` (sensitive in Terraform). Cross-check: the only bucket of the account whose name starts with `pdr-tfstate-` |
| Who needs it | smoke and export (role `pdr-github-run`). The run role cannot list buckets (`s3:ListAllMyBuckets` is not granted), so the controller cannot find the bucket itself. Deploy, destroy and audit find it by listing |

**Why a secret and not a variable:**
- the name identifies this account's state bucket, which holds the Terraform state, the
  registry and the leases;
- S3 bucket names are global, and a published name invites probing;
- the project keeps it out of the repository and of all evidence (the guardrails plan evidence
  replaces it);
- GitHub masks secret values in logs, but prints variables in the step's input listing.

**Procedure** (owner's terminal, with the owner's own read access; the value is never displayed):

```bash
# 1. Read the value from the guardrails state (no output on screen)
name="$(terraform -chdir=infra/terraform/roots/guardrails output -raw state_bucket)"
# 2. Check it locally, still without printing it
[[ "$name" =~ ^pdr-tfstate-[a-z0-9]+$ ]] && echo "format ok" || echo "unexpected format: stop"
count="$(aws s3api list-buckets --query "length(Buckets[?starts_with(Name, 'pdr-tfstate-')])" --output text)"
[[ "$count" == 1 ]] && echo "exactly one state bucket" || echo "found $count: stop"
aws s3api head-bucket --bucket "$name" > /dev/null && echo "bucket reachable"
# 3. Store it from standard input (gh reads the value from stdin; nothing is echoed)
printf '%s' "$name" | gh secret set PDR_STATE_BUCKET --env aws-campaign-run --repo matheusjo83/payer-data-readiness-aws
unset name count
```

Run the commands in a private terminal. Do not paste their output anywhere unless it is the three
"ok" lines. Steps 1 and 2 need `terraform init` of the guardrails root with its backend, as for the
reviewed plans.

**Validation without exposing the value:**
1. `gh secret list --env aws-campaign-run --repo matheusjo83/payer-data-readiness-aws` lists
   `PDR_RUN_ROLE_ARN` and `PDR_STATE_BUCKET`, with today's update time. GitHub never returns the
   value.
2. The checks of step 2 above, made before storing the value: format, exactly one bucket, bucket
   reachable.
3. Functional validation happens at the first campaign. The smoke job reads the deployment's lease
   from that bucket. A wrong name fails closed: the lease cannot be read, so the job refuses and
   starts nothing. It cannot be validated earlier without running a workflow.

**Timing:** about 2 minutes, together with step 7 of section 1.

## 3. `aws-publish` (A-81; create only when authorized)

These are the settings for when the owner authorizes the environment. It is **not authorized
now**.

| Setting | Value |
|---|---|
| Name | `aws-publish` (allowed only in `publish.yml` by `check_repo.py`) |
| Branches | `main` only |
| Required reviewers | the owner (manual approval of every publication) |
| Prevent self-review | **off** (section 4) |
| Wait timer | off |
| Admin bypass | off |
| Secret | `PDR_PUBLISH_ROLE_ARN`, the ARN of `pdr-github-publish`, from the guardrails output `github_role_arns` (sensitive), stored with `gh secret set ... --env aws-publish` from stdin, as in section 2 |
| Role | `pdr-github-publish`, which trusts only this environment and `publish.yml` on main |

## 4. Prevent self-review in a one-person repository

The repository has one collaborator, who is both the person who starts a workflow and its only
possible reviewer. With "Prevent self-review" on:
- the owner could not approve their own run;
- every run would wait until it expired.

So it stays **off** in `aws-campaign` and `aws-publish`.

**Residual risk:** the approval is a deliberate second step by the same person, not an independent
review. The compensating controls are:
- one role per responsibility;
- the trust of each role is bound to its environment and workflow file on main;
- the shared denies;
- the controller's guards;
- the owner's written authorization for every campaign.

A second reviewer account would change this; it is not planned.

## 5. Permissions summary

| Environment | Secrets | Role trusted | Reviewer | Branches |
|---|---|---|---|---|
| `aws-preflight` | `PDR_ACCOUNT_ID` | none | none | `main` |
| `aws-campaign` | `PDR_DEPLOY_ROLE_ARN` | `pdr-github-deploy` | owner | `main` |
| `aws-campaign-run` | `PDR_RUN_ROLE_ARN`, `PDR_STATE_BUCKET` | `pdr-github-run` | none | `main` |
| `aws-campaign-cleanup` | `PDR_CLEANUP_ROLE_ARN` | `pdr-github-cleanup` | none | `main` |
| `aws-audit` | `PDR_AUDIT_ROLE_ARN` | `pdr-github-audit` | none | `main` |
| `aws-publish` (with A-81, when authorized) | `PDR_PUBLISH_ROLE_ARN` | `pdr-github-publish` | owner | `main` |

No repository-level secret or variable for AWS exists (document 17, section 11.4).

## 6. Order and dependencies

| When | Step | Who |
|---|---|---|
| Any time | `aws-preflight` with `PDR_ACCOUNT_ID` (section 1); `PDR_STATE_BUCKET` (section 2) | owner, about 7 minutes |
| After A-81 is merged, the guardrails apply that creates the registry, and an authorization | `aws-publish` with `PDR_PUBLISH_ROLE_ARN` (section 3) | owner |
| Not before A-77 to A-79 are decided, the images are published, the guardrails apply is done and C1 is authorized | moving `campaign.yml` (and later `publish.yml`) into `.github/workflows/` | owner |

Creating an environment early has no effect. Nothing refers to it until a template moves into
`.github/workflows/`.
