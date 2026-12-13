# ADR 0011 — Candidate identity: ancestor pin with a records-only delta

Status: **accepted** (owner, 2026-12-13: option (a) of [O-2 preparation](../evidence/v0.8.0/o2-preparation.md), section 2) · Date: 2026-12-13 · Release: AWS v0.8.0 (C1 prerequisite)

Refines the candidate of B3 (D-89, `tools/release/candidate.py`).

## Context

- **What the workflows required.** Both `publish.yml` and the operational `campaign.yml` run on
  `main`, and both required that the candidate's pinned commit be the commit they run on. They
  read that pin from `release-gates.json` in that same checkout.
- **Why that never passes.** A commit cannot contain its own hash, so every candidate run would
  be refused: the workflows failed closed, but could never pass.
- **The sequence.** The authorization has to land after the code it authorizes, then the
  publication's digest record, and then the activation of `campaign.yml`. Each is a later commit
  on `main`.

## Decision

The candidate has five identities, kept apart:

| Identity | What it is | Where it is checked |
|---|---|---|
| **Code** | The pinned commit X, reached through the tag `vX.Y.Z-rc.N`. The tag must point at X, and the `v*` tag ruleset forbids moving or deleting it. | `candidate.py --from-tag`: the tag's commit equals the pin |
| **Authorization** | The executing commit H on `main`, which holds the candidate entry (status `authorized`, `commit` = X) and the approval row. The record names H and the SHA-256 of `release-gates.json` at H. | `candidate.py --head H` reads the gates and approvals at H |
| **Workflow** | The run: `GITHUB_WORKFLOW_REF`, `GITHUB_WORKFLOW_SHA`, run ID and attempt. | Recorded in `identity.json` and in the digest record's `executor` |
| **Image** | The digest pushed by `publish.yml`, built from X. The digest record's `commit` is X, and its `executor` is the run. | `images/digests.json`, checked by `candidate.py --images` and before deploy |
| **Execution** | The campaign's deployment ID and run, together with the four identities above. | The campaign's stage records and evidence package |

**Conditions** (`tools/release/candidate.py`, in addition to the B3 ones):
- X is an ancestor of H.
- Every path changed from X to H is a record, and each record's change keeps its meaning:

| Path | Allowed change |
|---|---|
| `release-gates.json` | Only the candidate's own entry, and only these changes: `commit` from null to X, never repointed; `status` forward only (proposed → authorized → consumed, or → retired); `recorded_aws_spend_usd` only up; `decision` text. The cap, the campaigns, the required tests and every other entry are fixed. |
| `docs/05-approvals.md` | Append-only, because `gate.py` and `candidate.py` read it. |
| `images/digests.json` | The record of this candidate, at X. |
| `.github/workflows/publish.yml`, `.github/workflows/campaign.yml` | Byte-for-byte copies of their templates at X. This is the controlled activation: the reviewed bytes are part of the candidate's code, and only their copy into the workflow directory comes later. |
| `infra/github/templates/approved-publish.json`, `approved-campaign.json` | Must name the template and the path, with the template's SHA-256 at X. |
| `docs/collaboration/HANDOFF.md`, `WORK_LOG.md`, `docs/status.md`, `docs/04-release-plan.md`, `docs/evidence/v0.8.0/*.md` | Narrative only. No tool reads them as input (a test keeps this true), so there is no wildcard on `docs/`. |
| `docs/evidence/v0.8.0/campaigns/**` | Only added, never changed or deleted. These are the durable copies of a campaign's evidence packages, so the second C1 execution keeps the same candidate. |

Anything else changed after X refuses the candidate: source, dependencies, Dockerfiles, Terraform,
scripts, operational settings, other workflows, tests, the required-test registers, or a deletion.

**Build from the code.** `publish.yml` runs the check on H, then checks out the tag's commit and
builds from it. Its `SOURCE_DATE_EPOCH` is X's commit time, so the reproducible build is X's. The
CI results that the candidate check reads are those of X.

**Campaign.** The campaign runs H's workflow, which is X's template, and H's tools, which are X's.
It deploys the image of the digest record at X, with Terraform that is X's. The delta rule is what
makes that true.

## Integration order

1. Merge everything that affects the candidate's content or execution. That is this change, then
   the Evidence Collector. X is the resulting merge commit on `main`, with its CI green.
2. **O-2 pull request (records only):**
   - authorize the candidate (status, commit X, approval row);
   - activate `publish.yml` (copy and manifest).
   The owner creates the tag at X, after the tag ruleset exists.
3. Dispatch `publish.yml`. It builds from X and pushes immutably. The digest record then goes to
   `images/digests.json` by pull request (a record).
4. **O-3 pull request (records only):** activate `campaign.yml` (copy and manifest). Then read
   the workflow state, enable it, and dispatch C1.

The A1b copy keeps its own exception at the campaign path until step 4. `check_repo.py` accepts
either the A1b copy or the reviewed operational copy there. Going back to the A1b copy after step 4
would be a workflow change after X, which the candidate refuses.

## Consequences

- **Authorization and code can be separate commits** without weakening any gate: the tag, the CI
  of X, the approval row, the spend cap and the digest record stay as strict as before.
- **A candidate cannot be quietly repointed.** A different pin would need a different tag (the
  ruleset forbids moving it), and the delta check also refuses it.
- **Any code fix after X needs a new candidate number** (rc.2). The number is never reused.
- **Limits.** The tag ruleset is a repository setting, created by the owner, and is not enforced
  by this repository's code. Without it, a moved tag is still refused when the pin and the tag
  disagree, but deletion and re-creation at the same commit cannot be told apart.

## Alternatives

| Option | Why it was not chosen |
|---|---|
| (b) Authorization outside the repository (an environment variable or an approval comment) | Moves the authorization out of the reviewed repository, against D-40's model. |
| (c) Trust the tag alone | Weaker: the tag would be the only binding. |
