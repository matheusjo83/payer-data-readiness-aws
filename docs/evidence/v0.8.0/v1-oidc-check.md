# V-1: GitHub OIDC authentication check (D-73)

Recorded 2026-12-11. This record contains sanitized facts only. The raw log is not copied: it
holds the role's unique ID (R2), which is neither an account ID nor an ARN.

## Run

| Item | Value |
|---|---|
| Workflow | `aws-oidc-check.yml`. Identical to the file reviewed in PR #1; the exception rule in `check_repo.py` reports 0 findings |
| Run | [48700735970](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48700735970), `workflow_dispatch` on `main` at `05e7329`, authorized by the owner |
| Environment gate | `aws-campaign`, approved by the owner (`matheusjo83`), the required reviewer |
| Job | `authenticate`: success, 2026-12-11T02:49:23Z–02:49:39Z (16 s). Every step succeeded |
| Result line | `result: pass (the expected role was assumed)` |
| Role | the temporary authentication role, which has no permission policy. Credentials lasted 900 s (expired), one attempt, no session tags |
| Calls | the GitHub OIDC token; `sts:AssumeRoleWithWebIdentity`; `sts:GetCallerIdentity`, called once by the action and once by the workflow. Nothing was provisioned, modified or deleted |
| Cost | USD 0.00 (estimate: STS has no list price; GitHub-hosted runners are free for public repositories) |

## Trust evaluated

The trust policy has exact `StringEquals` on three claims (document 17, section 11.1):

- `aud`: `sts.amazonaws.com`;
- `sub`: `repo:matheusjo83@139911423/payer-data-readiness-aws@1487703066:environment:aws-campaign`;
- `job_workflow_ref`: `matheusjo83/payer-data-readiness-aws/.github/workflows/aws-oidc-check.yml@refs/heads/main`.

## Conclusion (measured)

**V-1 is resolved: IAM evaluates `job_workflow_ref` for this repository's non-reusable workflow.**

A `StringEquals` condition is satisfied only when the key is present in the request context with
the expected value. The role was assumed, so GitHub issued `job_workflow_ref` in the token of a
non-reusable workflow, in the name-based form above, alongside the immutable environment
subject. IAM matched it. The binding stays as designed, and alternatives (a)–(c) of document 17,
section 5, are not needed.

Not shown by this run, and expected to fail closed:

- the denial of another workflow or another branch;
- the denial of a job without the environment.

Those negative cases are enforced offline (tests on the trust policy and on `check_repo.py`).
They were not exercised against IAM.

## Log review (public repository)

- No account ID and no ARN in the log. The role ARN came from an environment secret (masked).
- The temporary credentials appear only masked (`***`). The sanitizer's single match is the
  variable name followed by `***`, a false positive.
- The action logs `Authenticated as assumedRoleId AROA…:pdr-oidc-check`. This is the role unique
  ID, which document 17 predicted as R2. It is not removed from the public log. The owner may
  delete the run's logs.
