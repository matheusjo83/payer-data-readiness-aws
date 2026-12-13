# Session close, 2026-12-13: state, safety, costs, articles, resumption

Written at the close of the 2026-12-12/13 development day, for a cold start by any agent. Labels:
- **verified now**: read-only checks at close, 2026-12-13 about 03:00Z;
- **last audit**: O-1;
- **estimate**;
- **pending**.

## 1. Executive summary

- **Released and integrated.** AWS v0.1.0 to v0.7.0 are released. In v0.8.0, everything C1
  needs is merged and green on `main`:
  - reproducible builds and candidate identity (#53);
  - the Evidence Collector (#54);
  - the EEF (#55, kit as published in #56);
  - the pre-pin fix (#57).
- **Candidate.** `v0.8.0-rc.1` has its code identity X =
  `da0b69f58f15cb726181a02082862d65e997e622`, the merge commit of #57. Its authorization (D-93,
  records only) is in the O-2 pull request, waiting for the owner's merge. There is no tag and no
  published image.
- **AWS.** No temporary infrastructure, no running campaign, no state machine, ECS cluster, RDS
  instance or EC2 instance (verified now). Only the persistent guardrails stack remains.
- **Paused by the owner.** O-2 execution (tag, publish), O-3, C1 to C3, and any AWS write.

## 2. Repository state at close (verified now)

| Item | State |
|---|---|
| `main` | `da0b69f58f15cb726181a02082862d65e997e622`, six CI jobs green |
| Merged today | #50 to #57 (O-1 results and closure, EEF backlog, reproducibility and ADR 0011, Evidence Collector, EEF adoption, published kit, pre-pin fix) |
| Open | the O-2 authorization pull request (ready for review); #49 (O-3, draft) |
| Tags | no `v0.8.0*` tag, locally or on the remote |
| Workflows | `campaign.yml` `disabled_manually` (the A1b copy); `cleanup.yml` active; `publish.yml` not active (it becomes active with the O-2 merge, which only makes it dispatchable) |
| Main checkout | the owner's working copy is on branch `eef-kit-official` (the #56 branch, merged), clean, nothing unpushed; it was left untouched |
| Local branches | `o2-authorization-at-64399a7-superseded` (the first O-2 preparation, never pushed; kept) |

## 3. Candidate and blocks

| Block | State | Next |
|---|---|---|
| O-1 | closed (D-91); A2, watchdog dry-run, F-12 15/15 across three runs, audit clean | — |
| O-2 | authorized on conditions (D-91); the conditions are met; the candidate authorization pull request (D-93) is open; **execution suspended** | owner: merge, then explicit resumption, tag, dispatch |
| O-3 | #49 draft; it is reduced to records only after the digest record (template and `check_repo` support already in X) | owner's consolidated authorization |
| C1 | not run; two lifecycles, the second gated on the first (success, complete required evidence, no residue, budget) | go/no-go (17 items, [c1-go-no-go](c1-go-no-go.md)) |

**Pinning X has one consequence.** From the O-2 merge on, changes after X are limited to the
ADR 0011 records:
- the candidate's own gates entry;
- approvals, appended only;
- the digest record;
- the narrative records (handoff, work log, status, release plan, top-level Markdown under
  `docs/evidence/v0.8.0/`);
- the two workflow activations;
- campaign evidence, added only.

Any other change needs `rc.2`.

## 4. EEF (the project's official experimental standard)

- **Decisions.** ADR 0012 and ADR 0013, D-91 and D-92.
- **Kit.** EEF 1.0.0, as published by the GCP repository (lock `eef.lock`, `KIT-MANIFEST.json`).
  The reference commit of ADR 0012 was `3db0f9a66d584476a3af6f732615ce0eaf44e78a`. The kit
  files are checked by SHA-256.
- **Contract and schemas.** Contract `pdr.cec/1.0` and the `platform.aws` v1 schema.
- **Profile.** AWS collection profile `pdr-aws-evidence-profile 2.0.0`, with **72 indicators**:

  | Tier | Count |
  |---|---|
  | required for C1 | 58 |
  | complementary | 10 |
  | C2 | 1 |
  | C3 | 2 |
  | future | 1 |

  Required evidence cannot be masked.
- **Conformance.** It runs in CI: K1–K9 with the published kit (K1–K8 with the first vendored
  copy). The 10 acceptance criteria are met; see [EEF on AWS](eef-aws.md) and the kit
  reconciliation record.
- **Proven:** offline conformance of the documents and packages, on a FIXTURE whose values are
  all simulated.
- **Not demonstrated:** collection in a real run. The authorized C1 demonstrates it.
- **Limits kept:**
  - no database or per-task CloudWatch metrics (no `GetMetricData`; 0.8-38 not applied);
  - no PNG or PDF reports;
  - equivalence criteria are left to a later kit version (0.8-40);
  - kit conflicts are sent to the source repository (0.8-42).

## 5. AWS safety and operations

| Item | State | Source |
|---|---|---|
| Temporary resources | none: 0 Step Functions state machines, 0 ECS clusters, 0 RDS instances, 0 running EC2 instances, 0 NAT gateways, 0 VPC endpoints (`describe` calls) | verified now |
| Persistent stack | guardrails: OIDC provider, IAM roles and policies, budgets, SNS alerts, watchdog Lambda and its log group, state bucket, ECR repository `pdr-images/pipeline` | verified now (tag inventory) |
| Tag index | lists 12 VPC-endpoint entries tagged with the project, none with an environment tag, while `describe` returns 0 endpoints. Hypothesis: stale index entries of deleted endpoints. To re-check in the C1 preflight inventory; not acted on | verified now |
| Watchdog | schedule `pdr-watchdog-hourly` `DISABLED`; dry-run mode | verified now (schedule); last audit (mode) |
| Leases | four objects, all `released` (A1a and A1b validations, 2026-12-12) | verified now |
| Registry | `registry/deployments.json` holds 0 entries | verified now |
| ECR | `pdr-images/pipeline`, IMMUTABLE, scan on push, 0 images | verified now |
| Running campaigns | none; no workflow run in progress at close | verified now |
| Last audit | O-1: audit clean | last audit (`o1-results.md`) |

## 6. Costs

| Kind | Figure | Level |
|---|---|---|
| Total budget | USD 50, protected reserve USD 15 | decision |
| Month-to-date spend (AWS Budgets) | USD 0.00 actual; forecast USD 0.304 for the month | verified now (Budgets reads; no Cost Explorer query) |
| O-1 | about USD 0.057 | estimate |
| Persistent stack | about USD 0.31 a month | estimate |
| O-2 | USD 0.00 to 0.01; storage of one image inside the persistent figure | estimate |
| C1 (two lifecycles) | USD 2.48 of the USD 3 cap; 2.73 with the wider window; Evidence Collector under USD 0.002 per lifecycle, included | estimate |
| All planned campaigns | USD 29.86 | estimate |
| Billed | pending: reconciled after the billing period (0.8-05) | pending |

**Exposure while paused:** only the persistent stack, about USD 0.31 a month (estimate). The
monthly budget forecast of USD 0.304 agrees with it. No temporary resource is running.

## 7. Material for the articles

Index only. Every figure keeps its label in the source record.

| Topic | Planned | Implemented offline | Validated on AWS | Sources |
|---|---|---|---|---|
| Architecture (serverless hybrid: ECS Fargate, RDS, S3, Step Functions) | yes | Terraform, mocked tests | not yet (C1) | ADR 0001, docs 01, 10 |
| OIDC and role separation | yes | yes | yes: A1a, A1b 29/29 | ADR 0010, docs 17, 20 |
| Guardrails | yes | yes | applied (D-83); F-12 15/15 | `o1-results.md`, D-83 to D-85 |
| Concurrency (leases, registry) | yes | yes | lease writes in A1a and A1b; registry created | docs 21, 23 |
| Cleanup and independent audit | yes | yes | `cleanup.yml` active; audits clean | doc 19, `o1-results.md` |
| Watchdog | yes | yes | dry-run only | docs 21, 23 |
| Throttling and rework (F-12) | — | — | measured: three runs, one fix | `o1-results.md`, `effort-consolidation.md` |
| Reproducible images | yes | measured locally | runner pending (first publish) | `build-reproducibility.md`, `o2-preparation.md` |
| Candidate identity | yes | yes, plus the pre-pin check | first use at O-2 | ADR 0011, `c1-go-no-go.md` §8 |
| EEF and Evidence Collector | yes | conformant (fixture) | not yet (C1) | ADR 0012, ADR 0013, `evidence-collector.md`, `eef-aws.md` |
| Effort, CI times, human interventions | — | — | measured from GitHub and git | `effort-consolidation.md` |
| Costs | estimates | — | Budgets month-to-date only | `cost/estimate.json`, this record |

**Methodological limits:**
- engineering time per category was not measured;
- the extended-autonomy change (D-88) breaks before/after comparisons;
- nothing here supports conclusions on performance, functional equivalence (NOT SHOWN
  EQUIVALENT stands) or production capacity;
- no provider ranking.

**Rework found today, for the articles:** a candidate cannot name its own commit (ADR 0011).
Tests frozen at X asserted the earlier state; the pre-pin check found six, before any pin
(0.8-43).

## 8. Risks and impediments

- **First runner publication.**
  - The rebuild may differ from the local measurement. That would be a stop criterion: no retry,
    and rc.2 if code must change.
  - The registry or Grype may report a Critical finding, which stops the block.
- **Parsers unconfirmed.** The C1 collectors' parsers are confirmed only in a real run. A required
  gap makes C1 not a full success and blocks the second lifecycle.
- **Workflow state unknown.** Whether `disabled_manually` survives a content change to
  `campaign.yml` is a hypothesis; the state is read after the O-3 merge.
- **SSO session.** The local session expires: `aws sso login --profile pessoal`.

## 9. Resumption script

1. Confirm `main`, the O-2 pull request and the candidate (`release-gates.json`, D-93).
2. The owner reviews and merges the O-2 pull request.
3. Confirm X: CI on `main`, the records-only delta, the tag absent, the ruleset active.
4. The agent gives the exact tag command for X.
5. **Wait for the owner's explicit resumption of O-2.**
6. The owner creates the tag and dispatches `publish` (main, `v0.8.0-rc.1`, `pipeline`), then
   approves `aws-publish`.
7. The agent validates reproducibility, scans, digest and provenance, and fills
   [the O-2 record](o2-publication.md).
8. The digest pull request (`images/digests.json`); the owner merges it.
9. The consolidated O-3 authorization: rebase #49 to records only.
10. Read the workflow state; enable after the authorization.
11. Go/no-go (17 items); C1, first lifecycle.
12. EEF evidence, export, cleanup, independent audit.
13. The second lifecycle only on its gate.
14. The durable evidence package by pull request (added only).

**Remaining effort (estimate):**
- O-2: about 1 h of agent work plus the owner's steps.
- O-3 preparation: about 1 h.
- C1: about 3 to 4 h of wall time for the two lifecycles.
- Evidence and results: about 2 h.

## 10. Authorizations

| State | Items |
|---|---|
| In force | O-2 on its conditions (D-91; candidate D-93 once merged); read-only AWS queries; offline work, pull requests, CI fixes |
| Suspended by the owner (2026-12-13) | O-2 execution: tag, `publish` dispatch, publication |
| Not authorized | O-3 activation, C1 to C3, A-80, watchdog real mode, IAM, environment, secret or ruleset changes by the agent, Terraform apply, the v0.8.0 release, budget increases, changes to the GCP or Azure repositories |

Decisions preserved: D-25, D-72, D-73, D-83, D-84, D-85, D-91, D-92, D-93 (in the O-2 pull
request), W4, F-12, A-80 deferred, NOT SHOWN EQUIVALENT.
