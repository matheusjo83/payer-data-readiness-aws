# C1 go/no-go, the O-2 and O-3 blocks, and the remaining path (2026-12-13)

Supersedes the checklist in [C1 path](c1-path.md) §4.3, which is kept for its history. Figures are
estimates at gross list prices (us-east-1, USD) unless marked measured.

## 1. Go/no-go checklist (automatable checks marked)

| # | Check | How | Automated |
|---|---|---|---|
| 1 | Candidate `v0.8.0-rc.1` authorized: status, pinned commit X, approval row | `candidate.py --from-tag --head` | yes (campaign gate step) |
| 2 | Tag `v0.8.0-rc.1` at X, protected by the `v*` tag ruleset | tag check in `candidate.py`; ruleset read through the API | check yes; ruleset created by the owner |
| 3 | Digest validated: record for rc.1 at X | `candidate.py --images`, deploy guard | yes |
| 4 | Image present in `pdr-images/pipeline`, immutable tag | `publish.yml` (scan, tag on digest) | yes |
| 5 | Reproducible on the runner | `publish.yml` rebuild step (same image ID) | yes |
| 6 | CI green on X | `candidate.py` (required tests mapped to CI jobs) | yes |
| 7 | Infrastructure and permissions compatible | applied guardrails (D-83); offline plan tests; no IAM change needed (Evidence Collector) | yes (preflight and plan checks) |
| 8 | Operational workflows approved: `publish.yml`, `campaign.yml` byte-for-byte copies with manifests | `check_repo.py`, records-only delta | yes |
| 9 | No concurrent campaign | workflow `concurrency`, registry check in deploy, lease `If-None-Match` | yes |
| 10 | Registry and leases intact | deploy refuses unresolved entries; W4 | yes |
| 11 | Evidence Collector ready | merged; tests in CI | yes |
| 12 | Evidence contract validated; **EEF conformance K1–K9 on X** (ADR 0012, ADR 0013: published kit 1.0.0) | `tests/test_evidence_collector.py`, `tests/test_eef_aws.py`, `eef/conformance/run.py` in CI | yes |
| 13 | Export and persistence verified offline | lifecycle simulation and collector tests | yes |
| 14 | Budget available: allocation USD 3, estimate 2.48 | preflight estimate condition; the budgets read | yes / read by the agent |
| 15 | Cleanup and audit ready | `cleanup.yml` active (O-1); destroy and audit stages | yes |
| 16 | Watchdog `DISABLED` and in dry-run | read-only query before dispatch | read by the agent |
| 17 | Owner's operational approval | environment reviewers on each credentialed job | owner |

**Second C1 execution:** the existing gate (`second_execution_gate`) now also needs
`report.evidence.complete`. Every condition is listed there, and there are no automatic full
retries.

## 2. Dependencies and merge order

| Order | Unit | Content | Depends on |
|---|---|---|---|
| 1 | #53 | Reproducible builds; candidate identity (ADR 0011); campaign template ready for O-3 | — |
| 2 | Evidence Collector pull request | Collector, contract, campaign integration, fixture, this record | conflicts are documentation only (the code paths do not overlap with #53) |
| — | **X** = the merge commit of 2 on `main`, with CI green | the candidate's code | 1, 2 |
| 3 | O-2 pull request (records only) | candidate authorized at X with its approval row; `publish.yml` copy and manifest | owner authorization |
| 4 | — | tag at X; dispatch `publish.yml` (pipeline); approve its job | 3, tag ruleset |
| 5 | Digest pull request (record) | `images/digests.json` from the publish evidence | 4 |
| 6 | #49, rebased (records only) | `campaign.yml` copy and `approved-campaign.json` | 5, O-3 authorization |
| 7 | — | read the workflow state; enable; go/no-go; dispatch C1; approve each job | 6 |
| 8 | Evidence pull request | durable copy of the C1 package under `docs/evidence/v0.8.0/campaigns/` | 7 |

Steps 3, 5, 6 and 8 change records only, as ADR 0011 allows. Any code change after X needs rc.2.

## 3. O-2: single authorization block (publication of the candidate)

**Settings re-read after the owner's change (read-only API, 2026-12-13, later): as intended.**
- **Environments:** 6, each limited to the `main` branch, with no wait timer and admin bypass off.
- **Secrets:** 7 in environments, no repository secret and no variables.
- **Protection rules:** 8. `aws-publish` now has the required reviewer, with self-review allowed.
- **Rulesets:** `protect-main` is kept. `protect-release-tags` is active: a tag ruleset on
  `refs/tags/v*` with rules `update` and `deletion`, no creation rule and an empty bypass list.

The earlier finding, kept for the record:

**Real blockers found in the read-only check (2026-12-13):**

| Item | Intended | Found | Action |
|---|---|---|---|
| `aws-publish` required reviewer | the owner, self-review allowed | **no required reviewer** (branch policy `main` only, secret present) | the owner adds the reviewer (Settings → Environments → aws-publish → Required reviewers) |
| Protection rules | 8 | **7** (the missing reviewer above) | same |
| Tag ruleset `protect-release-tags` | active, `v*`, restrict updates and deletions, no bypass | **absent** (only `protect-main`) | the owner creates it (§4) |
| Environments | 6 | 6 | none |
| Secrets | 7 | 7 (one per environment, two in `aws-campaign-run`; no repository secret; no variables) | none |

**The block asks the owner to authorize, in one go:**
1. **Settings:** the `aws-publish` reviewer and the tag ruleset (§4).
2. **The O-2 pull request (prepared by the agent, records only):**
   - `release-gates.json`: `v0.8.0-rc.1` status `authorized`, `commit` X;
   - `docs/05-approvals.md`: the row "| D-nn | Candidate v0.8.0-rc.1 for C1-smoke ... | Approved by ..., date |";
   - `.github/workflows/publish.yml` as a byte-for-byte copy, with `infra/github/templates/approved-publish.json`.
3. **The tag:** `git tag v0.8.0-rc.1 X && git push origin v0.8.0-rc.1`, by the owner, after the ruleset exists.
4. **The dispatch:** `publish.yml` with `release=v0.8.0-rc.1` and `image=pipeline`, approving its `aws-publish` job.
5. **The digest pull request:** `images/digests.json` from the run's evidence.

**Stop criteria:** any of the following stops O-2. Nothing is retried automatically, and the tag
is never moved.
- the identity check fails;
- the rebuild gives a different image ID;
- Grype or the registry scan reports a Critical finding;
- the registry's digest differs from the build;
- the provenance attestation fails.

**Estimated cost: about USD 0.00 to 0.01.**
- The runner is free for a public repository.
- Registry scanning on push (basic) is free.
- Storage of one image of about 1 GB is about USD 0.10 a month, already in the USD 0.31 a month
  of the persistent stack.

## 4. Tag ruleset (owner, manual)

Settings → Rules → Rulesets → New ruleset → **New tag ruleset**:
1. Name `protect-release-tags`; Enforcement **Active**; Bypass list **empty**.
2. Target tags: **Include by pattern** `v*`.
3. Rules:
   - **Restrict updates**: on;
   - **Restrict deletions**: on;
   - **Restrict creations**: off.
4. Create.

The agent then reads it through the API (`GET /repos/{owner}/{repo}/rulesets`) and records the
result. It never creates or changes it.

## 5. O-3 (campaign activation), after O-2

- **#49, rebased.** It becomes records only: the workflow copy and `approved-campaign.json`. Since
  ADR 0011, the template and `check_repo.py` are in X.
- **After the merge.** The agent reads the workflow state through the API. Whether a content
  change keeps `disabled_manually` is a hypothesis, so the state is read, not assumed. The owner
  then enables the workflow.
- **The campaign.** C1 is dispatched, and the owner approves each job.

## 6. C1 estimate and duration

| Item | Figure |
|---|---|
| C1 estimate (6 infrastructure hours, +30 %) | **USD 2.48** of USD 3 (sensitivity case 2.73) |
| Evidence Collector and EEF increment | under USD 0.002 per lifecycle (estimate). Not a separate line: inside the request volumes of the C1 scenario (20,000 S3 PUT, 200,000 GET, 0.3 GB of logs), so the USD 2.48 is unchanged. The EEF adapter and report run offline |
| Publication (O-2) | about USD 0.00 to 0.01; storage in the persistent stack |
| All campaigns (planned) | USD 29.86 of USD 35 plus the USD 15 reserve |
| O-1 (closed) | about USD 0.057 (estimate) |
| Persistent stack | USD 0.31 a month (estimate) |

**Expected C1 duration (estimate):**
- deploy: 15 to 25 min;
- smoke, the 11 tasks: 25 to 40 min, with a timeout of 55 min;
- export: under 5 min;
- destroy: 15 to 25 min;
- audit and report: under 5 min.

**Total:** about 1.5 to 2 h of wall time **for one lifecycle**, plus the owner's approvals. The
lease TTL is 8,700 s.
- **Two lifecycles:** C1 plans two, the second only after the gate on the first. That is about 3
  to 4 h in all, plus the gap for the owner's decision.
- **Cost covers both:** the USD 2.48 estimate covers both lifecycles (6 infrastructure hours; the
  cost model's C1 scenario).

## 7. Critical path and remaining human interventions

**Critical path:** merge #53 → merge the Evidence Collector → O-2 settings, pull request, tag and
dispatch → digest pull request → O-3 pull request, enable → C1 → durable evidence.

**Human interventions that cannot be removed:**
1. merges: #53, the collector, O-2, digests, O-3 and evidence;
2. two settings: the reviewer and the ruleset;
3. the tag;
4. the publish dispatch and its approval;
5. enabling the workflow;
6. the C1 dispatch and its job approvals.

Everything else is automated or read by the agent.

**Remaining effort (estimate):**
- O-2 preparation pull request and digest pull request: under 1 h of agent work each.
- C1 itself: about 2 h of wall time.
- Durable evidence and results record: about 1 h.

## 8. Pre-pin check: the record pull requests must keep CI green (2026-12-13)

Tests are part of the candidate's code (ADR 0011), so they must already hold in every state the
later records create. Before pinning X, the agent simulates the states on a throwaway branch and
runs the whole suite in each:
- O-2: rc.1 authorized at X, the approval row, the `publish.yml` copy and its manifest;
- the digest record;
- O-3: the operational `campaign.yml` copy and `approved-campaign.json`.

The first run of this check, at the merge commit of #55, found six tests that assert the earlier
state:

| Test | State it asserted |
|---|---|
| `test_candidate` rc.1 | `proposed`, no commit |
| `test_publish_template` | no active `publish.yml` |
| `test_campaign_template` | the A1b copy at the campaign path |
| `test_a1b_workflow` | the A1b copy at the campaign path |
| `test_a1b_activation`, two tests | the A1b copy at the campaign path |

They were fixed before any pin (0.8-43). The digest record broke none. Each test now accepts only
the earlier state or the exact activated one; nothing was relaxed.

