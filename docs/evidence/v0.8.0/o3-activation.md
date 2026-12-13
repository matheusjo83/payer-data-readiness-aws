# O-3: activation of the operational campaign workflow (D-94)

The record of block O-3 is filled in as the block runs. Figures are labelled **measured**,
**estimate** or **pending** (EEF principles, ADR 0012).

## 1. Scope (D-94, 2026-12-13)

**Authorized:**
- close #49 with an explanation;
- this records-only pull request:
  - `.github/workflows/campaign.yml` as a byte-for-byte copy of `infra/github/templates/campaign.yml` at X;
  - `infra/github/templates/approved-campaign.json`;
  - D-94;
  - the narrative records;
- tests;
- read-only queries for the C1 go/no-go.

**Not authorized:**
- the C1 dispatch (its own authorization);
- C2 and C3;
- Terraform apply;
- IAM, environment, secret or ruleset changes;
- the watchdog's real mode;
- A-80;
- any change of the candidate;
- the v0.8.0 release;
- deleting registry images.

## 2. Why #49 was closed, not rebased

#49 changed the campaign template, `check_repo.py` (the activation table, the A1b exception) and
the guard tests. All of that reached X through #53 (ADR 0011): at X, the template already has
`disable-retry: true` in its seven credentials steps, and `check_repo.py` lists the campaign path
in its activation table. Merging #49 as it was would have changed code after X, and the
candidate would have been refused. A rebase would have needed a force push. #49 stays closed,
with its history. This pull request carries only the two activation files and the records.

## 3. Delta and checks (before the merge)

| Path | Change | Rule (ADR 0011) |
|---|---|---|
| `.github/workflows/campaign.yml` | the A1b validation-only copy replaced by the template at X; SHA-256 `58e8a688c4f08e3d815b427dec9620a58a876eb1c09e3cea588a8142fd419783` | activation, byte for byte |
| `infra/github/templates/approved-campaign.json` | added: template path, active path, SHA-256 of the template at X | activation manifest |
| `docs/05-approvals.md` | D-94 appended | append-only |
| this record, the O-2 record (§9, §10), status, handoff, work log | narrative | narrative records |

The checks run on the branch are in the pull request.

## 4. After the merge

| Step | Who | State |
|---|---|---|
| Read the workflow state through the API (not assumed) | agent | pending |
| Enable the workflow if it is `disabled_manually` | owner | pending |
| C1 go/no-go, 17 items, read only | agent | pending |
| C1 dispatch | owner, under its own authorization | not authorized |
