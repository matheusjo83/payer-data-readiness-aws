# Guardrails apply of the plan from `e5183ae` (D-83)

Recorded 2026-12-12. This record holds sanitized facts only. The plan, the apply logs and the
sanitized copies are kept outside the repository in an owner-only folder (the obsolete plans
`6334336` and `0b7ca07` beside them, as history). No account ID, ARN, endpoint, bucket name or
credential appears below.

## 1. Authorization and scope

The owner, explicitly (D-83), after the plan and M-pre of `e5183ae`
([record](guardrails-plan-main-e5183ae.md)): the apply of that saved plan, `14 to add, 8 to
change, 0 to destroy`, no replacement. It covers G1, G2, A-70, A-71, A-81, W1, W2, W4, F-12 and
the D-78 correction: `pdr-github-network-guardrails`, the managed-policy attachments, the inline
policies, the watchdog's Lambda package, the state bucket policy, and **the creation of the
`pdr-images/pipeline` registry with its retention policy**. A-80 stays deferred to before C2.

D-83 also accepts V72 to V75 as a documented limitation of the IAM protection, **for this apply
only** (section 6).

## 2. Before the apply (measured)

| Check | Result |
|---|---|
| `main` | `e98dbce` (merge of #36, records only); CI green on every job; no open pull request |
| Plan validity | `git diff e5183ae e98dbce -- infra/terraform lifecycle` empty: the plan stays valid under its rule; no new plan was needed |
| Working directory | identical to `git archive e5183ae` (`infra/terraform`, `lifecycle`) |
| Artefacts | plan binary, plan JSON and Lambda archive: SHA-256 equal to the plan record |
| Identity, region | the owner's SSO profile; the account in the plan's prior state; us-east-1 |
| Toolchain, backend | Terraform 1.17.3, `aws` 6.75.0, `archive` 2.8.1; S3 backend, key `guardrails/terraform.tfstate`, lock file |
| State | the object written by the first apply (2026-12-11 03:18Z), unchanged since the plan (content hash compared); no lock |
| Campaigns | none: no lease, no campaign state, no deployment registry file, no ECS cluster, RDS instance, NAT gateway or deployment VPC. The seven resources with a `pdr:deployment-id` tag are the guardrail stack's own (deployment ID `guardrails`) |
| Watchdog | schedule `DISABLED`; no `PDR_WATCHDOG_MODE` (dry-run) |

**Dependency order (from the plan's configuration, not its display):**
1. managed policies `pdr-github-guardrails` and `pdr-github-network-guardrails` (no dependency);
2. their ten attachments (reference the policy and the role);
3. the five inline policies (`depends_on` both sets of attachments);
4. the state bucket policy, independent (bucket, public access block);
5. the Lambda, independent;
6. the repository, then its lifecycle policy (`for_each` over the repository).

**Partial apply.** Every deny removed from an inline policy is in `pdr-github-guardrails`,
identical or wider (`DenyRegistryDeletion` also covers `leases/*`), and is attached before the
inline update. The watchdog's policy is one document, replaced atomically. The Lambda and the
bucket policy do not widen anything; the watchdog stays disabled whatever their order. No
intermediate state grants more than the state before the apply.

**W4 and administrators.** The bucket policy denies, for every principal, lease writes without
`If-Match` or `If-None-Match`, `If-Match: *`, `If-None-Match` other than `*`, and deletion of
leases and their versions. Conditional writes stay allowed. It does not deny
`PutBucketPolicy` or `DeleteBucketPolicy` to an administrator: an authorized administrative
change can lift it, so no block is irreversible. Versioning `Enabled`. W4 was not weakened.

## 3. Apply (measured)

| Attempt | Start (UTC) | End | Result |
|---|---|---|---|
| 1 | 11:06:24 | 11:06:24 | **failed before any change**: the SSO token had expired; the S3 backend could not get credentials. No lock taken, no state read, no resource touched (no "Acquiring", "Creating" or "Modifying" line) |
| 2 | 11:25:00 | 11:25:15 (15 s) | **`Apply complete! Resources: 14 added, 8 changed, 0 destroyed.`** |

The owner renewed the SSO login and authorized the second attempt explicitly. Before it, every
check in section 2 was repeated (state hash, lock, artefact hashes, account, campaigns,
watchdog). Command: `terraform apply -input=false <saved plan>`; no `-target`, `-replace`,
destroy, import, `state rm`, `force-unlock` or manual IAM change.

Operations completed, in the order logged: the bucket policy and the watchdog's policy
(modified); both managed policies and the repository (created); the ten attachments; the
repository's lifecycle policy; then the five inline policies (modified, after every attachment);
the Lambda (modified, 7 s). No destroy line.

| File (outside the repository) | SHA-256 |
|---|---|
| sanitized log, attempt 1 | `524a7a04bb1bf6ee4c5e37e00ae46d3d36d53ce00600603f016a4ec598b7bbc8` |
| sanitized log, attempt 2 | `cfae70fbc6203bdd572116a9e39f87c62acfc378a879cc284e5845b6abf244a0` |
| applied plan binary | `11c3f9fe5957a0b1e124d8d705c79fc65e3b1f5f83a18afaa37b459d1be6d548` |

## 4. Immediate checks after the apply (read-only, measured)

| Check | Result |
|---|---|
| State | new object 11:25:18Z, 32 resource entries (25 before); no lock |
| OIDC provider | one provider; client IDs exactly `sts.amazonaws.com`; one thumbprint; creation date unchanged (2026-12-11) |
| Managed policies | `pdr-github-guardrails` and `pdr-github-network-guardrails` attached to deploy, cleanup, run, audit and publish; the network policy's live document equals `nat-endpoint-protection.json` |
| Watchdog policy | 19 statements, the six F-12 denies among them |
| State bucket | policy statements `DenyInsecureTransport`, `DenyUnconditionalLeaseWrites`, `DenyWildcardLeaseOverwrite`, `DenyLeaseCreateExceptIfAbsent`, `DenyLeaseDeletion`; versioning `Enabled` |
| Lambda | code SHA-256 equal to the planned archive; `python3.12`, `arm64`; update `Successful`; environment `PDR_REGISTRY_URI` only (**dry-run**) |
| Schedule | `DISABLED` |
| Registry `pdr-images/pipeline` | `IMMUTABLE`, scan on push, AES256; tags `pdr:lifecycle = permanent`, `pdr:component = image-registry`; no repository policy; **0 images**; lifecycle: untagged one day, two most recent `v*` kept, any other after 14 days |
| Campaign infrastructure | none (0 ECS clusters, RDS instances, NAT gateways, deployment VPCs, leases) |

**Registry permissions (from the plan and the M-pre, not yet from real requests):** only publish
pushes to `pdr-images/*` (P1, P2, P6); nobody changes or deletes the repository or its settings
(P3, P4, `DenyImageRegistryChanges`); cleanup cannot delete images (P7); the watchdog has no ECR
removal; `force_delete = false`.

These checks show the configuration, not that the permissions work: that needs the validations
in section 7.

## 5. Protection levels after the apply

| Protection | Static | Simulated (M-pre) | Applied | AWS-validated |
|---|---|---|---|---|
| G1, G2, A-70, A-71, A-81, W1, W2 | yes | yes | **yes** | no (M after apply, A pending) |
| W4 (role and bucket policies) | yes | yes | **yes** | no (A1 pending) |
| F-12 tag denies | yes | yes | **yes** | no (dry run pending) |
| Default VPC for `DeleteNatGateway`, `DeleteVpcEndpoints` | no | **not shown** (V72 to V75) | code only | no |

## 6. Accepted residual risk (D-83)

`ec2:DeleteNatGateway` and `ec2:DeleteVpcEndpoints` **can remain allowed by IAM** on a resource
with legitimate project tags, deployment ID and `Name` that lies in the default VPC or belongs
to another deployment. The owner accepted it **only to allow this apply**. It is not proof that
IAM protects the default VPC, not an acceptance of the risk for C1, and not an authorization of
destructive operations or of the watchdog. The code checks stay required: ownership, registry,
state, VPC association, deployment ID and permanent resources, fail closed. **The real F-12
validation is mandatory before C1 is authorized.** Expected and observed results of V72 to V75
are kept as recorded.

## 7. Next validations (each under its own authorization)

1. **Plan after the apply** (read-only): `terraform plan` from `main` must show no changes.
2. **Level M**: `iam simulate-principal-policy` against the real roles, repeating the 170
   scenarios of the M-pre (the real attachments and inline policies, not the planned documents).
3. **Level A1**: real lease writes on the state bucket: create with `If-None-Match: *`, renew with
   `If-Match`, refused without a condition, with `If-Match: *`, and on delete (W4), by the
   roles and by an administrator session; versions kept.
4. **Level A2**: the cleanup template's session policies intersected with the real role.
5. **F-12 dry run**: a temporary role with the applied policies; `DryRun` calls on a disposable,
   non-default VPC (S3 gateway endpoints, one private NAT gateway for minutes); never a
   default-VPC resource as a target. **What a dry run shows:** that IAM allows or denies the call
   for the given resource and its tags (`DryRunOperation` against `UnauthorizedOperation`).
   **What it does not show:** the deletion itself, the code's VPC and deployment checks, and
   behaviour on a resource of the default VPC; those need controlled real tests (a disposable
   resource actually deleted by the code path) under a separate authorization. Cost under
   USD 0.05 (estimate).
6. **Environments and secrets** (`aws-publish` and the campaign environments).
7. **Image publication** to `pdr-images/pipeline` (`publish.yml`).
8. **Watchdog rehearsal** in dry-run (lifecycle simulation, then a manual invocation), before any
   change of the schedule or the mode.
9. **C1 gate review** (D-76), including the real F-12 validation.

## 8. Cost

Estimate: USD 0.31 a month with contingency for the guardrail stack and the registry
(`python cost/estimate.py`); the registry stores nothing yet. The apply's API calls: no list
price. **Observed:** to be reconciled with the bill at month end. Budget USD 50; the C1 allocation
of USD 3 unused. No campaign resource was started.
