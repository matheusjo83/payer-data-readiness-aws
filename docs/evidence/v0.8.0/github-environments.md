# GitHub environments and role secrets (D-73, document 17, section 11.3)

Recorded 2026-12-11. Read-only validation through the GitHub REST API, authorized by the owner.
Secret values were neither requested nor exposed: the API returns secret names and update times
only. No account ID, ARN, endpoint or credential appears below.

## Set-up (the owner, by hand)

The owner created three environments, added one role secret to each of the four, and kept
`aws-campaign` with its reviewer. This followed the retirement of the temporary role (0.8-03,
[evidence](temporary-role-retirement.md)) and the merge of PR #7 (`24c7e9c`, 2026-12-11T12:49:50Z).

## Environments (measured, `GET /repos/{repo}/environments`)

Exactly four environments exist.

| Environment | Required reviewer | Prevent self-review | Wait timer | Admin bypass | Deployment branches | Secrets (name, updated) | Variables |
|---|---|---|---|---|---|---|---|
| `aws-campaign` | `matheusjo83` (user) | off | none | off | custom policy: branch `main` only | `PDR_DEPLOY_ROLE_ARN`, 12:43:21Z | 0 |
| `aws-campaign-cleanup` | none | — | none | off | custom policy: branch `main` only | `PDR_CLEANUP_ROLE_ARN`, 12:36:40Z | 0 |
| `aws-campaign-run` | none | — | none | off | custom policy: branch `main` only | `PDR_RUN_ROLE_ARN`, 12:39:56Z | 0 |
| `aws-audit` | none | — | none | off | custom policy: branch `main` only | `PDR_AUDIT_ROLE_ARN`, 12:41:51Z | 0 |

- Each environment has exactly one deployment branch policy, of type `branch`, name `main`. No tag
  policy exists, and `protected_branches` is off.
- Each environment holds exactly one secret.
- `PDR_DEPLOY_ROLE_ARN` was added after the temporary role was deleted (`DeleteRole` at
  12:23:39Z), as section 11.6 requires.
- Not created, as planned: `aws-publish` (waits for `publish.yml`, 0.8-07) and `aws-preflight`
  (waits for `campaign.yml` on `main`).

## Repository level (measured)

| Item | Value |
|---|---|
| Repository secrets | 0 |
| Repository variables | 0 |
| Visibility | public |
| OIDC subject | `use_default: true`, `use_immutable_subject: true`, prefix as in document 17, section 11.1 |
| Workflows on `main` | `ci`, `ducklake-stress`, `equivalence`, `images`, `k6`, `lifecycle`, `regression`, `release` (plus GitHub's dynamic Dependabot workflow). None references an `aws-*` environment or a role secret |

The secrets are therefore dormant. No workflow on `main` can use them until `campaign.yml` or
`cleanup.yml` reaches `main` through a reviewed pull request.

## Ruleset `protect-main` (measured, id 29247946)

| Item | Value |
|---|---|
| Enforcement, target | active, branch |
| Applies to | `refs/heads/main` only, no exclusion |
| Bypass actors | none |
| Rules | `deletion`, `non_fast_forward`, `pull_request`, `required_status_checks` |
| Pull request | 0 required approvals, review thread resolution required, no code owner review, merge methods merge, squash and rebase |
| Required checks | `checks`, `lint`, `security`, `terraform`, `adapters` (GitHub Actions app), strict |

## Conclusion

The four environments, their protection rules, the secret names, the absence of variables and the
ruleset match document 17, section 11.3, and the owner's statement. No divergence was found.

## Limitation

The API cannot show secret values. That each secret holds the ARN of the intended role rests on
the owner's statement. The first job of each role checks it at run time: the assumed role's name
must be the expected one (see [document 19](../../19-cleanup-workflow-design.md), section 5.2, for the cleanup role).

## Reconciliation, 2026-12-12 (after the owner's set-up of `aws-preflight` and `PDR_STATE_BUCKET`)

Read only, authorized by the owner; GitHub REST API at 18:44:39Z and AWS reads. No value of any
secret was requested, displayed or stored.

| Environment | Created (UTC) | Rules | Reviewer | Admin bypass | Deployment branches | Secrets (name, updated) | Variables |
|---|---|---|---|---|---|---|---|
| `aws-campaign` | 2026-12-11 01:52:43 | required reviewers, branch policy | `matheusjo83`, prevent self-review off, no wait timer | off | `main` only, no tags | `PDR_DEPLOY_ROLE_ARN`, 2026-12-11 12:43:21 | 0 |
| `aws-campaign-run` | 2026-12-11 12:39:14 | branch policy | none | off | `main` only, no tags | `PDR_RUN_ROLE_ARN`, 2026-12-11 12:39:56; **`PDR_STATE_BUCKET`, 2026-12-12 18:43:35** | 0 |
| `aws-campaign-cleanup` | 2026-12-11 12:35:26 | branch policy | none | off | `main` only, no tags | `PDR_CLEANUP_ROLE_ARN`, 2026-12-11 12:36:40 | 0 |
| `aws-audit` | 2026-12-11 12:41:15 | branch policy | none | off | `main` only, no tags | `PDR_AUDIT_ROLE_ARN`, 2026-12-11 12:41:51 | 0 |
| **`aws-preflight`** | **2026-12-12 18:34:36** (configured 18:38:06) | branch policy | none | off | `main` only, no tags | **`PDR_ACCOUNT_ID`, 2026-12-12 18:39:23** | 0 |
| `aws-publish` | not created (waits for the publication authorization) | | | | | | |

Five environments, six secrets and six protection rules, matching the owner's statement.
Repository level: 0 secrets, 0 variables; one collaborator; OIDC subject customization
`use_immutable_subject: true`. `.github/workflows/` holds none of the files the roles trust.

**Intermediate state observed.** At 18:34:56Z, between the creation and the configuration of
`aws-preflight`, the API showed it with GitHub's defaults: admin bypass on, no branch rule, no
secret. At 18:44Z it was configured as above. No role trusts this environment.

**Trust policies (IAM, read only).**
- The five `pdr-github-*` roles have path `/pdr/`. All were created 2026-12-11 03:17:30Z and none
  has been recreated since, so each role ARN secret was stored after its role existed.
- Each trust names its environment in an immutable `sub`; the owner and repository IDs equal the
  repository's OIDC prefix.
- The `job_workflow_ref` of each trust is:
  - deploy and run: `campaign.yml`;
  - cleanup: `campaign.yml` or `cleanup.yml`;
  - audit: `campaign.yml` or `reconcile.yml`;
  - publish: `publish.yml`.
  All are on `refs/heads/main`.

**`PDR_STATE_BUCKET` against the Terraform output (the owner's authorization).** Compared without
displaying the name:
- `terraform output -raw state_bucket` of the guardrails root equals the backend's bucket;
- it is the only `pdr-tfstate-*` bucket of the account, in us-east-1;
- it is reachable with the expected owner.

The owner stored the name of that only bucket, so the secret matches the output **by the owner's
statement**. The API cannot show the value. A1b checks it at run time without sharing the name
between jobs. The run job reads the registry in `PDR_STATE_BUCKET`, with the caller's account as
expected owner. Deploy finds exactly one `pdr-tfstate-*` bucket by listing
([A1b, option B](a1b-option-b.md), section 3).

**Still unverifiable before a run.** Each role ARN secret holds the intended role, and
`PDR_ACCOUNT_ID` holds the account.
- A1b's jobs check the first at run time: the assumed role's name, and the caller's account
  against the account in the job's own role ARN.
- A1b does not use `PDR_ACCOUNT_ID`; the campaign preflight checks it.

