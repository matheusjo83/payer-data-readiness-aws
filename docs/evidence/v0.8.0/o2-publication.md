# O-2: publication of the candidate v0.8.0-rc.1 (D-91, D-93)

The record of block O-2 is filled in as the block runs. Figures are labelled **measured** (run
logs, registry), **estimate** or **pending**. Under the EEF principles (ADR 0012), a missing value
stays pending with its reason and is never written as zero.

## 1. Candidate identity (ADR 0011)

| Identity | Value | Source |
|---|---|---|
| Code | commit `da0b69f58f15cb726181a02082862d65e997e622`, the merge commit of #57, through the tag `v0.8.0-rc.1` | `release-gates.json`, the tag (created by the owner) |
| Authorization | the merge commit of the O-2 pull request; approval row D-93 | `docs/05-approvals.md` at HEAD |
| Workflow | `.github/workflows/publish.yml`, a byte-for-byte copy of its template at X (`approved-publish.json`) | publish run: `identity.json` |
| Image | pending: the pipeline digest from the publish run | `images/digests.json` (digest pull request) |
| Execution | not applicable to a publication; a campaign's | — |

**Checks before pinning X** (2026-12-13, read only or offline):
- **#57:** merged at 02:52:06Z, after #56. The six CI jobs on X passed. The working copy used
  is a worktree at X, with no local change.
- **Earlier choice of X:** the merge of #55 (`64399a7`) was rejected by the pre-pin check (0.8-43).
- **Pre-pin simulation:** with the O-2, digest and O-3 records applied, the whole suite passed
  (779 OK), as it did in the current state.
- **EEF:** conformance K1–K9 passes at X (kit 1.0.0 as published, #56), and the kit integrity test passes.
- **Tag:** `v0.8.0-rc.1` does not exist, locally or on the remote.
- **PRs:** #53 to #57 are merged; #49 is a draft.
- **Settings:** six environments, seven secrets and eight protection rules. `protect-main` is
  kept, and `protect-release-tags` is active.
- **CI on X:** six jobs (see the pull request).

## 2. Delta between X and the authorization (ADR 0011, records only)

| Path | Change | Rule |
|---|---|---|
| `release-gates.json` | v0.8.0-rc.1: `proposed` → `authorized`, `commit` null → X, decision text | the candidate's own entry; forward only |
| `docs/05-approvals.md` | D-93 appended at the end | append-only |
| `.github/workflows/publish.yml` | added, byte-for-byte copy of `infra/github/templates/publish.yml` at X | activation |
| `infra/github/templates/approved-publish.json` | added: template path, active path, SHA-256 of the template at X | activation manifest |
| this record, status, handoff, work log | narrative | narrative records |

**Execution suspended (owner, 2026-12-13).** The O-2 authorization stays recorded (D-91, D-93).
Its operational steps (tag, dispatch, publication) wait for the owner's explicit resumption.

## 3. Owner's steps

The owner does each of these. The agent never does them.

1. Merge the O-2 pull request.
2. Create the tag. The exact command, with no placeholder, is given after the merge, once the
   agent has confirmed:
   - the tag is absent;
   - the ruleset is active;
   - HEAD descends from X;
   - the delta holds records only.
3. In GitHub, open Actions → **publish** → Run workflow. Choose branch `main`, release
   `v0.8.0-rc.1` and image `pipeline`, then approve the `aws-publish` job.

## 4. Publication results (pending)

| Item | Value | Level |
|---|---|---|
| Workflow run | pending | — |
| Build duration | pending | — |
| Rebuild duration and same image ID (runner reproducibility) | pending | — |
| SBOM (SHA-256) | pending | — |
| Grype (Critical, High) | pending | — |
| Registry scan (Critical, High) | pending | — |
| Provenance attestation | pending | — |
| Digest, and the registry's digest | pending | — |
| Publication time | pending | — |
| Cost | USD 0.00 to 0.01; storage of the image already in the persistent stack's USD 0.31 a month | estimate |
| Human interventions | O-2 pull request merge, tag, dispatch, job approval, digest pull request merge | — |
| Failures and limitations | pending | — |

**Stop criteria (D-91):**
- the candidate identity diverges;
- EEF conformance fails;
- the rebuild diverges;
- Grype or the registry scan reports a Critical finding;
- the digest diverges;
- the provenance fails;
- the budget is exceeded;
- the scope changes unexpectedly.

**After a stop:**
- nothing is retried automatically;
- the tag is never moved or deleted;
- an image already published is kept and recorded;
- a code fix needs a new candidate (rc.2).

## 5. Pre-publication validation and the lifecycle window (2026-12-13)

After the O-2 pull request (#58) merged at 15:08:04Z (merge commit
`9274e46972661c0d69c2db948355d262f95dfa34`), the owner resumed O-2. Before the tag, the agent ran
the existing checks only. It added no control.

### 5.1 Checks that passed (measured)

| Check | Result |
|---|---|
| CI on `main` at `9274e46` | six jobs succeeded (adapters, checks, lint, mutations, security, terraform) |
| X | `da0b69f58f15cb726181a02082862d65e997e622`, the merge commit of #57 |
| Candidate | `v0.8.0-rc.1` authorized at X; approval row D-93 |
| Delta X → `9274e46` | records only (nine paths, section 2); `candidate.py` condition 11 passes |
| `publish.yml` | SHA-256 `c06622f57c5583b2b78cb49c1feb548740ec3c86ef8d5fd3225fcbf36b6088d9`, equal to the template at X and to `approved-publish.json` |
| Tag `v0.8.0-rc.1` | absent, locally and on the remote |
| Ruleset `protect-release-tags` | active on `refs/tags/v*`: deletion and update refused, no bypass actor |
| Environment `aws-publish` | branch policy and the owner as required reviewer, unchanged |
| EEF | conformance K1–K9 passes (kit 1.0.0 as published), `tests/test_eef_aws.py` 22 OK |
| Open pull requests | only #49 (O-3), a draft |

### 5.2 The impediment

`publish.yml` runs `tools/release/candidate.py --publish --from-tag` **online**. Condition 8
requires, for each required test, a successful job on X or on an ancestor within the last 200
commits (`tools/release/gate.py`, `GitHub(depth=200)`). The four lifecycle requirements
(`lifecycle[success|failure|cancel|timeout]/verify`) had no such run:

- the newest lifecycle run was on `5211bc1` (2026-12-08), **243 commits** before X;
- the window allows **200**;
- the dispatched `lifecycle` workflow runs only when someone dispatches it, so nothing had renewed it.

The publish run would have stopped at its identity guard, after the tag. The tag cannot move
(`protect-release-tags`), so the fix would have needed a new candidate (rc.2).

**Why the earlier checks missed it.** The pre-pin simulation (0.8-43) ran the suite and
`candidate.py` with `--offline`, which skips condition 8. The online run of `candidate.py` before
the tag found it. This is the first online run of the publication's own identity check.

### 5.3 Resolution, with the candidate unchanged (owner-approved, 2026-12-13)

No code, workflow, test or criterion changed. The agent pushed a temporary branch,
`lifecycle-at-x`, at X, with no commit of its own. It then dispatched the existing `lifecycle`
workflow on that branch, once per scenario. The workflow at X was checked first:

- permissions `contents: read`, plus `actions: write` for the cancel scenario's self-cancel only;
- no `id-token`, no secret, no environment, no AWS credential action;
- dummy keys, and moto at `127.0.0.1:55666`;
- `simulate.py` accepts only the fake backend on loopback.

| Scenario | Run | Head | Run conclusion | `verify` | Duration |
|---|---|---|---|---|---|
| success | 49127101291 | X | success | success | 62 s |
| failure | 49127104009 | X | failure (by design) | success | 47 s |
| cancel | 49127106536 | X | cancelled (by design) | success | 70 s |
| timeout | 49127109372 | X | failure (by design) | success | 247 s |

All measured: dispatched 15:20:51Z, all four completed by 15:25:05Z; 7 min 6 s of run time in
all; GitHub Actions billable time 0 ms (public repository). Incremental AWS cost USD 0.00: no
AWS call was made.

`candidate.py v0.8.0-rc.1 --publish --commit X --head 9274e46`, online: every condition passes,
the four lifecycle requirements included. The only failure left is "tag not created", which the
owner's tag resolves. With the tag simulated in a throwaway clone (no remote, never pushed,
deleted after), the same check with `--from-tag` returns **admitted**.

Human interventions: the owner approved the resolution and renewed the AWS SSO session.

**Future improvement (not implemented; the code is fixed at X).** Run `candidate.py` online, and
renew the dispatched lifecycle runs on the commit, before pinning a candidate. Backlog 0.8-44.

### 5.4 AWS state before the tag (read only; no Cost Explorer)

| Item | State |
|---|---|
| Leases | four objects, all `released` (A1a and A1b validations, 2026-12-12) |
| Registry | `registry/deployments.json`: 0 entries |
| Watchdog | schedule `pdr-watchdog-hourly` `DISABLED`; no mode override in the function's environment |
| ECR | `pdr-images/pipeline`: tags `IMMUTABLE`, scan on push on, 0 images |
| Temporary resources | none: 0 instances, NAT gateways, VPC endpoints, non-default VPCs, Elastic IPs, ECS clusters, RDS instances or clusters, load balancers |
| Tag index | seven stale `glue:session` entries without the project's tags, while `glue list-sessions` returns 0. Like the VPC endpoint entries at the session close, not the project's resources |
| Budgets | the two USD 50 budgets: actual USD 0.00 month to date, forecast USD 0.304 |
| Financial room | USD 50 total, USD 15 reserve: O-2 estimate USD 0.00 to 0.01 and the C1 cap of USD 3 fit |

**Pre-publication result: GO.** The tag and the dispatch are the owner's.
