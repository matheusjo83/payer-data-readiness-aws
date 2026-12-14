# C1-smoke, candidate v0.8.0-rc.2, cycle 1 (second C1 attempt): failed in deploy

Records only. Run 49388094230 (`campaign.yml` on `main` 00799e5, tag `v0.8.0-rc.2` = X2
`c331c789fbbff490563fecd169f8873f5cefbae1`, digest `sha256:5d60baeb…8f82b`), 2026-12-14
20:42:55Z–20:48:37Z. The evidence package is kept in
[campaigns/C1-smoke/rc.2-run-49388094230](campaigns/C1-smoke/rc.2-run-49388094230/README.md), with its
[redactions](campaigns/C1-smoke/REDACTIONS.md). The decision record is ADR 0015 (`docs/adr/0015-tag-on-create-control-tags.md`, PR #70)
and the [IAM simulation](adr-0015-iam-simulation.md).

**Equivalence: NOT SHOWN EQUIVALENT** (unchanged; the workload did not run).

## 1. Result

| Job | Outcome | Duration (measured, GitHub Actions) | Note |
|---|---|---|---|
| preflight | success | 26 s | all guards passed |
| deploy | **recovery** | 1 min 59 s | plan 4.213 s, apply 64.523 s, provisioning 80 s (EEF); 45 resources created, then 47 errors |
| smoke, benchmark | not run | – | – |
| export | refused | 19 s | no lease window from the failed deploy |
| destroy | failure | 1 min 16 s | `terraform destroy` exit 0, 45 destroyed; tag-scoped audit clean; registry `destroyed` (S-1) |
| audit | failure | 20 s | clean (no residual, no listing error); "disagrees with the destroy job" |
| reconcile | failure | 17 s | registry `destroyed`: the recovery path applies |
| report | failure | 15 s | EEF 40 of 58 required |

Total run 5 min 42 s. Infrastructure time **0.052 h** (measured, `cost.infrastructure_hours`).

## 2. Root cause (measured) and inference

- **Measured:** all 47 errors are tag writes made by creating calls of the deploy role:
  `iam:TagRole` 22, `logs:TagResource` 12, `secretsmanager:TagResource` 8,
  `rds:AddTagsToResource` 3, `ecs:TagResource` 1, `sns:TagResource` 1. The 35 that name a policy
  name the shared deny policy `pdr-github-guardrails`. In its applied version the only matching
  statement is `DenyControlTagRewrite`. EC2 and S3 were not denied.
- **Inference:** these services put the request's tags in `aws:ResourceTag/*` when they authorize
  tagging at creation, so the statement's assumption ("the resource has no tags yet") is false.
  The AWS documentation consulted does not state this.
- **Test-model failure:** `iam_matrix.py` modelled creating calls without `aws:ResourceTag/*`. The
  IAM replay (0 mismatches) and the simulator evaluate the context they are given, so the gap was
  in the model. The read-only simulation of 2026-12-14 reproduces the denial when that key is
  present ([IAM simulation](adr-0015-iam-simulation.md), configuration "current").
- **Secondary defect S-1 (measured):** after a refused export the controller marks the evidence
  bucket as kept, but `force_destroy` deletes it, and the registry status follows the intention
  (`destroyed`), not the observation. Here the bucket was empty, so no evidence was lost.

## 3. EEF 1.0.0 (contract `pdr-aws-evidence-profile` 2.0.1, phase final)

- **Indicators:** 72 defined. Of the **58 required for C1**, **40 satisfied** (38 measured, 2
  estimated) and **18 not available**: `orchestration.*` (10), `campaign.workload_seconds`,
  `steps.results`, `quality.functional`, `data.artifacts_published`, `smart.key_writer`,
  `performance.memory_peak_mb`, `cost.guard`, `cleanup.evidence_bucket`. Complementary: 3
  measured, 7 not available. C2/C3 indicators not applicable (3), future 1. None is filled
  artificially.
- **Checkpoints (13):** observed 4 (preflight, lease acquisition, post-provision inventory,
  effective configuration); partial 1 (provisioning); not collected 3 (execution start,
  execution sampling, functional tests); not applicable 1 (failure and recovery tests, C3);
  failed 3 (export before cleanup, cleanup, post-cleanup audit); pending 1 (financial
  reconciliation).
- **Data volume and quality:** not measured: the workload did not run.
- **Artifacts:** the report's `SHA256SUMS` (43 entries) verified; HTML, SVG, JSON, CSV and the EEF
  manifest kept. The package also holds all seven run artifacts and `PACKAGE-SHA256SUMS`.

## 4. Costs

| Item | Value | Class |
|---|---|---|
| Campaign estimate (preflight) | USD 2.478 | estimate (list prices, us-east-1) |
| Execution estimate | USD 1.08 | estimate |
| Infrastructure time | 0.052 h (VPC, subnets, S3 gateway endpoint, 3 empty buckets, security groups; no NAT, RDS or ECS task) | measured |
| Cost of this cycle | close to zero | hypothesis |
| Billed | **pending** (Cost Explorer reconciliation, 0.8-05) | pending |

Finance unchanged: USD 50 total, USD 15 reserve, C1 cap USD 3 cumulative (rc.1 USD 0.01 recorded).

## 5. Cleanup and audit

- Campaign: `terraform destroy` 45 of 45; the destroy stage's audit and the audit stage: no
  residual. Lease released (generation 1).
- Independent read-only check by the agent (owner profile): 0 IAM roles or policies, secrets,
  ECS clusters, RDS instances or subnet groups, non-default VPCs or security groups, VPC endpoints,
  addresses or campaign buckets. The Tagging API still listed 7 deleted EC2 IDs; each was
  confirmed `NotFound` (index lag).
- Recovery (owner-authorized): cleanup plan 49390074497 (verdict clean, 0 eligible), execute
  49390468831 (plan, execute, verify: success) → registry `audited-clean`. Leases 6 of 6
  released; watchdog `DISABLED`.

## 6. Human interventions and rework

| When (UTC) | Who | What |
|---|---|---|
| 20:42:55 | owner | dispatch of `campaign.yml` |
| ≤ 20:43:50 | owner | approval of `aws-campaign` (at most 21 s after preflight ended) |
| ~20:53 | owner | authorization of the cleanup plan (agent dispatched it) |
| ~20:54 | owner | authorization of the cleanup execute (agent dispatched it) |
| later | owner | ADR 0015 decision (D-97) |

Rework: one recovery cleanup (S-1). No retry and no IAM or guardrails change.

## 7. Impact on the candidate

- rc.2 keeps its history and identity (tag, digest, provenance). This record does not change it.
- The D-1 and S-1 corrections change Terraform and tools after X2. Under
  [ADR 0011](../../adr/0011-candidate-identity.md), rc.2 is then refused, and C1 needs
  `v0.8.0-rc.3`. Its tag, publication and activation each need the owner's authorization.
- Cycle 2 of rc.2: **no-go**.
