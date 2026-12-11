# 21. Watchdog: lease integration and act-mode activation (proposal)

Status: **proposal for the owner's approval (A-72 to A-76). Nothing in this document is
implemented, applied or activated.** The watchdog stays deployed with its schedule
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
| cleanup (built) | 3600 (execute 2700 s timeout plus margin) | 600 s | 180 s | every 120 s during `terraform destroy` |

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

## 13. Decisions requested

| ID | Decision | Recommendation |
|---|---|---|
| A-72 | Lease integration as in section 3 (holder parameters, per-invocation protocol) | approve |
| A-73 | Abandonment rule and activity signals of section 4 | approve |
| A-74 | IAM changes W1 (narrowing) and W2 (Step Functions reads); W3 deferred; W4 to evaluate | approve W1 and W2 for offline implementation; apply under a separate authorization |
| A-75 | Dry-run strategy and act-mode criteria of section 9 | approve |
| A-76 | Emergency disable procedure of section 12 recorded in document 19, section 10 | approve |
