# Retirement of the temporary authentication role (0.8-03, D-73)

Recorded 2026-12-11. This record contains sanitized facts only. The raw CloudTrail output was
kept outside the repository and is not copied: it holds the account ID, the role's ARN and its
unique ID. No account ID, ARN, endpoint or credential appears below.

## Steps of document 17, section 11.6

| Step | Result | Source |
|---|---|---|
| 1. Delete `PDR_OIDC_CHECK_ROLE_ARN` | done by the owner; `aws-campaign` holds no secret | GitHub API, 2026-12-11 |
| 2. Remove `aws-oidc-check.yml` and its exception | PR #6, merged by the owner as `50d3166` (2026-12-11T12:18:18Z), required checks green | GitHub API |
| 3. Confirm no policy, then delete the role | done by the owner in the AWS console | the owner's statement; CloudTrail; `iam:GetRole` |
| 4. CloudTrail check after the last approved run | no assumption after run 48700735970 | CloudTrail event history (below) |
| 5. Never delete the provider | the provider is present and unchanged since the guardrails apply; the owner states the other roles were kept | `iam:GetOpenIDConnectProvider`; CloudTrail |

## Step 3: deletion of the role

- **The owner's statement (not measured):** before deletion the console showed 0 permission
  policies, no inline or managed policy and no permissions boundary. The console then confirmed
  the deletion, and a search for the role returned no result.
- **Measured, 2026-12-11T12:29:05Z:** `iam:GetRole` on `github-payer-data-readiness-aws`
  returned `NoSuchEntity`.
- **Measured, CloudTrail (us-east-1, IAM is global):** the role's whole life, by resource name,
  from 2026-12-10T00:00:00Z:

| Time (UTC) | Event | Error |
|---|---|---|
| 2026-12-11T00:41:55Z | `CreateRole` | none |
| 2026-12-11T01:49:24Z | `UpdateAssumeRolePolicy` (trust of document 17, section 11.1) | none |
| 2026-12-11T12:23:39Z | `DeleteRole` | none |

No policy event (`PutRolePolicy`, `AttachRolePolicy`, `PutRolePermissionsBoundary`) appears for
the role in this window, which agrees with the owner's statement.

## Step 4: `AssumeRoleWithWebIdentity` after the approved run

Query: CloudTrail `LookupEvents`, `EventName = AssumeRoleWithWebIdentity`, from
2026-12-10T00:00:00Z, in each of the 17 regions enabled in the account. It ran three times, with
end times 12:29:28Z, 12:31:53Z and **12:41:07Z (final)**, the last one 17.5 minutes after
`DeleteRole`. All three gave the same result. Every query completed, and none returned a continuation token. Failed attempts are logged as
events too, so the query also covers attempts refused by the trust.

| Region | Events |
|---|---|
| us-east-1 | 1 |
| the 16 other enabled regions | 0 |

The one event (measured), the positive control:

| Field | Value |
|---|---|
| Time | 2026-12-11T02:49:29Z, inside the job of run 48700735970 (02:49:23Z–02:49:39Z) |
| Role | `github-payer-data-readiness-aws` |
| Session name | `pdr-oidc-check` (the workflow's) |
| Identity provider | `token.actions.githubusercontent.com` |
| Subject | the immutable subject of document 17, section 11.1, environment `aws-campaign` |
| Error | none |

**Conclusion (measured, final):** the temporary role was assumed exactly once, by the approved
V-1 run. No other web-identity assumption, successful or failed, of any role in the account
appears up to 12:41:07Z, so the guardrails roles have not been assumed yet either. The final
role lookup by resource name showed the same three events and nothing after `DeleteRole`.

## Step 5: the OIDC provider (measured, 2026-12-11)

- `iam:ListOpenIDConnectProviders`: one provider, `token.actions.githubusercontent.com`.
- `iam:GetOpenIDConnectProvider`: client IDs exactly `sts.amazonaws.com`, one thumbprint, the ten
  `pdr:` default tags of the guardrails root, creation time 2026-12-11T00:35:14Z (the hand-made
  provider, imported, not recreated).
- CloudTrail (us-east-1, from 2026-12-10T00:00:00Z to 12:41:07Z) for the provider's management
  events:

| Event | Occurrences |
|---|---|
| `CreateOpenIDConnectProvider` | 1, 2026-12-11T00:35:14Z (the owner, by hand) |
| `TagOpenIDConnectProvider` | 1, 2026-12-11T03:17:30Z, consistent with the guardrails apply's one change (provider tags) |
| `DeleteOpenIDConnectProvider`, `UpdateOpenIDConnectProviderThumbprint`, `AddClientIDToOpenIDConnectProvider`, `RemoveClientIDFromOpenIDConnectProvider`, `UntagOpenIDConnectProvider` | 0 |

The provider is active and unchanged since the guardrails apply.

## Limitations

- **Delivery delay.** CloudTrail usually makes events available within 15 minutes. The final
  lookups ended at 12:41:07Z, 17.5 minutes after `DeleteRole`, so the whole interval from the
  V-1 job to the deletion is covered. An attempt after the deletion could only fail, because the
  role no longer exists.
- **Event history only.** No trail is configured in the account, so this record rests on the
  90-day CloudTrail event history. It cannot be re-queried after about 2027-03-11.
- **Regions.** Opt-in regions not enabled in the account were not queried; STS cannot be called
  there.
- **Other roles.** That the five `pdr-github-*` roles and the watchdog role were kept rests on the
  owner's statement; they were not read for this check.

## Observation

All three management events on the role were made by the account's root user identity. No
document in this repository governs root use, so this is recorded as an observation, not a
finding against a requirement. Day-to-day administration through an IAM role or IAM Identity
Center, with the root user kept for the tasks that require it, is the usual AWS recommendation.

## Cost

USD 0.00 (estimate: IAM and CloudTrail event-history lookups have no list price).
