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
| The image registry (A-81, option B) | **no**, it is monthly | about USD 1.00 a month while two image sets are kept; outside the C1 allocation |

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
   - with USD 15 of reserve. The guardrails and the A-81 registry add about USD 1 a month.
   The project's USD 50 holds while the C2 sensitivity line (USD 14.29 over its USD 12) stays a
   sensitivity, not a plan.

No campaign was run. These figures are estimates until C1 measures them (0.8-05 reconciliation).
