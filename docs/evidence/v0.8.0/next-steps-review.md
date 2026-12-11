# Review before the watchdog and any AWS step (2026-12-11)

Offline review, authorized by the owner after PR #12 was merged (`6334336`). No AWS call, no
Terraform run, no commit at the time of writing. Spend USD 0.00.

Related records:
- decisions A-72 to A-76, W1 and W2:
  [document 21, sections 14 and 15](../../21-watchdog-lease-integration.md);
- the intent-to-call window and the session policies by job:
  [document 19, 12.6 and 12.7](../../19-cleanup-workflow-design.md);
- the IAM validation protocols and the state of the guardrails plan:
  [document 20, sections 4 and 5](../../20-iam-validation-matrix.md).

## 1. k6 image (A-53, D-65; C3 only)

| Item | State (measured, `k6` workflow run on `main` at `11c345a`, 2026-12-11) |
|---|---|
| Upstream image | `grafana/k6:2.4.0`, pinned by digest in `upstream.lock` (upstream v3.7.0 to v3.9.0, `make fhir-perf`) |
| Vulnerability | CVE-2026-4738, Critical, in `zlib 1.3.2-r0`; fixed in `1.4-r0` |
| Scanner on the upstream digest (job `upstream`, amd64 and arm64) | **fails by design**: Critical 1, High 32, Medium 27, Low 8, Unknown 9; blocking 1, waived 0. Kept visible; no waiver (D-65) |
| Derived image `images/k6` | the same digest with `apk upgrade --no-cache zlib` alone, asserting `zlib=1.4-r0`; user 12345, working directory and entrypoint unchanged |
| Integrity checks (job `derived`, every build) | `/usr/bin/k6` SHA-256 equal to the base image's; package list equal to the base's except `zlib-1.3.2-r0` → `zlib-1.4-r0`; user, working directory and entrypoint equal; `k6 v2.4.0 (commit/dd9395906d)` |
| Scanner on the derived image | **passes**: Critical 0, High 31, Medium 27, Low 8, Unknown 9; blocking 0 |
| Change since 2026-12-08 | Unknown went from 1 to 9 on both images (scanner database update); no change in Critical |
| Not yet done | the derived image has a local image ID only. The build fetches the Alpine index, so it is not byte-reproducible. A **validated digest needs a registry push**, which only C3's authorization covers (0.8-07 `publish.yml`). Not published |
| Effect on campaign gates | none on C1 or C2 (k6 is not part of them). **C3 stays blocked** until a fixed k6 digest is validated (D-65). The `k6` workflow's `upstream` jobs keep failing on every run that touches its paths; that is the intended signal |

Upstream fix: the 2.4.0, v2 and latest tags were pushed 2026-11-12 (read 2026-12-08). A new
official image with the fixed zlib would replace the derived image. Not re-checked today (no
external call made for this review).

## 2. Tests not run locally: proposal

### 2.1 The 28 integration tests (`tests/integration/`)

**They run on every pull request in CI.** The `adapters` job starts PostgreSQL 16 (legacy and
catalog, logical decoding) and the S3 emulator, installs `psql`, fetches and prepares the
pinned upstream, builds the slot-check Lambda package, and runs them. PR #12: `Ran 28 tests in
65.9 s, OK`. They are skipped only on a workstation without `PDR_INTEGRATION=1`.

Proposal for a local run (offline, no AWS):

- **Dependencies:**
  - Docker;
  - the pinned `postgres:16` digest from `ci.yml`;
  - the `pdr-legacy-db:ci` image built as in CI;
  - the S3 emulator as in CI (moto server on loopback);
  - `psql` (a wrapper that calls `/usr/bin/docker exec`, not the project shim);
  - `tools/upstream/fetch.sh` and `prepare.sh`;
  - `tools/lambda/build_slot_check.sh`;
  - the `PDR_TEST_*` variables of `ci.yml`.
- **Steps:** reproduce the CI job's "Start PostgreSQL 16" step with the same ports on 127.0.0.1,
  then `PDR_INTEGRATION=1 python -m unittest discover -s tests/integration -t .`. Remove the
  containers afterwards.
- **Effort:** 30 to 60 min the first time, mostly image pulls and builds (estimate); about
  2 min per later run.
- **Risks:**
  - port clashes with other local work;
  - leftover containers and volumes;
  - the fetch step downloads the pinned upstream from GitHub (network, not AWS).
- **Acceptance:** 28 run, 0 skipped, 0 failed, the same as CI; the containers removed.

### 2.2 `tests/test_docker_shim.py::test_local_without_real_docker_is_a_config_error`

**It does not need a real Docker CLI: it needs the absence of one.** It checks the shim's error
when no Docker CLI exists in `/usr/bin` or `/bin`, and it skips itself when one exists. Docker is
installed on this workstation and on GitHub's runners (the `checks` job skips it too), so **it
runs nowhere today**.

Two options:
- (a) run it in a container without Docker, with the repository mounted read-only;
- (b) make the paths the shim searches configurable, so the test can point at an empty
  directory. This is a code change for later approval.

**Recommended:** (b), because it then runs in CI on every pull request. (a) is a one-off check
meanwhile.

- **Effort:** (a) 10 min; (b) about 30 min with its test (estimate).
- **Acceptance:** the test runs, not skips, and passes.

## 3. Effort record (consolidated; for the technical article)

Times from the local system clock (UTC) and from GitHub's job timestamps. The local wall-clock
spans are **observations, not proof of engineering effort**: the session's clock spans look
short against the work they contain, and no separate human working time was measured.
Overlapping times are not added together.

| Category | Value |
|---|---|
| **Estimate** given before the documentation phase | 1 h 30 to 2 h (an estimate, kept as given) |
| **Wall clock observed**, documentation and review phase (PR #12) | 14:57:49Z to about 15:16Z (about 19 min; not counted as effort) |
| **Wall clock observed**, this review phase | 15:28:09Z to the end of this review (no commit) |
| **Tool execution** (measured, sequential, not overlapping): | |
| — unit suite, standard library | 13.0 to 13.3 s a run |
| — whole suite with development dependencies (447 tests) | 223.6 s |
| — moto-backed modules (115 tests, before PR #12) | 189.3 s |
| — mutation run, 28 mutations | 75.9 s and 71.7 s |
| **CI wait** (GitHub timestamps; overlapped with local work, not added to it): | |
| — `96885ec` (PR #11 fix) | 6 min 32 s |
| — PR #12 | 7 min 32 s (452 s observed by the local watch) |
| — the `adapters` job on PR #12 | 7 min 9 s, including 28 integration tests in 65.9 s |
| **Human interventions** (owner) | merged PRs #10, #11 and #12; interrupted one command to ask for the remaining time and chose "code and tests first"; authorized each phase |
| **AI-assisted work** | all code, tests, documents and checks in these phases were produced by Claude Code; the owner reviewed and merged |

**Rework:**
1. PR #11 CI fix: an executable bit missing (EXE001), and nine `check_repo.py` findings that the
   local run missed because the files were untracked.
2. A local rebase was undone before any push.
3. The mutation runner's first copy filled `/tmp`.
4. Two mutation mistakes were rewritten.
5. The review commit missed PR #11's merge and needed PR #12.
6. A memory file was overwritten and then restored; the safe update rule is now in use.

**Defects found and corrected:**
1. `Lease.ensure()` passed after the local deadline (code).
2. A retried release was reported as lost (code).
3. `*DoesNotExist` codes were not treated as gone in `Executor.delete` (code).
4. Nine test gaps found by the mutation run.
5. The verify job had an unused `actions: read`.
6. Document 21 gave the cleanup's `max_runtime_s` as 3600 instead of 2700 (documentation).
7. Plan and verify were described together as "read only" (documentation).
8. The break-glass lease had no platform bound, a risk not recorded until this review.
9. The D-78 plan files are stale for the watchdog package (finding).

## 4. Critical path to C1 (as of `6334336`)

Legend: **done**; **offline** (implemented and tested offline, not validated on AWS); **open**
(not built); **decision** (awaiting the owner).

| # | Item | State | Depends on | Authorization needed | Effort left (estimate) |
|---|---|---|---|---|---|
| 1 | OIDC trust, V-1, guardrails root, environments and secrets (0.8-01 to 0.8-03) | **done** | — | — | — |
| 2 | G1, G2, A-70, A-71 IAM and the D-78 fix (0.8-12) | **offline**; plan stale for the watchdog package | — | a new guardrails plan from `main`; then the apply | 30 min plan review; apply 15 min |
| 3 | IAM validation, level M (and M-pre) | protocol ready | 2 (M-pre needs only the plan) | a session for simulation | 1 to 2 h |
| 4 | Emergency cleanup (0.8-04) | **offline** (PRs #11, #12) | 2 | moving `cleanup.yml` into `.github/workflows/`; then a `plan` run (level A2) | 30 min each |
| 5 | Lease, level A1 (conditional writes on the real bucket) | protocol ready | 2 | a session for the test | 30 min |
| 6 | **Campaign side of the lease in `campaign.py`** (gate 7) | **open** | — | offline implementation approval | part of 7 |
| 7 | `tools/lifecycle/campaign.py`, the C1 controller: live preflight, registry entry before apply, deploy, smoke, export, destroy, audit, lease | **open** (the template refers to it; it does not exist) | 6 | design and offline implementation approval | 1 to 2 days (estimate, the largest item) |
| 8 | Environment `aws-preflight` with the account ID secret, used by `campaign.yml` | **open**: the environment does not exist (GitHub API, 2026-12-11) | — | the owner creates it, or the template changes | 10 min (owner) |
| 9 | C1 images: digest-pinned smoke images reachable by the campaign | **open**: the delivery path to the campaign's registry is not settled (relates to 0.8-07 `publish.yml`) | 7 | design approval; image publication is its own authorization | to be estimated with 7 |
| 10 | Watchdog lease integration and act mode (0.8-13, gate 3) | **decision** A-72 to A-76; W1, W2 | 2, 6 | approval, then offline implementation, then apply, then activation | 4 to 6 h implementation and tests; activation steps per A-75 |
| 11 | Break-glass hardening (`timeout` wrapper, `max_runtime_s` assertion; document 19, 12.7) | proposed | — | offline implementation approval | 1 h |
| 12 | Recovery procedure (gate 4) | **done** as a document (document 19, section 10; document 21, section 12) | — | — | rehearsal under A-76 |
| 13 | Cost limits verified (gate 5): C1 USD 2.16 to 2.26 of USD 3; project USD 50 | **done** offline (estimate) | — | re-check at the C1 window | 10 min |
| 14 | Explicit C1 authorization (gate 6; D-72 records the approval in principle) | **decision** | 1 to 13 | the owner | — |
| 15 | IAM validation, level C (rows 4, 6, 9, 11, 12) | happens in C1 | 14 | the C1 authorization | — |

**v0.8.0 items not on the C1 path (kept, with their gates):**
- 0.8-05 (Cost Explorer in the cost model, `reconcile.yml`);
- 0.8-06 (benchmark credentials, mandatory before C2);
- 0.8-07 (`publish.yml`, before registry publication and C3);
- 0.8-08 (Access Analyzer, best effort in C1, mandatory in C2);
- 0.8-09 (FHIR validation instability; the v0.7.0 tag run stays **NOT SHOWN EQUIVALENT** for
  matched x86_64);
- 0.8-10 (upstream v3.10.0, after C1 and before C2);
- 0.8-11 (watchdog reservation after a quota increase);
- the release v0.8.0 itself (separate approval; needs C1 to C4 evidence).

**Manual steps for the owner on this path:**
- merges;
- create `aws-preflight` (or approve a template change);
- authorize each of: the plan, the apply, the level M session, the A1 session, moving
  `cleanup.yml`, its `plan` run, the watchdog decisions and activation, C1.

## 5. Critical path to C1, updated (as of `52005fc`, 2026-12-11, evening)

**Merged:** #13, #14, #15 and #16 (`52005fc`).

**Open, all offline and spending nothing:**
- #17: break-glass;
- #18: this documentation;
- #19: restores the watchdog mutations lost in a merge;
- #20: decisions A-77 to A-80 and W4;
- #21: A-81 registry and `publish.yml`;
- #22: test 20.

The plan of `6334336` is stale. The watchdog package changed with #16 (source hash `775e9f85…`
then `847dec2b…`); it stays historical evidence and is never applied.

| # | Item | State | Depends on | Authorization needed | Effort left (estimate) |
|---|---|---|---|---|---|
| 1 | OIDC trust, V-1, guardrails root, environments and secrets | **done** | — | — | — |
| 2 | Guardrails change: G1, G2, A-70, A-71, W1, W2 (`main`); `breakglass` holder (#17); A-81 registry, denies and publish scope (#21); A-80 and W4 if approved | **offline**; no valid plan | merges of #17, #19, #21; the owner's decision on A-80 and W4 (both change the plan) | **one** new plan after those; then the apply | plan and review 45 min; apply 15 min |
| 3 | IAM validation, level M of the new plan, including the registry, publish and pull scenarios | protocol ready | 2 (plan) | a read-only simulation session (authorized, gated by 2) | 1 to 1.5 h |
| 4 | Emergency cleanup (0.8-04) | **offline** | 2 | moving `cleanup.yml`, then a `plan` run (A2) | 30 min each |
| 5 | Lease, level A1 (and W4's conditions, if approved) | protocol ready | 2 | a test session | 30 to 45 min |
| 6 | Campaign controller | **offline** (`main`); A-77 to A-79 presented (#20) | the decisions | the owner | A-79 (b): 1 h offline |
| 7 | `aws-preflight` and `PDR_STATE_BUCKET` | **step-by-step ready** ([setup](aws-preflight-setup.md)) | — | the owner creates them | 7 min (owner) |
| 8 | C1 image | **offline** (#21): registry, denies, digest guard, template | 2 (apply creates the registry) | `aws-publish` and its secret; moving `publish.yml`; one publication | build and publish 1 h; reproducibility may need a fix (hypothesis) |
| 9 | Watchdog | **offline** (`main`); test 20 (#22) | 2 | act mode under A-75 (not for C1 by default) | — |
| 10 | Break-glass wrapper | **offline** (#17) | — | merge | — |
| 11 | Recovery procedure | **done** (document) | — | — | rehearsal under A-76 |
| 12 | Cost controls | **approved** (D-80 section 9); decision logic in the [reassessment](c1-cost-reassessment.md), section 5 | — | — | — |
| 13 | C1 workload | **presented** (A-79, #20): recommendation (b) | — | the owner | — |
| 14 | Explicit C1 authorization | **decision** | 1 to 13 | the owner | — |
| 15 | IAM validation, level C | happens in C1 | 14 | the C1 authorization | — |

**Order from here:**
1. The owner reviews and merges #19, #17, #21, #22, #20 and #18. #19 first: it restores
   mutations. #21 and #17 change the guardrails plan.
2. The owner decides A-80 and W4: implement now, or defer past C1. Either answer fixes the plan's
   content. **The plan waits for this answer** (D-80 section 7).
3. One connected plan on the merged `main`, then a level-M simulation (authorized, gated by 1 and
   2).
4. The apply, under its own authorization. It creates the registry and updates the policies.
5. `aws-preflight` and `PDR_STATE_BUCKET`, then `aws-publish`, then one publication of the
   pipeline image (each under authorization).
6. A-77 to A-79 decided. A-79 (b) adds the SMART writer step to the controller (offline).
7. Levels A1 and A2, then the C1 authorization.

**Files that invalidate a guardrails plan:**
- every file under `lifecycle/` except `pdr_lifecycle/fake.py`, which is the watchdog package
  (#21 changes `cleanup.py`);
- `infra/terraform/modules/iam-guardrails/**`;
- `infra/terraform/modules/budget-guardrails/**`;
- `infra/terraform/modules/image-registry/**` (new with #21);
- `infra/terraform/roots/guardrails/**`;
- `.terraform.lock.hcl`;
- the provider versions.

Record the SHA-256 of the sources with each plan, as for `6334336`. Compare them before any apply,
and re-plan on any difference.
