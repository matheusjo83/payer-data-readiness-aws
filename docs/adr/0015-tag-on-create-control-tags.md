# ADR 0015: Control-tag guardrail that allows tagging at creation (C1 rc.2 cycle 1)

Status: **accepted with conditions** (owner, 2026-12-14, D-97): alternative A is approved, subject to
the real IAM semantics. Alternative B is a contingency only and is not authorized. The S-1
correction is approved. The implementation pull request is prepared offline. The guardrails
apply, the rc.3 tag, the publication, the activation and a new C1 each still need the owner's
authorization.

## Context

C1 cycle 1 of candidate `v0.8.0-rc.2` (campaign run 49388094230, 2026-12-14) failed in `deploy`.
`terraform apply` created 45 resources and then stopped with 47 errors. `terraform destroy`
removed all 45, and the audit found no residual. The registry entry was set to `destroyed` and was
brought to `audited-clean` by the owner-authorized cleanup (plan 49390074497, execute 49390468831).

### Defect D-1: the control-tag guardrail denies tagging at creation (measured)

| Fact | Class |
|---|---|
| All 47 errors are tag writes made by a creating call of the deploy role: `iam:TagRole` 22 (`CreateRole`), `logs:TagResource` 12 (`CreateLogGroup`), `secretsmanager:TagResource` 8, `rds:AddTagsToResource` 3, `ecs:TagResource` 1, `sns:TagResource` 1. | measured (apply log) |
| The 35 errors that name the denying policy all name the shared deny policy `pdr-github-guardrails`. The 12 Logs errors do not name a policy ("An additional permission logs:TagResource is required"). | measured |
| In the applied version of that policy, the only statement whose actions include these tag writes is `DenyControlTagRewrite`. Its condition is `ForAnyValue:StringEquals aws:TagKeys` in the four control keys and `Null aws:ResourceTag/pdr:deployment-id = false`. | measured (read-only read of the applied policy) |
| EC2 (tags in `TagSpecifications`, `ec2:CreateTags` allowed only with `ec2:CreateAction`) and S3 (bucket created, then tagged) were not denied. | measured |
| The resources did not exist yet. For the deny to match, the request context of these creating calls must have carried `aws:ResourceTag/pdr:deployment-id`, so these services evaluate the tags of the request as the tags of the resource being created. | inference from the measured facts |
| The AWS documentation consulted does not state this behaviour for these services. | consulted 2026-12-14 |

The statement's own comment says "Tagging at creation is not affected: the resource has no tags
yet." That assumption is false for at least six services.

**Why the offline checks passed.** `tools/checks/iam_matrix.py` models a creating call
(`ctx_create`) with `aws:RequestTag/*` and `aws:TagKeys` only, without `aws:ResourceTag/*`. The IAM
replay (0 mismatches) and `iam_simulate.py` both evaluate the context they are given, so the gap was
in the model, not in the evaluators.

### Defect S-1: a clean destroy is reported as a failure when the export did not succeed (measured)

In `stage_destroy` (`tools/lifecycle/campaign.py`), when the export did not succeed the evidence
bucket is marked as kept (`keep`) and excluded from the sweep. `terraform destroy` still deletes it,
because experiment profiles set `force_destroy = true`. The registry status is then computed from
the intention to keep the bucket (`keep and evid`), not from what the audit observed. The result
was `destroyed` with a clean audit, so `audit` "disagrees with the destroy job", `reconcile` fails
and a manual cleanup is needed.

In this run the evidence bucket was empty: no workload had run, so nothing was lost. After a
workload, the same path would delete evidence that the export did not secure. That is the larger
risk.

## Decision (proposed)

### D-1: compare instead of forbid

Replace `DenyControlTagRewrite` with one statement per control key (`pdr:project`,
`pdr:deployment-id`, `pdr:expires-at`, `pdr:lifecycle`):

```text
Deny  tag_write_actions  on *
when  ForAnyValue:StringEquals  aws:TagKeys = [<key>]
and   Null                      aws:ResourceTag/<key> = false
and   StringNotEquals           aws:ResourceTag/<key> = ${aws:RequestTag/<key>, 'absent'}
```

- **At creation** the resource tag equals the request tag, so nothing is denied.
- **On an existing resource**, writing a control key with a different value is denied. That
  covers re-attribution to another deployment and any change of expiry, lifecycle or project.
  Writing the same value is a no-op and is allowed.
- **Untagged resources** (the S3 path: bucket created, then tagged) stay allowed through the
  `Null` condition, as today.
- **Placement.** The applied shared policy is at 5,770 of 6,144 characters. The four statements go
  into a new managed policy attached to the deploy role only, and the old statement leaves the
  shared policy. No protection is lost: every other GitHub role keeps `DenyTagWrites`, which
  denies all tag writes.

### S-1: status from what was observed

- If the evidence bucket must be kept, it is kept for real: `terraform destroy` leaves it in place
  (targeted removal from the state, or a per-bucket `force_destroy = false`, to be chosen in the
  implementation pull request with its tests).
- The registry status comes from the post-destroy audit and an existence check of the bucket.
  `destroyed` only if a kept evidence bucket actually exists.

### Tests and checks (offline, in the implementation pull request)

- `iam_matrix.py`: creating calls of the services that authorize tags at creation carry
  `aws:ResourceTag/*` equal to the request tags. Without measurement for Lambda, Step Functions,
  ECR and Scheduler, they are modelled the same way (the conservative choice).
- New rows: creation allowed; re-attribution of a tagged resource denied; change of
  `pdr:expires-at` or `pdr:lifecycle` denied; same-value write allowed; untagged S3 bucket tagging
  allowed.
- `iam_eval.py` gains policy variables with a default value (`${key, 'default'}`). Today it has no
  variable support.
- A mutation that restores the old statement must fail the matrix.
- S-1: controller tests for "export failed, destroy complete, bucket gone" (expected
  `audited-clean`) and "export failed, bucket kept" (expected `destroyed`, bucket present).

### Verification before the apply

1. **Read-only, owner-authorized:** `iam:SimulateCustomPolicy` on the new policy with the creation
   context and the re-attribution context. It confirms the variable and its default in the AWS
   evaluator. The AWS documentation consulted shows policy variables only with `aws:PrincipalTag`.
2. **If item 1 shows that `${aws:RequestTag/...}` is not resolved as expected**, the
   implementation falls back to alternative B. It does not ship an unverified statement.

## Consequences

- **New candidate.** The change touches Terraform and tools after X2. Under ADR 0011, rc.2 is
  then refused, and C1 needs `v0.8.0-rc.3`: a new pin, tag, publication and O-3 records. The image
  build is reproducible, so the pipeline image is expected to be byte-identical (hypothesis until
  the publication).
- **Guardrails apply** (new policy, attachment, changed shared policy), owner-authorized, with a
  drift-clean plan after it.
- **Spend.** Cycle 1 lasted 0.052 infrastructure hours (measured); its billed cost is pending
  (0.8-05). The C1 cap stays USD 3 cumulative.
- **Lesson.** A guardrail condition that depends on an assumption about the request context
  needs a measured fact or a test of that exact context. The matrix encodes the measured context
  from now on.

## Alternatives

- **B. Drop the deny for the services that authorize tags at creation** (IAM, Logs, Secrets
  Manager, RDS, ECS, SNS, and conservatively Lambda, Step Functions, ECR, Scheduler), and keep it
  for EC2, S3 and ELB. Simple and certain to unblock C1. But the deploy role could then re-attribute
  an existing resource of those services: a weaker G2. **Fallback only.**
- **C. Remove `DenyControlTagRewrite`:** G2 loses its rewrite protection. Rejected.
- **D. Create untagged, then tag in a second call:** an untagged window that the inventory, the
  cleanup and the watchdog cannot see, and IAM `CreateRole` would still carry tags through the
  provider's default tags. Rejected.
- **E. A live probe** (create a tagged role, try a re-attribution, delete it) before C1: it
  proves the behaviour but is a mutation outside a campaign and needs its own approval. Not
  proposed. The rc.3 C1 deploy fails within about two minutes if the fix is wrong, and the
  destroy and audit paths are already proven.


## Validation at approval (D-97, 2026-12-14)

Read-only `iam:SimulateCustomPolicy` on the deploy role's applied policies: **34 scenarios, 0
mismatches** (record: `docs/evidence/v0.8.0/adr-0015-iam-simulation.md`, PR #71).

- The current configuration reproduces the incident in all six services.
- With the old shared statement still present ("old+new"), creation stays denied. An added
  policy cannot neutralize an existing explicit deny, so `DenyControlTagRewrite` must leave the
  shared policy.
- Re-attribution and changes to expiry, lifecycle and project stay denied, and so do tag removal
  and changes to the permanent resources. Creation, idempotent rewrites, untagged resources and
  non-control keys are allowed. The default value of the variable behaves as intended.
- **Limit:** the simulator evaluates the context it is given. It does not prove which keys a
  service sends at creation, so the next C1 deploy is the definitive check.
- **Observation** (an existing gap, not caused by this ADR): `iam:CreateRole` without the control
  tags is allowed. It is assessed in the rc.3 targeted review.
