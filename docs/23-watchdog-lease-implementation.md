# 23. Watchdog lease integration: implementation record (offline)

Status: **implemented offline (D-79, D-80, 2026-12-11). Not applied, not deployed, not enabled.**
The schedule stays `DISABLED`. The mode stays dry run: no code path or variable sets `act`.

This document records what was built against [document 21](21-watchdog-lease-integration.md)
(A-72 to A-76 and the conditions of D-79), what remains, and what the change does to the
guardrails plan. AWS spend: USD 0.00.

## 1. What changed

| File | Change |
|---|---|
| `lifecycle/pdr_lifecycle/watchdog.py` | Lease protocol, activity signals, protected set, action and time limits, dry-run intents |
| `infra/terraform/modules/iam-guardrails/main.tf` | W1 and W2 on the watchdog's inline policy (not applied) |
| `infra/terraform/modules/iam-guardrails/tests/iam-guardrails.tftest.hcl` | 8 assertions and 1 run for W1 and W2 |
| `tests/test_watchdog_lease.py` (new) | 33 tests: protocol, signals, concurrency, failure, code/policy cross-check |
| `tests/test_lifecycle.py`, `tests/test_watchdog_handler.py` | Existing tests updated to run under the lease, plus fake-cloud tests for permanent resources and a running execution |
| `tools/checks/lease_mutations.py` | 18 watchdog mutations (code, and the code/policy cross-check) |
| `tools/checks/iam_mutations.py` | 6 W1 and W2 mutations (deployment-ID condition, wider actions, permanent deny, default-VPC deny, `StopExecution`, any state machine), run against `terraform test` |

## 2. Per invocation, per registered deployment

1. **Reads only** (no lease write):
   - default VPCs;
   - inventory of the four services;
   - selection: registry, tags, own `pdr:expires-at` passed, not stopping, not protected;
   - if anything is selected: the activity signals.
2. **Stop here, without writing the lease,** when any of these holds:
   - nothing is selected;
   - a read failed (alert `read-failed`);
   - there is activity (alert `expired-but-active`).

   A dry run against a registry with no expired deployment therefore leaves every lease
   untouched (act criterion 4 of document 21, section 9).
3. **Take the lease.** The watchdog holder has `max_runtime_s` 120 (the Lambda timeout), TTL 300 s
   and safety 60 s. It uses `Lease.acquire` with no external check: the watchdog has no GitHub token.
   - *Busy and valid:* `expired-but-held`.
   - *Expired, but its holder's runtime bound has not passed:* `stale-lease`. **Expiry alone is never proof.**
   - *Corrupt:* `lease-corrupt`, and the object is never overwritten.
   - *Unreadable or unwritable:* `lease-unavailable`.
4. **Under the lease,** assess again (the authoritative pass). A change since step 1 blocks.
5. **For each selected resource:**
   1. check the action limit (25 a invocation) and the time reserve (20 s before the Lambda deadline);
   2. write an intent on the lease (`min_remaining_s` 60). In a dry run it is `dry-run: <action> <resource>`;
   3. only in act mode, make the call.

   A failed intent write stops every later call for the deployment, including an outcome that is
   unknown (`LeaseUnavailable`). It is never retried.
6. **Release** with the outcome: `watchdog: <n> actions, <m> errors` or `watchdog dry run: <n> would act`.
   - A failed release raises an alert. The lease then expires after 300 s, and is provably inactive
     180 s after its last write.
7. **Never write the registry.** A cost reduction is not an audited-clean deployment, and the report says so.

## 3. Conditions of D-79 and where they are met

| Condition | Where | Test |
|---|---|---|
| A-72 expiry plus safety plus verifiable proof, atomic acquisition | `lease.acquire` (conditional create or `If-Match`), runtime proof only | tests 3, 5, 17, 18 |
| A-72 ownership check before every destructive call | `lease.intent` (conditional write) right before each call | test 15, mutation `watchdog-no-intent-before-call` |
| A-72 fencing window documented | section 5 | — |
| A-73 any positive signal blocks | `assess`: running execution, task started within the window, task starting, task with no start time | tests 10 (four cases) |
| A-73 read failure, missing permission, incomplete paging, unavailable signal: fail closed with an alert | default VPCs, inventory errors, Step Functions errors; `_all_pages` refuses a repeated pagination token | tests 9, 10 |
| A-73 ECS window configurable, justified, tested | `ECS_WINDOW_S` 900, `PDR_WATCHDOG_ECS_WINDOW_S` within 300..3600; outside the bounds the handler refuses | `test_10_the_ecs_window_is_configurable_within_bounds`, `test_handler_refuses_a_bad_window` |
| A-73 a stuck execution raises an alert, never a deletion | `expired-but-active`; no Step Functions write (W3 deferred) | `test_a_running_execution_blocks_every_action` (fake cloud), `tftest` W3 assertion |
| A-74 W1: six actions; conditions confirmed; project, deployment, region and permanent protections | section 4 | `tftest` (8 assertions), `PolicyCrossCheckTest` |
| A-74 W2: only the needed reads, scoped where supported, `Resource "*"` documented, full paging | section 4 | `PolicyCrossCheckTest.test_w2_reads_match_the_code` |
| A-75 staged activation; no dependency on C1 | unchanged: document 21, section 9. This change is the first stage (offline implementation and validation) | — |
| A-76 disabling the schedule does not stop a running invocation | section 6 | — |
| No concurrency with campaign or cleanup | one lease per deployment; the watchdog waits for any valid holder | tests 6, 7, 13, 14 |
| External and permanent resources protected | `cleanup.protected_reason` plus the IAM deny | test 11, fake-cloud test |
| Lease loss stops actions | `break` on any intent failure | tests 15, 16, mutation `watchdog-continues-after-lease-loss` |
| Asynchronous operations | resources in `deleting` or `STOPPED` are not selected again; a call is made once | test 13 |
| Residuals recorded | `left_to_destroy`, `protected`, `invalid_expiry` in the report | — |

**Results (measured, 2026-12-11, local):**
- `tests.test_watchdog_lease`: 33 tests OK;
- the standard-library suite: 483 tests OK, 131 skipped; with development dependencies (moto): 483 OK, 29 skipped (258 s);
- the watchdog mutations: 18 of 18 detected, and 46 of 46 in `lease_mutations.py`;
- the six W1/W2 IAM mutations, plus the two existing ones whose text they share: 8 of 8 detected;
- `tools/terraform/check.sh`: clean (iam-guardrails `terraform test` 21 of 21);
- race tests 13 and 14: 30 repetitions, all passed.

## 4. IAM: W1 and W2 against the Service Authorization Reference

The source is the reference's machine-readable form (`servicereference.us-east-1.amazonaws.com`,
fetched 2026-12-11). For the five services it shows modification dates between 2026-10-21 and
2026-12-11.

| Action | Resource type | `aws:ResourceTag/${TagKey}` | `ec2:Vpc` / `rds:Vpc` |
|---|---|---|---|
| `ecs:StopTask` | task | yes (also an action key) | — |
| `rds:DeleteDBInstance` | db | yes | `rds:Vpc` listed (value format not verified: not used) |
| `ec2:DeleteNatGateway` | natgateway | yes | recorded "yes" on 2026-12-11; **not listed** in the official reference (2026-12-12, F-12) |
| `ec2:DeleteVpcEndpoints` | vpc-endpoint | yes | no |
| `elasticloadbalancing:DeleteLoadBalancer` | loadbalancer (app, net, gwy) | yes (also an action key) | — |
| `ec2:ReleaseAddress` | elastic-ip | yes | no |
| `states:ListStateMachines` | none | no condition key | — |
| `states:ListExecutions` | statemachine (required), maprun | yes on statemachine | — |
| `states:ListTagsForResource` | statemachine, activity | yes | — |

**W1** (`DestroyTaggedOnly`):
- the six actions only (it had eighteen);
- condition `local.campaign_tagged`: the project tag, a deployment ID (`Null` false) and `aws:RequestedRegion` us-east-1, the same condition as G1 on the campaign roles;
- new `DenyPermanentRemoval` on the same six actions for `pdr:lifecycle = permanent`;
- new `DenyDefaultVpcContents` for `ec2:DeleteNatGateway` with `ec2:Vpc` in the default VPCs. It is present only when the account has one.

Endpoints and addresses have no `ec2:Vpc` key. The code keeps them out: `protected_reason` reads each
endpoint's VPC.

**Correction (F-12, 2026-12-12).** `DeleteNatGateway` has no `ec2:Vpc` key either (official
reference; the M-pre simulation showed the deny had no effect, scenario W12). `DenyDefaultVpcContents`
stays as a static layer with no effect shown. NAT gateways and endpoints are protected by six tag
denies and by the code: a known VPC of the deployment, not a default VPC, and the registry's name
prefix, fail closed ([record](evidence/v0.8.0/f12-nat-endpoint-protection.md)).

**W2:**
- `ActivityList` grants `states:ListStateMachines` on `Resource "*"`, because it has no resource type. Condition: region.
- `ActivityRead` grants `states:ListTagsForResource` and `states:ListExecutions` on state machines named `pdr-*` in us-east-1. Conditions: the project tag and region.
- No Step Functions write (W3 deferred).

**Not applied.** "No IAM change" (D-80) holds: this is Terraform source and offline tests only.
**W4** (conditional-write keys on the lease statement) is still pending.

**Level of evidence:** reading of the reference plus offline `terraform test`.
- No IAM simulation of W1 or W2 has run (the M-pre of 2026-12-11 simulated the previous policy).
- A level-M run of the new policy needs a new read-only authorization, like M-pre.
- Simulation is not effective authorization (document 20).

## 5. Fencing window (A-72)

AWS service APIs accept no fencing token. The window is bounded:
- every call follows an intent write that left at least 60 s of local validity;
- the TTL seen by others is 300 s, plus a 60 s skew allowance;
- a takeover also needs the runtime bound: the last write plus 120 s plus 60 s;
- the Lambda timeout (120 s) ends the process.

A call made after a takeover would need a clock error above 60 s between the actors. It cannot be
excluded by design; it is a stated limit.

## 6. Limits

- **Disabling the schedule** (A-76, document 21, section 12) stops future invocations only. An
  invocation already running ends within 120 s, and may make calls until then. Afterwards, read the
  lease of each registered deployment.
- **moto** reports no `startedAt` for ECS tasks. In the fake-cloud tests the tasks are dated before
  the window. An undated task in AWS counts as activity (fail closed).
- **Test 20** (the lifecycle-simulation scenario `watchdog`) is built; see section 8.
- **`rds:DeleteDBInstance` with `DeleteAutomatedBackups`:** whether RDS needs a further
  permission stays unconfirmed (document 20, level M or C).
- **No GitHub check:** after a dead campaign the watchdog waits for the campaign's runtime bound
  (registry expiry plus 15 minutes) and never less.

## 7. Effect on the guardrails plan (plan control)

The plan of 2026-12-11 (`6334336`, 6 to add, 7 to change) is **stale once this change merges**:
- the Lambda package changes. Of the eight sources only `pdr_lifecycle/watchdog.py` differs, with SHA-256 prefix `775e9f85…` before and `847dec2b…` after;
- the watchdog's inline policy changes (W1, W2).

The sources that make the package are every file under `lifecycle/` except `pdr_lifecycle/fake.py`
and caches (`archive_file` in `modules/budget-guardrails`). A change to any of them changes
`source_code_hash`, so it needs a new plan.

**Recommendation:** do not apply the 6334336 plan. After this change merges, make one new plan and
review it: guardrails, W1 and W2, and the new package, with the schedule still disabled and the
mode dry-run. Then run a new level-M simulation, and apply only under a separate authorization.
Applying first and again after the merge gives two IAM changes and two package uploads for no gain:
- the watchdog is disabled either way;
- C1 is blocked by other gates (document 19, section 8).

## 8. Test 20: the watchdog on an abandoned campaign (simulation)

Added 2026-12-11. `tools/lifecycle/simulate.py STAGE --scenario watchdog` runs the scenario on the
fake cloud (moto), offline. The test is
`tests/test_lifecycle_simulation.py::test_20_watchdog_on_an_abandoned_campaign`, and the
`lifecycle` workflow offers it as a choice.

The setup:
- The campaign holds a lease with the controller's parameters (TTL 8,700 s since B2, D-89, 7,200 s before; safety 600 s, maximum
  runtime of 24 h + 900 s).
- Its benchmark fails, and its destroy never runs.
- Its resources expire 24 h after deployment.
- The watchdog stage runs the real `watchdog.run` in mode `act` against the fake cloud, on a
  simulated clock, one invocation per row:

| Probe | Simulated time | Expected and shown |
|---|---|---|
| P1: nothing expired | +1 h | no selection, no lease write |
| P2: lease expired, owner not proven gone | +24 h 5 min | `stale-lease` alert; no takeover, no call, no lease write |
| P3: running Step Functions execution | +25 h | `expired-but-active`; no lease write |
| P3: undated ECS task (moto) | +25 h | `expired-but-active` (fail closed); no lease write |
| P3: Step Functions unreadable | +25 h | `read-failed`; no lease write |
| P4: lease lost during recovery | +25 h | takeover from the campaign (runtime bound elapsed), one call. The call stalls for 400 s, and an emergency cleanup takes the lease over (the watchdog's own bound elapsed). The next intent fails: `lease-lost`, no later call |
| P5: recovery | +27 h | the remaining hourly charges (an RDS instance and interface endpoints) removed; lease released |
| Asynchronous completion | +27 h | the charged set is polled, with a bound of 3, until nothing is charged or in progress; anything left goes to the emergency cleanup |
| P6: idempotency | +28 h | no selection, no lease write |

After the watchdog stage:
- **Exposure:** USD 0.13 an hour in the watchdog's kinds before (cost meter, list prices,
  estimate), 0 after.
- **The registry still says `active`.** The watchdog never writes it.
- **The residuals** go to the emergency cleanup (the `cleanup.yml` stage code): VPC, subnets,
  security group, buckets, cluster, task definitions, state machines, log groups, secret.
- **`audited-clean`** comes only from the cleanup's verify. The independent audit agrees, and the
  foreign resources (another deployment's NAT gateway, RDS instance and buckets) are intact.

Limits of the simulation:
- moto completes deletions at once, so the asynchronous path (a `deleting` state) is exercised by
  the polling code but not observed.
- moto records no task start time: the scenario leaves no task running, and stopping tasks is
  covered by tests 1 to 19.
- The C1 smoke profile has no load balancer, NAT gateway or Elastic IP, so neither does the
  scenario.
- This is not evidence of AWS behaviour. Act mode in AWS stays unauthorized (D-79).

