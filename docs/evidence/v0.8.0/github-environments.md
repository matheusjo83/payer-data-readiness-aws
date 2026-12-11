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
