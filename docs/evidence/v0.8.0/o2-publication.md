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
