# Manual setup: environment `aws-preflight` and the campaign secrets (D-80, item 11)

Status: **instructions for the owner, 2026-12-11. Nothing was created:**
- no environment was created automatically;
- no secret value appears here or in any log;
- no role trusts this environment.

The campaign workflow template (`infra/github/templates/campaign.yml`) refers to the environment
`aws-preflight`, which does not exist (GitHub API, 2026-12-11). The campaign controller of
pull request #15 also adds one secret, `PDR_STATE_BUCKET`, to the run environment.

## 1. What the preflight job needs, and why an environment

The `preflight` job:
- reads the account ID;
- checks the release gate;
- checks the estimate, the campaign spec and the lease coverage.

It has **no AWS credentials:** no `id-token` permission, no `role-to-assume`.

The account ID is kept in an environment secret, not a repository variable (document 17, row 6):
- a variable would be printed in the step's input listing;
- an environment limits the secret to `main` and to the jobs that name the environment.

No IAM role trusts `aws-preflight`, so the environment can never yield AWS credentials.

## 2. Settings (GitHub → Settings → Environments → New environment)

| Setting | Value |
|---|---|
| Name | `aws-preflight` |
| Required reviewers | **off**. The approval gate of a campaign is `aws-campaign` (deploy), which comes right after; a reviewer here would add a second prompt for a job with no credentials |
| Prevent self-review | not applicable |
| Wait timer | off |
| Allow administrators to bypass configured protection rules | **off** |
| Deployment branches and tags | "Selected branches and tags", one rule: branch `main` (no tags) |
| Environment secret `PDR_ACCOUNT_ID` | the 12-digit experiment account ID. Type it into the form; never paste it into an issue, a pull request, a commit or a chat |
| Environment variables | none |

## 3. The other secret added by the controller

| Secret | Environment | Value | Why a secret |
|---|---|---|---|
| `PDR_STATE_BUCKET` | `aws-campaign-run` | the name of the guardrails state bucket (`pdr-tfstate-…`) | The run role cannot list buckets (`ListAllMyBuckets` is not granted), so smoke and export need the name. The name includes an account-derived suffix and is redacted in all evidence, so it is not committed or put in a variable |

Deploy, destroy and audit do not need it: their roles find the bucket by listing.

## 4. Checks after creating them (owner, read only)

1. In Settings → Environments, `aws-preflight` lists exactly one secret (`PDR_ACCOUNT_ID`), and
   the branch rule `main`.
2. `aws-campaign-run` lists `PDR_RUN_ROLE_ARN` and `PDR_STATE_BUCKET`.
3. The GitHub API, names only (it never returns values):
   - `gh api repos/{owner}/{repo}/environments --jq '.environments[].name'`
   - `gh api repos/{owner}/{repo}/environments/aws-preflight/secrets --jq '.secrets[].name'`
4. No repository-level secret or variable for AWS exists (document 17, section 11.4).

## 5. Dependencies and timing

| When | Step |
|---|---|
| Any time before the template moves into `.github/workflows/` | create `aws-preflight` and `PDR_ACCOUNT_ID` (about 5 min, owner) |
| With the same step | add `PDR_STATE_BUCKET` to `aws-campaign-run` (about 2 min, owner) |
| Not before | A-77 to A-79 decided (document 22), the images delivered (A-81), the guardrails apply, and the C1 authorization |

Creating the environment early has no effect: nothing refers to it until the template moves into
`.github/workflows/`, and that move is itself a C1 preparation step under the owner's control.

## 6. Permissions summary

| Environment | Secrets | Role trusted | Reviewer | Branches |
|---|---|---|---|---|
| `aws-preflight` | `PDR_ACCOUNT_ID` | none | none | `main` |
| `aws-campaign` | `PDR_DEPLOY_ROLE_ARN` | `pdr-github-deploy` | owner | `main` |
| `aws-campaign-run` | `PDR_RUN_ROLE_ARN`, `PDR_STATE_BUCKET` | `pdr-github-run` | none | `main` |
| `aws-campaign-cleanup` | `PDR_CLEANUP_ROLE_ARN` | `pdr-github-cleanup` | none | `main` |
| `aws-audit` | `PDR_AUDIT_ROLE_ARN` | `pdr-github-audit` | none | `main` |
| `aws-publish` (with A-81 and `publish.yml`) | `PDR_PUBLISH_ROLE_ARN` | `pdr-github-publish` | owner | `main` |
