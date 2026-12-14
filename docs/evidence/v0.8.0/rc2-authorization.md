# v0.8.0-rc.2: candidate authorization at X2 (D-96, records only)

Recorded 2026-12-13. Figures are **measured** unless labelled. This pull request holds records
only (ADR 0011). The operational steps that follow (tag, publication, digest record, O-3
enablement, go/no-go, C1) each need the owner's authorization; they are listed in section 5.

## 1. Identity of X2

| Item | Value |
|---|---|
| Commit (X2) | `c331c789fbbff490563fecd169f8873f5cefbae1`, the merge commit of #68 (2026-12-14 00:07:28Z) |
| Includes | ADR 0014 corrections (#62), guardrails topic identification (#63), keyed cleanup handoff (#64), recovery records (#65), pre-pin check and IAM replay fixes (#66), pre-pin view of the gates in `test_prepin` (#68) |
| Workflow templates at X2 | `publish.yml` SHA-256 `5f69889a…3fa3d9`; `campaign.yml` SHA-256 `58e8a688…419783` (unchanged since rc.1) |
| Image | pending: the pipeline digest from the publish run. Its digest is not assumed equal to rc.1's |

**First X2, dropped (negative result).** `b129bfd` (merge of #66) passed CI, the four lifecycle
scenarios and `prepin.py`, but this pull request's first CI failed: `test_prepin` asserted the
live `release-gates.json` (rc.2 `proposed`). The pre-pin simulation done for rc.1 had been
skipped. Fixed in #68; the records were then simulated on it (unit suite, standard library and
moto: 862 OK each; `check_repo` 0 findings) before X2 moved to its merge.

## 2. Checks on X2 (reused, not repeated locally)

| Check | Result |
|---|---|
| CI on X2 (`ci.yml`, six jobs) | run 49182896578: success (reused; not repeated locally) |
| Lifecycle, simulator only (no AWS credential in `lifecycle.yml`) | runs 49182911901 (success), 49182914686 (failure), 49182917385 (cancel), 49182920021 (timeout): `success` ends `success`; the other three end failed or cancelled by design with `verify` success |
| `tools/release/prepin.py --version v0.8.0-rc.2 --commit X2` | **may be pinned**: 18 of 18 checks pass (section 2a) |
| Authenticated IAM replay (`iam_simulate.py`, owner's profile, read only, code of #66) | 421 rows, 0 mismatches (353 allowed, 68 denied, as expected), across the five GitHub roles |
| Real cleanup role | 13 services read in the recovery's cleanup plans and execute (runs 49171125364, 49174396399, 49174478987) |
| Guardrails | applied from `5dd0b22` (2 added, 5 changed, 0 destroyed); the post-apply plan showed no changes. #63 to #66 changed no IAM; the watchdog package hash differs until a later authorized apply (no functional change; watchdog disabled, dry run) |

### 2a. Pre-pin check (run on X2 before this pull request, online, read only)

All pass: candidate form (versions contract); requirements entry present; defined once;
proposed and unpinned; spend cap cumulative (USD 2.99); required tests `ci-green`,
`security-scans` (CI on X2; the images job of `1611508`, an ancestor within the 200-commit
window), `policy-tests`, `release-gate-check`, `deploy-blocked-by-default`, and the four
`lifecycle-simulation-*` (their `verify` jobs on X2); the four lifecycle scenarios on the exact
commit. Result: `v0.8.0-rc.2 at c331c78: may be pinned`.

## 3. Delta between X2 and this pull request (ADR 0011, records only)

| Path | Change | Rule |
|---|---|---|
| `release-gates.json` | v0.8.0-rc.2: `proposed` → `authorized`, `commit` null → X2, decision text | the candidate's own entry; forward only |
| `docs/05-approvals.md` | D-96 appended at the end | append-only |
| `.github/workflows/publish.yml` | added, byte-for-byte copy of its template at X2 | activation |
| `infra/github/templates/approved-publish.json` | added: rc.2 at X2, template SHA-256; rc.1 in `history` | activation manifest |
| `infra/github/templates/approved-campaign.json` | candidate rc.1 → rc.2 at X2 (same template SHA-256); rc.1 in `history` | activation manifest |
| this record, status, handoff, work log, backlog | narrative | narrative records |

v0.8.0-rc.1 stays `retired` (set in #62), with its commit, tag, image, digest record,
attestation and evidence unchanged.

## 4. Finance (reconciled in #62, unchanged)

USD 50 total, USD 15 protected reserve, USD 3 C1 allocation. rc.1: recorded USD 0.01 (the
conservative maximum of the unavailable billing and the operations estimate; attempt 1 never
reached apply); the USD 1.08 floor of attempt 1 stays on record. rc.2 cap USD 2.99, cumulative
with rc.1, enforced by `candidate.py`. Projection (estimate): USD 2.47 (controller formula) and
USD 2.49 (cost model) with attempt 1, both within the cap. The recovery's own steps cost no
charge (estimate: IAM, read-only calls, a Lambda code update).

## 5. Operational authorization package (to be authorized by the owner, not executed here)

See the pull request description for the package with its preconditions, manual steps and stop
criteria: tag `v0.8.0-rc.2`, publication, digest and provenance validation, digest record,
O-3 enablement, go/no-go, C1 cycle 1, and C1 cycle 2 conditioned on cycle 1 and the owner's
decision.

## 6. EEF 1.0.0 record (official framework; 72 indicators, 58 required, 13 checkpoints)

EEF 1.0.0 stays the official experimental framework; no indicator changed.

**Recovery of `smoke-12131709-1158` (0.8-50).**

| Item | Value |
|---|---|
| Cleanup plans | 5 (49163578314 `inconsistent`; 49165544900 `inconsistent`; 49171125364 `clean`; plan job of 49171278579 `clean`; 49174396399 `clean`) |
| Cleanup executes | 2 (49171278579 refused before any action; 49174478987 `clean`, registry `audited-clean`, lease released) |
| Defects corrected | 3: guardrails topic tag read (#63); keyed handoff refused an empty plan and raised on a non-empty one (#64, counted as the two halves of one path: empty plan, keyed execute) |
| Design gap | 1: plan salt visible in public step logs (0.8-53, #64) |
| Pre-pin defects (after the recovery) | 3: `prepin.py` read lifecycle run conclusions; `iam_simulate.py` context account (#66); `test_prepin` asserted the live gates and failed this records pull request's first CI (#68) |
| Owner interventions (recovery and pre-pin) | disable `campaign.yml`; merges #62 to #68; 7 cleanup dispatches; 1 guardrails apply authorization; approvals of the recovery close and of this step |
| Rework | 5 pull requests after the implementation (#63, #64, #66, #68, and the records #65); one X2 dropped (`b129bfd`) and the four lifecycle scenarios run again; one IAM-level alternative drafted and dropped before review (#63) |

**Independent audit, two runs (kept apart).**

1. First run, **invalid as evidence**: the administrator inventory was started from the owner's
   checkout on branch `eef-kit-official`, whose `lifecycle/` predates ADR 0014. It failed with a
   `KeyError` (no `protected` field in that code's output) before producing a result. Not used.
2. Repeated from a worktree whose `lifecycle/` equals `main` (checked with `git diff --quiet`):
   0 resources of the deployment, no listing error in the 13 services, the watchdog and the
   guardrails topic under `protected`, 1 bucket outside the campaign space (the state bucket).
   This is the audit result.

**Development process (owner's decision of 2026-12-13: impact-based testing).**

| Measure | Before | After |
|---|---|---|
| Local validation per correction | full unit suite (standard library about 36 s, moto about 330–365 s), all mutations (more than 10 min), Terraform check (about 4 min) | targeted tests and the change's own mutations, about 2–5 min |
| CI per pull request (six required jobs; critical path) | 11 to 14 min (measured on three runs) | unchanged; the CI optimization is deferred so as not to delay rc.2 |
| Full local suites repeated before an equivalent CI | yes | no (CI results for the same commit reused) |

Times for the session's implementation and waits are approximate (no common clock between the
session and the runs); they are not filled with zeros. NOT SHOWN EQUIVALENT is kept. The
experiment is not classified as a success. The second cycle stays NO-GO until the owner decides
after cycle 1.
