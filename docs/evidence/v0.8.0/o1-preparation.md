# Block O-1 prepared: A2, the cleanup workflow's activation, F-12 DryRun, watchdog dry-run rehearsal

Recorded 2026-12-12 under D-89. **Offline preparation only.** Nothing here was run in AWS, no
workflow was activated, and no resource was created. O-1 needs the owner's operational
authorization.

## 1. Scope and order

| # | Operation | Who | AWS effect |
|---|---|---|---|
| 1 | Merge the `cleanup.yml` activation pull request (draft until authorized) | owner | none (GitHub only) |
| 2 | A2: one `cleanup` run, `mode: plan`, for a deployment ID absent from the registry | Claude dispatches; no reviewer (D-73: emergency cleanup is reviewer-free by design) | reads only |
| 3 | F-12: `tools/validation/f12_dryrun.py` with the operator's profile | Claude, operator session | creates and removes the disposable resources of section 4 |
| 4 | Watchdog dry-run rehearsal: one manual invocation of `pdr-watchdog`, schedule still disabled | Claude, operator session | one Lambda invocation; its log lines |
| 5 | Read-back: state bucket versions, registry, leases, tagged resources, watchdog configuration, CloudTrail | Claude, operator session | reads only |

Steps 2 to 4 are independent, and each stops on its own criteria. Running one never authorizes
retrying another.

## 2. Activating `cleanup.yml` (controlled)

- **Branch `activate-cleanup`, with a draft pull request.** It adds:
  - `.github/workflows/cleanup.yml`, a byte-for-byte copy of `infra/github/templates/cleanup.yml`;
  - `infra/github/templates/approved-cleanup.json`, holding its SHA-256 with status "proposed".
- **The check.** `check_repo.py` (B4, this change) lifts the two OIDC rules for that fixed path
  only, and only when the hash and the copy match. A missing or divergent manifest fails the
  check.
- **Structure.** The template's structure is held by the required tests in
  `tests/test_cleanup_template.py`, which run on the source the copy must equal.
- **What the workflow is.**
  - Manual only (`workflow_dispatch`), with `mode: plan` as the default; `main` only; the
    environment `aws-campaign-cleanup`.
  - The cleanup role trusts `cleanup.yml` on `main`.
  - Plan and verify run under read-only session policies. Execute needs
    `confirm = <deployment ID>`.
- **Once merged, it can be dispatched.** It is an emergency path, without a reviewer by design.
  Only the owner has write access.
- **The disabled A1b workflow is not affected.** It lives at a different path.

## 3. A2 protocol

- **Input.** `deployment_id = smoke-<MMDDHHMM>-a2test0`, the valid format, absent from the
  registry. `mode = plan`, no `confirm`.
- **Expected, positive:**
  - the plan job's OIDC credentials are issued with its inline session policy (692 characters;
    a policy over the limit fails the assume-role call);
  - the reads succeed: identity, the registry, the inventory.
- **Expected, negative:**
  - the plan refuses: no registry entry for that deployment;
  - no lease is written (the plan job has no write permission under its session policy);
  - `execute` and `verify` are skipped.
- **Shown:**
  - AWS accepts the plan session policy;
  - the plan path works with real credentials and refuses an unknown deployment.
- **Not shown:**
  - a write denied *by the session policy*: no write is attempted, and the narrowing stays shown
    by simulation (S1 to S5) and statically;
  - the verify session policy (868 characters), first used in C1.
- **Stop:**
  - any job other than plan running;
  - any AWS write in CloudTrail by the cleanup role;
  - a refusal other than the registry one;
  - a new version of any state-bucket object.
- **Evidence:**
  - the sanitized plan report and job log;
  - the operator's version read-back, which must be unchanged;
  - CloudTrail: one `AssumeRoleWithWebIdentity`.
- **Duration:** about 5 minutes. **Cost:** under USD 0.001.

## 4. F-12 DryRun

### 4.1 Resources, each justified

| Resource | Why it is needed | Charge (list price) |
|---|---|---|
| VPC 10.254.0.0/24, tagged for the run | the endpoints and the NAT gateway must live in a VPC; a disposable, non-default one keeps every target out of anything that exists | none |
| One /28 subnet | a NAT gateway is created in a subnet | none |
| Seven S3 **gateway** endpoints, one per case (legitimate plus six wrong tag sets) | `ec2:DeleteVpcEndpoints` is one of the two actions. One endpoint per case means no decision depends on a tag change becoming visible to IAM. Gateway endpoints have no hourly charge. | none |
| One **private** NAT gateway, no Elastic IP | `ec2:DeleteNatGateway` is the other action. It is billed per hour, so there is only one, and its cases are made by retagging it, each decision read twice (a disagreement is "inconclusive", never a pass). | USD 0.045 an hour, billed by the hour: about USD 0.045 |
| Temporary role `pdr-f12-dryrun-<token>` (path `/pdr-f12/`) | it carries exactly the live cleanup role's inline policy and its managed policies (`pdr-github-guardrails`, `pdr-github-network-guardrails`), copied read only. The cleanup role trusts only GitHub's OIDC, so no other principal can carry those policies. Assuming a GitHub role outside its workflow is refused by its trust. Trust: the operator's own role only; sessions of 900 s. | none |

The policies the cases depend on are principal-independent: the only principal condition in the
shared denies concerns image pushes. So a copy evaluates as the cleanup role would.

### 4.2 Cases and acceptance

- **Cases, the same for the endpoints and the NAT gateway (7 each):**
  - legitimate: **allow**;
  - deny, one case per wrong tag set:
    - project tag absent;
    - project tag wrong;
    - deployment tag absent;
    - deployment malformed;
    - `Name` absent;
    - `Name` foreign.
- Then **one real `DeleteVpcEndpoints`** of the legitimate endpoint, by the temporary role.
- **Each denial is decoded** by the operator (`sts:DecodeAuthorizationMessage`). Only these are
  recorded: the decision, whether an explicit deny matched, the number of statements matched,
  and the action. The decoded message carries ARNs and is never stored.
- **Acceptance:**
  - 15/15 cases as expected, with the NAT gateway decisions consistent;
  - an empty inventory after teardown.
- **The default VPC is not a test case.** IAM has no key for it on these actions. The code's
  protection is shown offline (`tests/test_f12_nat_endpoint.py`).

### 4.3 Safety, teardown and stop

- **The ledger.** Every destructive call names an ID from this run's ledger, inside this run's
  VPC. A default VPC, an unknown VPC, or any VPC the run did not create is refused before the
  call (the `Guard`; tested, including a planted foreign ID).
- **Teardown.** It runs in `finally`, as the operator, on the ledger only:
  1. the remaining endpoints;
  2. the NAT gateway, waited to `deleted` (at most 15 minutes);
  3. the subnet;
  4. the VPC;
  5. the role (detach, delete the inline policy, delete).

  A guard refusal is recorded and the teardown continues. Then an inventory by the run's
  deployment tag, plus the role.
- **Limits.**
  - The NAT gateway lives at most 30 minutes (`--max-nat-minutes`, 5 to 30); past that, the run
    stops and tears down.
  - No SDK retry. Polling is bounded: 120 s for the role to propagate, 600 s for the NAT gateway
    to become available.
  - The script refuses to start without `--confirm F12`, with a custom AWS endpoint set, or
    without the operator's Identity Center session.
- **Exit codes.**
  - 0: all as expected, nothing left.
  - 2: a case differs or is inconclusive, or the run stopped; teardown done.
  - 3: teardown incomplete. **CRITICAL: stop, report, no automatic recovery.**
  - 4: refused before creating anything.
- **Tests (moto, offline), 11 in `tests/test_f12_dryrun.py`:**
  - the full run (15 cases, empty inventory, no account ID or ARN in the report);
  - an unexpected allow;
  - teardown after a failure at creation, at assume and in the cases;
  - the NAT lifetime limit;
  - the guard, including a refusal inside teardown that does not stop the rest;
  - the non-operator refusal;
  - CLI refusals, including a custom endpoint;
  - one attempt per call.
- **Duration:** about 15 to 20 minutes, mostly the NAT gateway's creation and deletion.
- **Cost:** about USD 0.05.

## 5. Watchdog dry-run rehearsal (document 21, section 9, criterion 4)

- **Read-only check (done 2026-12-12).** `pdr-watchdog` is `Active`, arm64, 120 s, 256 MB. Its
  environment holds only `PDR_REGISTRY_URI`: no mode (so dry-run) and no alert topic. The
  schedule is `DISABLED`.
- **The call.** One manual invocation by the operator (`lambda:InvokeFunction`) with an empty
  event. The schedule stays disabled. The mode is not changed.
- **Expected, from the code.** The registry holds no deployment, so `run` iterates nothing:
  - no lease read or write;
  - no destructive call;
  - no SNS message (no topic, and nothing selected);
  - the result `{"mode": "dry-run", ...}` with empty selections, also in the function's log.
- **Stop:** any lease write, any error, any mode other than `dry-run`.
- **Evidence:**
  - the sanitized result;
  - the log line;
  - the version read-back, which must be unchanged;
  - CloudTrail: no write by the watchdog role.
- **Not shown:** behavior with an active deployment. That is criterion 5, a dry run during the
  C1 window, under the C1 authorization.
- **Cost:** one invocation of about 1 s, under USD 0.0001.

## 6. Totals for O-1

| | Estimate |
|---|---|
| Duration | about 45 to 60 minutes wall time: the activation merge and its CI (about 10), A2 (5), F-12 (15 to 20), the watchdog (2), read-backs and records (15) |
| Cost | under USD 0.06 (the NAT gateway hour, then requests); **ceiling USD 0.10** |
| Owner's interventions | one: the merge of the activation pull request (no environment approval: cleanup has no reviewer by design) |

**Stop for the whole block:**
- any CRITICAL;
- an unexpected allow or write;
- a residual resource;
- a `held` lease;
- a cost reading above the ceiling.

No recovery operation is attempted without a new authorization.
