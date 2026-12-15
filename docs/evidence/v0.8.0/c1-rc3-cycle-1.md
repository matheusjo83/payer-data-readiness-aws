# C1 rc.3 cycle 1: deploy failure, refused destroy and recovery (EEF 1.0.0 record)

Recorded 2026-12-15. A new experimental attempt. The rc.1 and rc.2 records are unchanged. **Not a
functional success; equivalence stays NOT SHOWN EQUIVALENT.** Sanitized facts only. The original
artifacts and job logs (79 files, sanitized, with a checksum manifest) are kept in an owner-only folder.

## 1. Identity

| Item | Value |
|---|---|
| Candidate | v0.8.0-rc.3, X3 `d701c9d`, tag `v0.8.0-rc.3`, digest `sha256:826aa04d…13e70` |
| Campaign run | 49437070391 on `main` `111117d`, dispatched by the owner at 01:18:39Z; `aws-campaign` approved by the owner |
| Deployment | `smoke-12150119-3eff` (expiry 07:19:58Z) |

## 2. What happened (measured)

| Stage | Result |
|---|---|
| preflight | success (estimate USD 2.48 within the cap) |
| deploy | plan 3.9 s, 130 to add. Apply 466.6 s: **125 of 130 created, no tag error** (the D-1 correction proven in AWS: rc.2 stopped at 45 with 47 tag denials). 5 errors, all the same: the five Step Functions state machines, `states:ValidateStateMachineDefinition` not allowed (**implicit deny**, no policy grants it) |
| smoke, benchmark | not run |
| export | refused (failed deploy, by design) |
| destroy | **refused, nothing removed**: two secrets `rds!db-<uuid>` (RDS's managed master secrets, tagged with the deployment's tags) failed the name check |
| audit, reconcile, report | failure (consequences) |

**Root causes:**
- **Measured:**
  - the missing action (the AWS error names it);
  - the RDS secret naming (`OwningService: rds`, the reserved tag `aws:rds:primaryDBInstanceArn`, and each instance's `MasterUserSecret.SecretArn`, read read-only).
- **Inference:**
  - the IAM matrix lists the provider's calls from its documentation, which omits the pre-create validation call;
  - rc.2 never reached the state machines, so neither defect could show there.

## 3. EEF 1.0.0

- Required indicators: **40 of 58**. The 18 gaps are orchestration, workload, quality, publication and SMART indicators that need a smoke run; none was filled in.
- Checkpoints: preflight observed; deploy partial; the rest not collected or failed, as in rc.2 cycle 1.
- Infrastructure hours to the end of the campaign run (controller, measured): 0.154. The controller's USD 1.08 is a floor of its execution formula, **not spend**.
- Billed amount: pending (0.8-05).

## 4. Recovery (owner's authorization R2, 2026-12-15)

| Step | Result |
|---|---|
| Read-only `assess` with the owner's session | 41 eligible, **only** the two secrets inconsistent: nothing else hidden in the destroy path |
| Fix #75 (merged `40c001d`) | the secret is accepted only with the association proven both ways, then left to RDS (a wait), never deleted here. 7 tests, including the five negative groups; 5 mutations detected |
| Live `assess` with the fix | 0 inconsistencies, 41 eligible, 2 waits |
| `cleanup.yml` plan 49443301857 | verdict `clean`: 49 eligible, 0 retained, 2 waits, 0 inconsistencies, no run in progress; the three buckets empty (so the evidence bucket is not retained, S-1) |
| `cleanup.yml` execute 49443457388 | **refused safely**: the lease was held by the finished campaign run until 03:54:00Z, and takeover requires the expiry and an inactive holder. Nothing removed; registry `active` (0.8-68) |
| `cleanup.yml` execute 49459007598 (owner-authorized, dispatched 03:56Z after the expiry) | verdict **residual**: lease acquired, guards passed, `terraform destroy` exit 1 (its output is not in the published evidence). The sweep removed the RDS instances (their managed secrets went with them, so #75 held), the ECS cluster, the endpoint, the three empty buckets, the log groups, the application secrets, the alert topic, the internet gateway, a subnet, a route table and the task definitions. The RDS deletions are asynchronous and the sweep did not wait, so 10 dependents failed with `DependencyViolation`: the VPC, 2 subnets, 3 security groups, a route table, the DB subnet group and 2 DB parameter groups (no hourly cost). Registry `destroyed`, lease released. Per the owner's rule: stopped, no retry (0.8-69) |
| `cleanup.yml` plan 49506504743 (owner-authorized) | **inconsistent**, execute not dispatched: the alert topic, deleted by the sweep, was still in the state, and the state probe had no branch for topics (existence unknown, fail closed) |
| Fix #76 (merged `882a2ae`) | the probe lists topics (`sns:ListTopics`) and answers present only for the exact ARN; 4 tests, 3 mutations detected; IAM matrix 474 rows, 0 mismatches |
| `cleanup.yml` plan 49514695392 | verdict `clean`: 10 eligible, 0 retained, 0 waits, 0 inconsistencies |
| `cleanup.yml` execute 49514855560 | **clean**: `terraform destroy` exit 0, no failure; verify: audit clean, 0 residual, registry **`audited-clean`**, lease released |
| Independent read-only check (owner session) | no non-default VPC, RDS instance, DB subnet or parameter group, NAT gateway, Elastic IP, network interface, ECS cluster, state machine, load balancer, deployment bucket or secret; 0 resources tagged with the deployment; permanent resources present (watchdog `DISABLED` with only the registry location, its schedule disabled, the guardrails alert topic, the state bucket, roles, the OIDC provider, budgets) |

## 5. Cost (estimate, list prices; billing pending)

| Item | Value |
|---|---|
| Live resources after the failed deploy | two `db.t4g.small` and storage, secrets, an ECS cluster without tasks, a gateway endpoint: about **USD 0.07 per hour** |
| Infrastructure time | about 2.75 h of RDS (01:20Z apply start to about 04:05Z, the end of the instance deletions); the 10 network and RDS-group residuals until about 09:40Z cost nothing per hour |
| rc.3 cycle 1 estimate | **about USD 0.21** (2 × USD 0.032/h × 2.75 h for the instances, about USD 0.02 for storage, about USD 0.02 for secrets prorated); booked as **USD 0.25** to keep a margin. The controller's USD 1.08 is a formula floor, not spend |
| rc.1 / rc.2 | USD 0.01 each (provisional estimates; not reused for rc.3) |
| Balance of the C1 allocation (USD 3) | USD 3 − 0.01 − 0.01 − 0.25 = **about USD 2.73** (estimate); billing pending (0.8-05). The global USD 50 and the USD 15 reserve are unchanged |

## 6. Effort, interventions and rework

- **Owner:** dispatch, `aws-campaign` approval, R2 authorization, merges of #75 and #76, the scheduled execute authorization, the choice of the second recovery path, an AWS session renewal.
- **Rework:** the destroy refusal (fix #75); the execute refused by the lease (a wait of about 1 h 50 min); the residual sweep (0.8-69); the topic probe (fix #76). Five cleanup runs in total, two of them refused safely.
- **Next (not started, owner's decision):** the rc.4 package: 0.8-66 IAM, the #75 and #76 fixes, the 0.8-68 and 0.8-69 reviews, and the CloudTrail and contract review.
