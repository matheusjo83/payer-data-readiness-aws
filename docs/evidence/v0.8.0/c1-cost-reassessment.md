# C1 cost reassessment (D-80, item 13)

Status: **estimate, 2026-12-11.** Gross list prices from `cost/prices.us-east-1.json`, computed with
`cost/estimate.py` (`--set` what-if runs). No campaign was run; no figure here is measured. The
allocations are those of D-72: USD 3 for C1, inside the project's USD 50.

## 1. The baseline

The model's C1 scenario (`cost/cost-model.json`, `C1-smoke`):
- **two complete lifecycles**: preflight, deploy, a 1x smoke pipeline, export, destroy and audit;
- 6 infrastructure hours;
- 2 hours of busy databases (2 × db.t4g.small);
- 1 pipeline-task hour (4 vCPU, 16 GB) and 1 utility-task hour;
- 5 GB of images.

| | USD |
|---|---:|
| Subtotal | 1.66 |
| Contingency (30 %) | 0.50 |
| **Total** | **2.16** |
| Allocation | 3.00 |

The USD 2.26 quoted in document 17, section 13 adds a Cost Explorer cap: 10 requests at
USD 0.01, so USD 0.10. The guardrail stack (USD 0.05 a month with contingency) is outside the
campaign allocation.

## 2. What the baseline already covers, and what it does not

| Item | In the 2.16? | Note |
|---|---|---|
| Provisioning and destruction time (RDS create and delete are the slow parts) | yes, within the 6 h | NAT gateway, ALB and RDS bill from creation, so a slow apply costs idle hours |
| Asynchronous deletions (RDS, NAT, endpoints still `deleting`) | partly | RDS bills until deleted; the cleanup's `wait_gone` waits up to 15 min |
| The guardrails (lease, registry, heartbeats) | yes, negligible | a few hundred S3 requests: below USD 0.01 |
| Retries | **no** | a third lifecycle is not in the model |
| A residual left after destroy | **no** | priced by idle hours, section 3 |
| Cost Explorer reconciliation (0.8-05) | no; capped at USD 0.10 in the 2.26 | USD 0.01 per API request |
| The image registry (A-81) | **no**, it is monthly | at most USD 0.20 a month (two pipeline releases at the measured 1.0 GB uncompressed; document 26); outside the C1 allocation |

## 3. Sensitivity

Idle infrastructure (RDS, NAT, ALB, endpoints) costs about **USD 0.08 an hour before contingency
(0.10 with it).** Activity (database and task hours) adds more.

| Scenario | Changed parameters | Subtotal | Total | Within USD 3 |
|---|---|---:|---:|---|
| Baseline | — | 1.66 | 2.16 | yes |
| Slow provisioning and cleanup | infra_hours 8 | 1.81 | 2.36 | yes |
| Idle up to 12 h, same activity | infra_hours 12 | 2.12 | 2.76 | yes |
| Idle up to 14 h, same activity | infra_hours 14 | 2.28 | 2.96 | yes, at the limit |
| One retry: a third partial lifecycle | infra_hours 10; task hours 1.5 each; busy_db_hours 3 | 2.36 | **3.06** | **no** |
| A stuck run | infra_hours 12; task hours 2 each; busy_db_hours 4; log_gb 0.6 | 3.05 | **3.96** | **no** |
| Abandoned for a day (watchdog disabled) | infra_hours 24; task hours 2 each; busy_db_hours 4 | 3.82 | **4.97** | **no** |

**Commands, for repetition:**
```
python cost/estimate.py --set C1-smoke.infra_hours=14
python cost/estimate.py --set C1-smoke.infra_hours=10 --set C1-smoke.pipeline_task_hours=1.5 \
    --set C1-smoke.utility_task_hours=1.5 --set C1-smoke.busy_db_hours=3
```

## 4. Conclusions and rules proposed for the C1 authorization

1. **The USD 3 holds for the planned two lifecycles, even with 8 hours of slow provisioning.**
   - The margin is USD 0.84 against 2.16, or 0.74 against 2.26 with the Cost Explorer cap.
   - That is about 7 to 8 idle hours.
2. **A retry does not fit.** A third lifecycle (a failed deploy redone) exceeds USD 3. Proposed
   rule:
   - at most the two planned lifecycles;
   - if the first lifecycle takes more than 5 hours of infrastructure time, the second is
     dropped;
   - a retry needs a new authorization.
3. **Abandonment is the main financial risk.** The watchdog stays disabled (D-79, A-75). So a
   deployment left after a lost runner is removed only by `cleanup.yml` or by break-glass.
   - Within about 8 idle hours of the planned end, the allocation holds.
   - After that, each hour costs about USD 0.10.
   - The controller's cost guard (document 22) stops new work at 90 % of the allocation (by
     elapsed time). It cannot stop spend already committed.
4. **Alerts are not a hard cap.** AWS Budgets alerts arrive with a delay, and Cost Explorer data
   lags by up to a day. Neither stops resources. The protections are:
   - the controller's time-based guard;
   - destroy and audit;
   - the owner's cleanup;
   - later, the watchdog in act mode.
5. **Project total.** The planned campaigns add up to:
   - USD 29.54 for C1 to C4, sensitivity lines excluded;
   - USD 29.94 with the Cost Explorer caps (document 17, section 13);
   - with USD 15 of reserve. The guardrails with the A-81 registry add about USD 0.31 a month.
   The project's USD 50 holds while the C2 sensitivity line (USD 14.29 over its USD 12) stays a
   sensitivity, not a plan.

## 5. Revised model: the C1 financial controls (approved by the owner, 2026-12-11)

The owner approved these controls:
- a planned limit of USD 3;
- at most two planned full executions;
- the second execution is cancelled if the first exceeds 5 infrastructure hours, or if the cost
  projection exceeds the budget even before 5 hours;
- any retry needs a new authorization;
- time and budget are reserved for cleanup and audit;
- operations that stop charges or recover are never blocked.

### 5.1 One execution

One execution is half of the baseline: one deploy, one 1x smoke pipeline, export, destroy and
audit.

| Infrastructure hours | Total with contingency (USD) |
|---:|---:|
| 3 (planned) | 1.08 |
| 4 | 1.18 |
| 5 | 1.28 |
| 6 | 1.38 |
| 8 | 1.58 |

Each extra hour of infrastructure costs about USD 0.10 with contingency. The same activity is
assumed: 1 busy database hour and 0.5 hour of each task.

```
python cost/estimate.py --set C1-smoke.infra_hours=3 --set C1-smoke.busy_db_hours=1 \
  --set C1-smoke.pipeline_task_hours=0.5 --set C1-smoke.utility_task_hours=0.5 --set C1-smoke.log_gb=0.15 \
  --set C1-smoke.s3_put=10000 --set C1-smoke.s3_get=100000 --set C1-smoke.sm_requests=1000 \
  --set C1-smoke.kms_requests=1000 --set C1-smoke.lambda_requests=1500 --set C1-smoke.lambda_gb_seconds=1500 \
  --set C1-smoke.sfn_transitions=300 --set C1-smoke.egress_gb=0.1 --set C1-smoke.schedule_invocations=50
```

### 5.2 Every component

| Component | Where it is counted | Estimate |
|---|---|---|
| Registry (A-81) | guardrails stack, monthly, project total (not C1) | ≤ USD 0.20 a month |
| Guardrails (state, watchdog, budget, logs) | guardrails stack, monthly, project total | USD 0.05 a month; 0.31 with the registry |
| Provisioning (apply; RDS creation is the slow part) | inside each execution's infrastructure hours | in the 3 h |
| Execution (smoke pipeline, tasks, busy database) | each execution | in the 1.08 |
| Idle time (between jobs, waiting for an approval) | each execution's infrastructure hours | USD 0.10 an hour |
| Asynchronous operations (RDS and endpoints still deleting) | each execution: RDS bills until deleted | inside the 3 h; at most 15 min of `wait_gone` |
| Cleanup and audit of the executions | inside each execution | in the 1.08 |
| Residual after destroy (if audit is not clean) | the reserve (5.3), then idle hours | USD 0.10 an hour until `cleanup.yml` |
| Retries | **not in the plan**; new authorization | a third execution: about USD 1.08 more |
| Failures (an apply that stops midway) | the execution's own hours; partial resources bill until destroy | as idle hours |
| Cost Explorer reconciliation (0.8-05) | the reserve | at most USD 0.10 (10 requests) |
| Billing delay | the decision uses the controller's meter, never the bill | none; see 5.5 |

### 5.3 Reserve

The reserve is kept outside both executions: **USD 0.30.** It covers:
- two idle hours to resolve a residual after the last execution (USD 0.20);
- the Cost Explorer cap (USD 0.10).

It is never used to start work.

### 5.4 Decision logic before the second execution

Evaluated by the owner after execution 1 has ended. That means destroy done, audit done, and
the controller's cost meter read. The second execution starts **only if every condition holds:**

1. execution 1 **passed**: its workload succeeded, destroy succeeded and the audit is clean. If
   it failed, a second execution would be a retry, and a retry needs a new authorization;
2. **no residual** is left from execution 1: the registry says `audited-clean` and the
   independent audit agrees;
3. execution 1 used **at most 5 infrastructure hours** (measured from the deploy's first create
   to the destroy's confirmed deletion);
4. the **projection fits**:

   `E1 + max(1.08, E1) + 0.30 ≤ 3.00`, where:
   - E1 is execution 1's metered cost with contingency;
   - the second execution is assumed to cost at least as much as the first.

   The condition holds while **E1 ≤ 1.35**. That is about 5.7 hours at the planned activity, or
   fewer hours if the activity costs more than planned. So it can stop the second execution
   before 5 hours, as approved.

Examples:

| Execution 1 | Hours | E1 | Projection | Second execution |
|---|---:|---:|---:|---|
| as planned | 3 | 1.08 | 2.46 | allowed |
| slow | 5 | 1.28 | 2.86 | allowed (limit of rule 3) |
| slower | 5.5 | 1.33 | 2.96 | **cancelled** (rule 3) |
| costlier activity (2 busy database hours, 1 h of each task) | 4 | 1.68 | 3.66 | **cancelled** (rule 4, before 5 h) |
| failed or residual | any | any | | **cancelled** (rules 1 and 2) |

The fourth row is the command of 5.1 with `infra_hours=4`, `busy_db_hours=2`, and
`pipeline_task_hours=1` and `utility_task_hours=1`.

During either execution, the controller's guard stops **new work** at 90 % of the allocation, by
elapsed time (document 22). It **never** blocks the operations that stop charges or recover:
- destroy, export, audit;
- `cleanup.yml`;
- break-glass;
- the watchdog.

### 5.5 Billing delay, gross, credits and billed

- **Alerts are not a hard cap.** AWS Budgets alerts and Cost Explorer data arrive hours to a day
  later (delay not measured here). The decisions in 5.4 use the controller's cost meter, which
  prices the inventory at list prices as it runs.
- **Three amounts are recorded separately** in the reconciliation (D-41):
  - **gross**: usage at list price;
  - **credits**: if any; the project assumes none and never counts on free tier;
  - **billed**: what the invoice charges.
- The estimate is compared with the gross amount. A credit never makes room for more work.

### 5.6 Project total

C1 to C4 come to USD 29.54 (29.94 with the Cost Explorer caps), with a USD 15 reserve inside the
USD 50. The persistent stack adds about USD 0.31 a month (registry and guardrails). The USD 50
holds; the C2 sensitivity line (USD 14.29 over its USD 12) stays a sensitivity, not a plan.

No campaign was run. These figures are estimates until C1 measures them (0.8-05 reconciliation).
