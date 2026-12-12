# 21. Watchdog: lease integration and act-mode activation (proposal)

Status: **A-72 to A-76 approved with conditions (D-79, 2026-12-11; section 16). Offline
implementation authorized (D-80); nothing applied or activated.** The watchdog stays deployed with its schedule
`DISABLED` and its handler in dry-run (no `PDR_WATCHDOG_MODE` is set). Its act mode is a C1 gate
(document 19, section 8, gate 3). AWS spend for this proposal: USD 0.00.

Figures are labelled **measured** (from the repository or the guardrails plan of 2026-12-11),
**estimate** (gross list prices from `cost/prices.us-east-1.json`, no free tier, no credits) or
**hypothesis**.

## 1. What exists (measured, repository at `bbf9703`, PR #12)

| Item | State |
|---|---|
| Handler | `lifecycle/pdr_lifecycle/watchdog.py`. Hourly; reads the registry; selects only resources whose `pdr:project` and `pdr:deployment-id` name a registry entry, and whose own `pdr:expires-at` has passed; acts only on the hourly charges of ADR 0008 (ECS tasks, RDS instances, NAT gateways, interface endpoints, load balancers, Elastic IPs); mode `act` only when `PDR_WATCHDOG_MODE=act` |
| Lambda | `pdr-watchdog`, python3.12, arm64, 256 MB, timeout 120 s; reserved concurrency optional (D-75) |
| Schedule | `pdr-watchdog-hourly`, state from `watchdog_enabled` (applied: `DISABLED`) |
| IAM (`pdr-watchdog-policy`) | inventory reads (EC2, RDS, ECS, ELB, tagging API); `s3:GetObject` on the registry; `s3:GetObject` and `s3:PutObject` on `leases/*` (A-71, applied in the guardrails root but **not yet used by the handler**); `DestroyTaggedOnly` (18 actions under the `pdr:project` and region conditions); own logs; `sns:Publish` on `pdr-*`; `cloudwatch:PutMetricData` in `PDR/Watchdog` |
| Lease library | `lifecycle/pdr_lifecycle/lease.py` (PRs #11 and #12): conditional writes, generation as fencing token, intent writes, takeover only with expiry **and** a proof of inactivity, logical release |

**Gap today:** the handler takes no lease. Act mode now could race a campaign's destroy or the
emergency cleanup. This proposal closes that gap before any activation.

## 2. Design principles

1. **The watchdog is a cost cap, not a cleanup.** It removes only expired hourly charges. Every
   other removal stays with `terraform destroy`, `cleanup.yml` and break-glass.
2. **Holding the lease is necessary, never sufficient.** The tag, registry and expiry selection
   rules still apply to every resource.
3. **Expiry never authorizes alone** (D-77). Neither the lease's expiry nor a resource's
   `pdr:expires-at` lets the watchdog take over a lease held by another actor.
4. **It fails closed.** Any doubt (unreadable lease, listing error, S3 unavailable, unknown
   status) means no destructive call for that deployment in that invocation, and an alert.

## 3. Lease integration (A-72)

### 3.1 Holder parameters

| Holder | `max_runtime_s` | TTL | Safety | Heartbeat |
|---|---|---|---|---|
| watchdog | 120 (the Lambda timeout, platform-enforced) | 300 s | 60 s | none: one invocation is shorter than the TTL; an intent write precedes every action and renews the lease |
| campaign (to be built with `campaign.py`) | seconds from acquisition to the deployment's `expires_at`, plus 900 s | 1800 s | 300 s | every 600 s from each job that holds it |
| cleanup (built) | 2700 (the execute job's 45-minute timeout, `EXECUTE_TIMEOUT_S`; corrected from 3600, 2026-12-11) | 600 s | 180 s | every 120 s during `terraform destroy` |

The campaign's `max_runtime_s` ties the protocol to the cost cap: once the deployment is past
its `expires_at` (plus 15 minutes) and its lease has not been renewed, the runtime proof holds
and the watchdog may take over. A campaign that is still renewing its lease is never taken over,
whatever the clock says.

### 3.2 Per deployment, per invocation

1. Read the registry; skip entries that are not `active` or `destroyed`.
2. Read the lease (`lease.read`).
   - **Absent or released:** acquire (`If-None-Match: *` or `If-Match`).
   - **Held by another actor and not expired:** skip; record `busy`.
   - **Held and expired:** take over only if `proven_inactive_by_runtime` holds (the holder's
     `renewed_at + max_runtime_s + 60 s` has passed). The watchdog has no GitHub token and does
     not ask GitHub (section 6.1). Otherwise skip, with alert `stale-lease`.
   - **Unreadable or another schema:** skip, with alert `lease-corrupt`. Never overwritten.
3. List the deployment's resources (inventory, its four services).
4. Select as today (tags, registry, own `pdr:expires-at` passed, not already stopping).
5. For each selected resource: `lease.intent("<action> <resource key>", min_remaining_s=60)`,
   then the call. A `LeaseLost` or `LeaseUnavailable` stops every later call for this deployment.
6. Release with outcome `watchdog: <n> actions, <m> errors`.

A takeover leaves the previous holder's lease history in the object (20 transitions). The
watchdog's run ID is the Lambda request ID.

### 3.3 Interaction with the other holders

| Situation | Watchdog |
|---|---|
| A campaign job renewing its lease, resources past `pdr:expires-at` | skips (`busy`) and alerts `expired-but-held`: the owner decides (cancel the run; its `if: always()` destroy runs) |
| A campaign cancelled or crashed, lease not renewed for `max_runtime_s` + 60 s | takes over, acts on expired hourly charges, releases |
| A cleanup run holding the lease | skips: the cleanup is removing the deployment |
| The cleanup arrives while the watchdog holds the lease | the cleanup's acquire fails with `LeaseBusy` until the watchdog releases (at most 120 s plus TTL 300 s if the invocation died): `cleanup.yml` is rerun |
| Two watchdog invocations (no reserved concurrency, D-75) | the conditional create lets one win; the other skips |

## 4. Abandoned campaigns and real activity (A-73)

A deployment is **abandoned** for the watchdog only when all of these hold:

1. its registry entry is `active` or `destroyed`;
2. the resource's own `pdr:expires-at` has passed;
3. the lease is absent, released, or held and proven inactive by its runtime bound (3.2);
4. **no activity signal** in the deployment, read in the same invocation:
   - no Step Functions execution `RUNNING` on a state machine tagged for the deployment;
   - no ECS task started in the last 15 minutes (`startedAt`);
   - no lease renewal in the last `max_runtime_s` (already in 3).

Signal 4 needs read access to Step Functions (section 7, change W2). Without it, only signals
1–3 apply. An activity signal on an expired deployment never blocks forever: the watchdog alerts
`expired-but-active` every invocation and the owner decides.

**False-positive protection:**

- Nothing is selected without its own valid `pdr:expires-at`; a missing or invalid tag is an
  alert, never an action (as today).
- `pdr:lifecycle = permanent`, the protected names of document 19 (state bucket, `pdr-watchdog*`,
  `pdr-guardrails-*`, `pdr-github-*`, `pdr-boundary`) and default VPCs are never selected. The
  watchdog's IAM already requires `pdr:project` on every delete; this adds the same protected-set
  function the cleanup uses (`cleanup.protected_reason`).
- A listing error in any of the four services stops all actions for that deployment.
- The dry-run report (section 9) runs for at least one full C1-like rehearsal before act mode.

## 5. Failure handling

| Failure | Behaviour |
|---|---|
| Partial deploy (some resources never created) | only what exists and is expired is acted on; the rest is absent |
| Partial destroy (Terraform stopped mid-way) | the remaining hourly charges are acted on once the campaign lease is proven inactive; non-hourly leftovers stay for `cleanup.yml` |
| Cancelled or interrupted campaign | covered by the runtime proof (3.1) |
| S3 unavailable (registry or lease) | no action this invocation; alert; retried by the next hourly invocation |
| Lease lost mid-invocation | no later call; the actions already issued are listed in the report as `in_flight` |
| One delete fails | the error is recorded, the next resource is tried (as today), the lease is still released |
| Lambda timeout (120 s) | the platform stops the process; the lease expires after 300 s and is provably inactive 180 s later (runtime 120 s + skew 60 s) |
| Asynchronous deletions (RDS `deleting`, NAT gateway `deleting`, endpoint `deleting`) | `SKIP_STATES` already excludes them; the next invocation sees them gone or still deleting and does not call again |
| Throttling | the SDK's default retries only; a call still throttled is an error for that resource, never a reason to skip the lease |

**Execution limits:** one invocation per hour; at most one deployment active at a time
(preflight rule); at most 25 destructive calls per invocation (a hard stop, alert
`action-limit`); no retry inside an invocation beyond the SDK's.

## 6. Limits stated

### 6.1 No GitHub check from the Lambda

The watchdog does not hold a GitHub token. Adding one would need a secret, outbound access to
GitHub and a new trust decision, for little gain: the runtime proof already bounds a dead
holder. **Consequence:** the watchdog waits `max_runtime_s + 60 s` after the last renewal,
never less, even when GitHub already shows the run finished. For the campaign that is at most
the deployment's `expires_at` plus 16 minutes.

### 6.2 Fencing

As in the cleanup: AWS service APIs accept no fencing token. The window between the intent
write and the call is not zero. With TTL 300 s and `min_remaining_s` 60 s, a watchdog paused for
more than 60 s after its intent write could still issue one call after losing the lease. The
Lambda's 120 s timeout bounds the pause.

### 6.3 IAM cannot require conditional lease writes

The watchdog's `s3:PutObject` on `leases/*` is not conditioned on `If-Match` or `If-None-Match`.
S3 has documented condition keys for conditional writes; whether they apply to this use **was
not confirmed** in the Service Authorization Reference and is left as hardening item W4.

**Measured on real S3 (A1a, 2026-12-12).** Conditional create and renewal behave as the
protocol assumes (412 on an existing key and on a stale ETag). S3 refused `If-Match: *` on
PutObject with `501 NotImplemented`; the documentation states only that `If-Match` expects an ETag
and `If-None-Match` expects `*`. The lease code never sends either form
([record](evidence/v0.8.0/a1a-lease-validation.md)). Resumed under D-84: S3 also refused
`If-None-Match: <ETag>` with 501. Each of ten two-participant contests had one winner, and the
loser got 412, never 409. `Lease.adopt` and `release` worked against real S3, and the deletions
were refused by W4 ([record](evidence/v0.8.0/a1a-resumption.md)).

## 7. IAM: is the applied policy enough? (A-74)

| Need | Applied today | Enough? |
|---|---|---|
| Lease read and conditional write | `s3:GetObject`, `s3:PutObject` on `leases/*` | **yes** |
| Registry read | `s3:GetObject` on the registry | **yes** (the watchdog never writes the registry) |
| Inventory of the four services | `ec2:Describe*`, `rds:Describe*`, `ecs:Describe*`, `ecs:List*`, ELB reads, tagging API | **yes** |
| ECS task activity (`startedAt`) | `ecs:DescribeTasks` | **yes** |
| Step Functions activity (signal 4) | none | **no**: change W2 |
| Hourly-charge actions | `DestroyTaggedOnly` | **yes**, and broader than needed: change W1 |
| RDS automated backups with `DeleteAutomatedBackups=True` | `rds:DeleteDBInstance` | **unconfirmed**: whether RDS asks for a separate permission is a level M/C row of document 20 |
| RDS-managed master secret | none for the watchdog | **unconfirmed** (document 20, gap G-b) |
| Alerts | `sns:Publish` on `pdr-*` | **yes** |

**Proposed changes (for approval; not applied, no Terraform edited):**

- **W1, narrowing (least privilege).** Reduce `DestroyTaggedOnly` to the six actions of
  `watchdog.ACTIONS`: `ecs:StopTask`, `rds:DeleteDBInstance`, `ec2:DeleteNatGateway`,
  `ec2:DeleteVpcEndpoints`, `elasticloadbalancing:DeleteLoadBalancer`, `ec2:ReleaseAddress`.
  The other twelve (`DeleteVpc`, `DeleteSubnet`, `DeleteSecurityGroup`, ...) are never called by
  the handler. Conditions unchanged. Tested by `terraform test` and a new mutation.
- **W2, read-only addition.** `states:ListStateMachines`, `states:ListExecutions` and
  `states:ListTagsForResource`, `Resource = "*"` where the reference allows no narrower resource,
  for the activity signal. Read only. To be checked against the reference before writing.
- **W3, not proposed now.** `states:StopExecution` would stop a running state machine that keeps
  starting tasks. It needs tag-condition support on the execution resource confirmed first. Until
  then a running execution is an activity signal and an alert, not an action.
- **W4, hardening to evaluate.** Conditional-write condition keys on the lease statement
  (section 6.3), only once confirmed in the reference.

None of these needs a new role, secret, environment or Checkov waiver.

## 8. Cost (estimate, gross list prices)

| Item | Typical | Worst case |
|---|---|---|
| Lambda compute, arm64, 256 MB, 730 invocations a month | 1 s each: 182.5 GB-s, USD 0.0024 | 120 s each: 21,900 GB-s, USD 0.29 |
| Lambda requests and Scheduler invocations | USD 0.0009 | USD 0.0009 |
| Lease and registry requests, one deployment registered (about 4 GET and 8 PUT an invocation) | USD 0.03 | USD 0.03 |
| Logs (under 0.05 GB) | USD 0.03 | USD 0.03 |
| Custom metrics | none (logs and SNS only; one custom metric would add USD 0.30 a month) | none |

`python cost/estimate.py --set G0-guardrails.watchdog_gb_seconds=21900` gives the whole
persistent guardrail stack at **USD 0.32 a month (0.41 with contingency)** in the worst case,
against **0.04 (0.05)** in the model's baseline. Both are within the project's USD 50. The
watchdog's purpose is to cap C1 within its USD 3.

## 9. Dry-run strategy and act-mode criteria (A-75)

**Dry run (now, and after each change):** the handler computes everything, takes and releases
the lease, and writes the intent records with operation `dry-run: <action>`, but makes no
destructive call. Its report lists `would_act`, `busy`, `stale-lease`, `expired-but-active`,
errors and the lease transitions.

**Act mode is enabled only when all hold** (each its own authorization):

1. A-72 to A-75 approved; the code of sections 3–5 merged with the tests of section 10 passing,
   including the mutation runs.
2. W1 and W2 applied through the guardrails root, with a drift-free plan afterwards.
3. Document 20 rows for the watchdog's actions validated at level M (IAM simulation) at least.
4. One dry-run invocation, manually triggered, against the registry with **no** active
   deployment: report clean, lease untouched (no deployment), cost about USD 0.00.
5. One dry-run invocation during the C1 rehearsal window: `would_act` empty while the campaign
   renews its lease; correct after its expiry.
6. The owner's explicit authorization to set `PDR_WATCHDOG_MODE=act` and `watchdog_enabled =
   true` (two Terraform variables, one apply).

## 10. Tests (offline, before any activation)

**Positive**

1. Absent lease: acquired, expired hourly charges acted on, released with the outcome.
2. Released lease: acquired without proof.
3. Campaign lease past `expires_at` + 15 min and not renewed: takeover by runtime proof, action,
   release; the history shows the takeover.
4. Dry run: intent records written, zero destructive calls.

**Negative (each asserts zero destructive calls)**

5. Campaign lease expired but renewed within its runtime bound: skip.
6. Campaign lease valid: skip, alert `expired-but-held`.
7. Cleanup lease valid: skip.
8. Corrupt lease object: skip, alert, object unchanged.
9. Listing error in one service: no action for the deployment.
10. Running Step Functions execution: no action, alert `expired-but-active`.
11. Unexpired, untagged, invalid-expiry, permanent, protected-name and foreign resources: never
    selected.
12. Action limit reached: stop at 25, alert.

**Concurrency and failure**

13. Two watchdog invocations at once: one acts, one skips (threads on the in-memory store).
14. Watchdog and cleanup racing for the lease: exactly one holds it; the other refuses.
15. Lease taken over between two actions: no later call.
16. S3 unavailable on read or write: no action, alert.
17. Ambiguous intent write (landed, response lost): adopted once, never twice.
18. Lambda timeout simulated mid-invocation: the next invocation takes over only after
    `120 + 60` s.

**Mutation (added to `tools/checks/lease_mutations.py`)**

19. Removing the lease read, the runtime proof, the activity check, the protected-set check or
    the action limit: each detected.

**Lifecycle simulation**

20. A `watchdog` scenario in `tools/lifecycle/simulate.py`: interrupted campaign, watchdog in
    act mode against the fake cloud, then `cleanup.yml` for the non-hourly remainder.

## 11. Acceptance criteria

1. Tests 1–20 pass offline; the mutation run detects every watchdog mutation.
2. No destructive call in any negative test; zero calls in dry run.
3. Ruff, `check_repo.py`, `tools/terraform/check.sh` (with W1 and W2) clean.
4. The schedule stays `DISABLED` and the mode `dry-run` until criterion 6 of section 9.
5. Spend for the implementation: USD 0.00.

## 12. Emergency disable

Any one of these stops the watchdog; the first is immediate and needs no deployment:

1. **Schedule off:** disable `pdr-watchdog-hourly` from the owner's break-glass session (the
   console, or `aws scheduler update-schedule`, which needs the schedule's full definition with
   `--state DISABLED`), then set `watchdog_enabled = false` so the next apply keeps it off. An
   invocation already running ends within 120 s.
2. **Mode off:** remove `PDR_WATCHDOG_MODE` (the handler defaults to dry-run).
3. **Hard stop:** set the function's reserved concurrency to 0 (break-glass only: the guardrails
   deny every GitHub role any change to `pdr-watchdog*`).

Afterwards: read the lease of each registered deployment; a lease left `held` by the watchdog
expires within 300 s and is provably inactive 180 s later. Record the event in the work log.

## 13. Decisions requested (decided: D-79, section 16)

| ID | Decision | Recommendation |
|---|---|---|
| A-72 | Lease integration as in section 3 (holder parameters, per-invocation protocol) | approve |
| A-73 | Abandonment rule and activity signals of section 4 | approve |
| A-74 | IAM changes W1 (narrowing) and W2 (Step Functions reads); W3 deferred; W4 to evaluate | approve W1 and W2 for offline implementation; apply under a separate authorization |
| A-75 | Dry-run strategy and act-mode criteria of section 9 | approve |
| A-76 | Emergency disable procedure of section 12 recorded in document 19, section 10 | approve |

## 14. W1 and W2 in detail (approved for offline implementation, D-79; not applied)

### 14.1 W1: narrow `DestroyTaggedOnly` to the six actions the handler calls

Conditions unchanged for every action: `aws:ResourceTag/pdr:project = payer-data-readiness`
and the region condition (`local.tagged` merged with `local.in_region`). `Resource = "*"` stays,
because the tag condition, not the ARN, is the scope. Whether each action's resource type
supports `aws:ResourceTag` must be re-read in the Service Authorization Reference before
implementation. Where it does not, the call is refused (fails closed) and the gap is recorded.

| Action | Why the watchdog needs it (hourly charge, ADR 0008) | Resource it acts on |
|---|---|---|
| `ecs:StopTask` | Fargate bills vCPU and memory per second while a task runs | a running task of a tagged campaign cluster |
| `rds:DeleteDBInstance` | the instance bills per hour; called with `SkipFinalSnapshot` and `DeleteAutomatedBackups` | a tagged campaign instance |
| `ec2:DeleteNatGateway` | a NAT gateway bills per hour plus data (the smoke profile has none; other profiles may) | a tagged campaign NAT gateway |
| `ec2:DeleteVpcEndpoints` | interface endpoints bill per hour per Availability Zone | a tagged campaign endpoint |
| `elasticloadbalancing:DeleteLoadBalancer` | a load balancer bills per hour | a tagged campaign load balancer |
| `ec2:ReleaseAddress` | a public IPv4 address bills per hour | a tagged campaign Elastic IP |

**Removed (12, never called by `watchdog.py`, no hourly charge of their own):**

- `ec2:DeleteSubnet`, `ec2:DeleteRouteTable`, `ec2:DisassociateRouteTable`;
- `ec2:DetachInternetGateway`, `ec2:DeleteInternetGateway`;
- `ec2:DeleteSecurityGroup`, `ec2:RevokeSecurityGroupIngress`, `ec2:RevokeSecurityGroupEgress`;
- `ec2:DeleteVpc`;
- `rds:DeleteDBSubnetGroup`, `rds:DeleteDBParameterGroup`;
- `ecs:DeleteCluster`.

**Recovery of interrupted campaigns.**

- **Unchanged:** the watchdog caps cost; the free leftovers (VPC, subnets, groups, cluster) are
  removed by `cleanup.yml` or break-glass, as today. The cleanup role is not touched by W1.
- **Order:** an Elastic IP attached to a NAT gateway cannot be released until the gateway is
  gone. The handler's release then fails for that address and succeeds in a later invocation,
  so it can take two or more invocations.
- **Outage of both GitHub and the owner:** the free leftovers remain until one of them is back.
  No charge accrues meanwhile.

**Tests (offline, to be written after approval):**

- negative (`terraform test`): the watchdog's removal statement holds exactly the six actions and
  the tag and region conditions; none of the twelve appears in any watchdog statement;
- cross-check (unit test): the actions in `watchdog.ACTIONS` equal the policy's removal actions,
  so the code and the policy cannot drift;
- mutation runs (added to `tools/checks/iam_mutations.py`):
  - add `ec2:DeleteVpc` back;
  - drop the tag condition;
  - drop the region condition;
  - widen `rds:DeleteDBInstance` to another action set.

  Each must be detected.

### 14.2 W2: Step Functions reads for the activity signal

| Action | Use | Narrowest resource (to confirm in the reference) |
|---|---|---|
| `states:ListStateMachines` | find the deployment's state machines | `*` (a list action, no resource type expected) |
| `states:ListTagsForResource` | keep only state machines tagged for the deployment | state machines named `pdr-*` in us-east-1 (resource type `stateMachine`) |
| `states:ListExecutions` (`statusFilter = RUNNING`) | a running execution is activity | state machines named `pdr-*` in us-east-1 (resource type `stateMachine`) |

All three are reads, in us-east-1 only (region condition), with no `Describe*` or `Get*`
wildcard. `StopExecution` is **not** part of W2 (W3, deferred).

**Why a running execution is a signal.** The campaign's state machines start the ECS tasks
(ADR 0008). A running execution means work in progress, and possibly tasks the watchdog would
stop only for the state machine to start again.

**When the signal is unavailable, incomplete or stale:**

| Case | Behaviour |
|---|---|
| W2 not applied (permission absent) | the handler does not call Step Functions at all (a configuration flag set with the policy). Signals 1–3 and ECS `startedAt` decide. The watchdog still acts after the runtime proof |
| `AccessDenied`, throttling, any error, or a page not fully read | activity is **unknown**: no action for that deployment this invocation, alert `activity-unknown`, retried next hour |
| Stale: a just-started execution not yet listed | covered by the 15-minute ECS `startedAt` signal and the lease renewal of the campaign holder |
| An execution stuck `RUNNING` (waiting forever) | never an automatic action; alert `expired-but-active` every invocation; the owner decides (stop it, or break-glass) |

**Tests:** running, succeeded, aborted and absent executions; an untagged or foreign state
machine with a running execution ignored; each error case leading to no action; mutation:
removing the activity check is detected.

## 15. Decision records A-72 to A-76 (as proposed; approved with the conditions of section 16)

### A-72: lease integration in the watchdog

- **Problem:** the handler takes no lease. In act mode it could act during a campaign deploy or
  a cleanup.
- **Alternatives:**
  - (a) the lease protocol of section 3;
  - (b) skip any deployment with a lease object at all (simpler; a dead holder blocks the cost
    cap forever);
  - (c) no lease, only resource expiry (D-77 forbids it).
- **Recommended:** (a).
- **Why:** it is the same audited library as the cleanup, with takeover only on a proof, and it
  never blocks forever.
- **Security:** exclusion with the campaign and the cleanup; the watchdog's IAM already allows
  only conditional writes on `leases/*`; the fencing window of document 19, 12.7 applies
  (bounded by the 120 s Lambda timeout).
- **Cost:** about USD 0.03 a month in S3 requests with one deployment registered (estimate).
- **Operations:** a busy or stale lease produces an alert, not an action.
- **Residual risk:** fencing window; S3 outage delays the cap by one hour per failed invocation.
- **Dependencies:** campaign side of the lease (gate 7 of document 19); A-73.
- **Acceptance:** tests 1–9 and 13–18 of section 10 pass; mutation run detects the removal of the
  lease read and of the runtime proof.

### A-73: abandonment rule and activity signals

- **Problem:** "expired" must not mean "abandoned" while work is still running.
- **Alternatives:**
  - (a) expiry, lease and runtime proof, no other signal;
  - (b) (a) plus ECS `startedAt`;
  - (c) (b) plus Step Functions running executions (W2);
  - (d) also ask GitHub (needs a token in the Lambda).
- **Recommended:** (c), with (b) as the fallback if W2 is not approved.
- **Why:** these are the signals readable without a new secret. (d) adds a credential and an
  outbound dependency for a gain the runtime proof already gives.
- **Security:** fewer false positives; no new credential.
- **Cost:** a few extra list calls an invocation, free.
- **Operations:** a stuck execution alerts hourly until the owner acts.
- **Residual risk:** a campaign with no visible activity but still needed (for example a manual
  pause) is treated as abandoned after its expiry plus the runtime bound. The expiry is the
  campaign's declared cost window, so this is by design.
- **Dependencies:** W2 (for (c)).
- **Acceptance:** tests 5, 6, 10 and 11; each activity signal suppresses action in its own test.

### A-74: IAM changes W1 and W2 (W3 deferred, W4 to evaluate)

- **Problem:** the watchdog's removal statement is wider than its code (12 unused actions). The
  activity signal needs reads it lacks.
- **Alternatives:**
  - (a) W1 and W2;
  - (b) W1 only;
  - (c) neither (keep the wider policy);
  - (d) W3 too (`StopExecution`) now.
- **Recommended:** (a), implemented offline after approval, applied in the same guardrails apply
  as G1 and G2 or a later one, each under its own authorization.
- **Why:** least privilege (W1); the signal (W2). (d) waits until tag-condition support on
  executions is confirmed.
- **Security:** W1 removes twelve destructive actions from an unattended identity; W2 adds three
  reads.
- **Cost:** none.
- **Operations:** free leftovers go to the cleanup paths, as today.
- **Residual risk:** condition-key support per action not yet re-read (fails closed if absent).
- **Dependencies:** a new guardrails plan from `main` (document 20, section 5).
- **Acceptance:** section 14 tests and mutations; a plan showing only the watchdog policy
  changing for W1 and W2.

### A-75: dry-run strategy and act-mode criteria

- **Problem:** act mode must be enabled on evidence, not on schedule.
- **Alternatives:**
  - (a) the six criteria of section 9;
  - (b) act directly after the offline tests;
  - (c) act only after C1.
- **Recommended:** (a).
- **Why:** each criterion checks a different failure (code, IAM, live lease behaviour), and the
  C1 rehearsal is in dry-run, so the watchdog is a validated cap **during** C1 (gate 3).
- **Security:** no destructive call before the evidence exists.
- **Cost:** dry-run invocations, about USD 0.00.
- **Operations:** two manual dry-run invocations and one apply to enable.
- **Residual risk:** dry run cannot show a real deletion's IAM decision (level C).
- **Dependencies:** A-72 to A-74, the apply of W1 and W2, level M rows for the watchdog.
- **Acceptance:** each criterion's evidence recorded; the owner's explicit authorization for the
  switch.

### A-76: emergency disable procedure

- **Problem:** the watchdog must be stoppable at once, independently of GitHub and Terraform.
- **Alternatives:**
  - (a) the three steps of section 12;
  - (b) Terraform only (slower; needs a plan and an apply).
- **Recommended:** (a).
- **Why:** disabling the schedule needs only the owner's console session and stops the next
  invocation.
- **Security:** only the owner's break-glass session can do it; the guardrails deny every GitHub
  role any change to the watchdog.
- **Cost:** none.
- **Operations:** recorded in the work log; Terraform brought back in line afterwards.
- **Residual risk:** an invocation already running finishes (up to 120 s); its lease expires by
  itself.
- **Dependencies:** none.
- **Acceptance:** the procedure in document 19, section 10, and here; rehearsed once in dry-run
  under its own authorization.

## 16. Conditions of the approval (D-79, owner, 2026-12-11)

These conditions take precedence over sections 3 to 15 where they differ.

1. **A-72.**
   - A takeover needs all of:
     - expiry;
     - the skew period;
     - **verifiable evidence** that the previous holder ended;
     - a conditional atomic write;
     - an ownership check before each new destructive call.
   - A configured timeout alone is not proof where the runtime does not guarantee the process is
     stopped. For a break-glass holder it is therefore never proof on its own (document 19,
     12.7).
2. **A-73.**
   - Any positive signal blocks.
   - Fail closed with an alert on:
     - a read failure or a missing permission;
     - incomplete paging;
     - inconsistent data;
     - an unavailable required signal.
   - The ECS window (15 min) is a setting, justified and tested.
   - A stuck running execution alerts only.
3. **A-74.**
   - W1: confirm condition-key support for each of the six actions. Keep the project,
     deployment, region and permanent-resource protections. No broad replacement without
     authorization.
   - W2: scoped reads, `"*"` only where documented as required, every page read, fail closed.
   - W3 deferred, W4 pending; nothing applied.
4. **A-75.**
   - Stages:
     1. offline implementation;
     2. offline validation;
     3. deployment disabled or in dry-run;
     4. an authorized operational rehearsal;
     5. evidence review;
     6. explicit act-mode authorization.
   - No circular dependency with C1: the dry-run rehearsal must not need C1. It is a
     preliminary controlled rehearsal, or an initial C1 stage without unprotected resources.
5. **A-76.**
   - The procedure covers:
     - blocking new invocations;
     - finding running ones;
     - blocking new destructive calls where possible;
     - asynchronous operations already accepted;
     - the audit;
     - resuming;
     - who authorizes.
   - Disabling the schedule does not stop a running invocation.

