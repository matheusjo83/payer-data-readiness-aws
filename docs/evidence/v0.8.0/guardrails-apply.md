# Guardrails root: first apply (0.8-02, D-73, D-75)

Recorded 2026-12-11. This record contains sanitized facts only. The plan, apply and migration
logs were sanitized with `tools/security/sanitize.py` and kept outside the repository. They are
not copied here: they name the state bucket, which is derived from the account. No account ID,
ARN, endpoint or credential appears below.

## Authorization and inputs

| Item | Value |
|---|---|
| Authorization | the owner, explicitly, on the reviewed plan, after PR #4 (D-75) was merged as `46197cc` |
| Source | `git archive` of `main` at `46197cc` (root `infra/roots/guardrails` and `lifecycle/`), in a working directory outside the repository |
| Toolchain | Terraform 1.17.3, `hashicorp/aws` 6.75.0, `hashicorp/archive` 2.8.1 (from the dependency lock file) |
| Session | the owner's local named profile (an assumed role), us-east-1 |
| Variables | release `v0.8.0`, upstream `v3.9.0`, owner `matheusjo83`, `import_existing_oidc_provider = true` for this apply only; `watchdog_reserved_concurrency` left at its default (none, D-75) |
| Backend | local state outside the repository (D-75), then migrated to the bucket the root creates |

## Plan (reviewed before the apply)

`Plan: 1 to import, 29 to add, 1 to change, 0 to destroy.`

- **Import:** the hand-made GitHub OIDC provider, never recreated (document 17, section 10).
  The read-only check before the plan found client IDs exactly `sts.amazonaws.com`, one
  thumbprint and no tags.
- **Change:** the provider, in place, for the default tags only. No client ID or thumbprint
  difference.
- **Add (29):**
  - IAM: the boundary policy; the five GitHub roles (deploy, cleanup, run, audit, publish), each
    with its inline policy; the watchdog role and policy;
  - budget guardrails: the monthly budget; the alert topic and its policy; the watchdog function,
    its log group, its hourly schedule (`rate(1 hour)`, UTC) and the scheduler role and policy;
  - the state bucket with public access block, ownership controls, versioning, SSE-S3,
    lifecycle configuration and bucket policy;
  - the account guard (`terraform_data`, no AWS resource).
- **Destroy:** none. No name conflict with existing resources.

## Apply (measured)

`Apply complete! Resources: 1 imported, 29 added, 1 changed, 0 destroyed.`

- Every resource in the plan was created or changed. No error and no retry.
- The slowest resource was the bucket lifecycle configuration (57 s).
- Outputs `deploy_role_arn`, `github_role_arns` and `state_bucket` are sensitive and were not
  printed. `name_prefix` is `pdr-standard-guardrails`.
- The watchdog has no reserved concurrency (D-75). Restoring it is backlog 0.8-11.

## State migration (measured)

- `terraform init -migrate-state` moved the local state to the created bucket, key
  `guardrails/terraform.tfstate`. The bucket is versioned, encrypted with SSE-S3 and blocks
  public access.
- The local copies (the state and a pre-migration backup) stay outside the repository with
  owner-only permissions. They are never committed or published.
- A plan after the migration reported no changes. Its output was not kept.

## After the apply

- The owner subscribed an email address to the alert topic (2026-12-11). The confirmation is
  the owner's statement; no AWS call was made to check it.
- The owner's manual USD 50 monthly budget still exists alongside the one this root created.
  Both alert; neither stops spending. The watchdog and the cleanup path do that.

## Not shown by this apply

- The roles' permission policies have not been used. IAM evaluated them only for syntax and
  size at creation (R9). C1 exercises them, and they are narrowed from CloudTrail afterwards.
- The watchdog has not been observed against real campaign resources. Its hourly runs find none
  until C1.
- The budget has no billing data yet.

## Cost

- USD 0.00 measured for the apply session: IAM, STS and the Terraform calls have no list price.
- The guardrail stack runs at about USD 0.05 a month (estimate, gross list prices, document 17,
  section 13): the hourly watchdog, its logs, the alert topic, the state bucket and the budget.
  This estimate is not verified on the bill yet.

## Next (each under separate authorization)

1. Retire the temporary role (document 17, section 11.6, backlog 0.8-03), before
   `PDR_DEPLOY_ROLE_ARN` is added.
2. The owner adds the environment secrets with the new role ARNs (document 17, section 11.3).
   Role ARNs are always secrets, never variables.
3. `cleanup.yml` (0.8-04), then the remaining C1 prerequisites of D-72.
