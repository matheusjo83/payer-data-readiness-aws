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
| Image | `sha256:15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f` (pipeline), tag `v0.8.0-rc.1` in the registry | `images/digests.json` (digest pull request), from run 49132773691 |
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

## 4. Publication results

| Item | Value | Level |
|---|---|---|
| Workflow run | first run 49128327489, stopped (§6); second run [49132773691](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/49132773691), succeeded (§7) | measured |
| Build duration | 2 min 9 s (first run); 1 min 51 s (second run) | measured |
| Rebuild duration and same image ID (runner reproducibility) | 1 min 31 s (first run) and 1 min 16 s (second run); image ID `sha256:9b85d870…7666b62f` on all four builds of the two runs | measured |
| SBOM (SHA-256) | `84ba3e8e…8c4577` (second run); differs from the first run only in the document namespace and creation time (§7.2) | measured |
| Grype (Critical, High) | 0, 104 (both runs; blocking 0, waived 0) | measured |
| Registry scan (Critical, High) | 0, 17 (Medium 11, Low 3); basic scan on push, one scan for the digest | measured |
| Provenance attestation | attested: SLSA provenance v1, Sigstore public-good certificate, Rekor log index 4378850790 (§7.3) | measured |
| Digest, and the registry's digest | `sha256:15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f` in both runs; equal to the SHA-256 of the registry's manifest | measured |
| Publication time | release tag added during the second run's `publish` job (16:20:29Z → 16:21:35Z); end to end 15:32:30Z → 16:21:40Z, including the stop and the diagnosis | measured |
| Cost | incurred during O-2: about USD 0.00 (no compute in AWS; inbound transfer free). Recurring: ECR storage of one image, 0.33 GiB, about USD 0.03 a month at USD 0.10 per GB-month (§8) | estimate |
| Human interventions | #58 merge; approval of the lifecycle resolution; SSO renewal; tag; first dispatch and approval; approval of one re-dispatch; second dispatch and approval; digest pull request merge (pending) | measured |
| Failures and limitations | lifecycle window (§5.2, 0.8-44); scan waiter race (§6, 0.8-45); one re-dispatch; attestation checked through the GitHub API and the certificate, not with a full local Sigstore verification (§7.3) | measured |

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

## 6. First publish run: stopped at the registry scan wait (2026-12-13)

Run [49128327489](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/49128327489),
dispatched by the owner at 15:32:30Z on `main` (`9274e46`), inputs `v0.8.0-rc.1` and `pipeline`.
The owner created the annotated tag `v0.8.0-rc.1` on X beforehand.

### 6.1 Job `build` (15:32:35Z → 15:38:50Z): passed (measured)

| Step | Result |
|---|---|
| Candidate identity (online, `--from-tag`) | **admitted**: tag on X, executing commit `9274e46`, records-only delta, the four lifecycle runs of §5.3 recognized |
| Build (bases pinned by digest) | 15:32:51Z → 15:35:00Z (2 min 9 s) |
| Smoke test, offline | 21 of 21 `ok` |
| Rebuild without cache | 15:35:09Z → 15:36:40Z (1 min 31 s). Image ID `sha256:9b85d8700fcba67fa4698e5180624996eba7f7742210bcd23ee2d7557666b62f` and manifest `sha256:4c63e42a…7da83` on both builds: **reproducible on the runner** |
| SBOM (syft v1.33.0, pinned by digest) | SHA-256 `2f4f7005682d49d353952a98814d37d14edc9b80d139bbbe5c7ec55896624a79` |
| Grype | PASS: Critical 0, High 104, Medium 101, Low 19, Negligible 77; blocking 0, waived 0 |
| Archive | SHA-256 `e249201cec58b75bfc6d8e6e0c68ddd69966545ae0e35925620ce523f1668293` |

### 6.2 Job `publish` (owner approval; 16:07:18Z → 16:08:36Z): stopped

| Step | Result |
|---|---|
| Integrity (archive hash and image ID, before any credential) | passed |
| OIDC credentials (publish role) | passed |
| Push | pushed at 16:08:29Z under the tag `c-da0b69f58f15-49128327489`. Digest `sha256:15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f` (16 layers, 358,493,134 bytes) |
| Registry image = build | passed: the manifest's config digest is the build's image ID |
| `aws ecr wait image-scan-complete` | **failed at 16:08:31Z**, 2 s after the push: `ScanNotFoundException`. The waiter ends on that error instead of polling |
| Scan gate, release tag `v0.8.0-rc.1` in ECR | not reached: the release tag was **not** added |
| Provenance attestation | skipped: no attestation |
| Evidence | the digest record was written incomplete and refused by `image_digests.validate`, as designed (empty digest, no scan, provenance missing). The partial artifact is kept (run artifacts, 90 days) |

### 6.3 Diagnosis (read only, after the run)

- The registry's basic scan on push **completed at 16:08:47Z**, 18 s after the push:
  Critical 0, High 17, Medium 11, Low 3.
- The registry holds one image, the digest above, with only the candidate tag. The manifest's
  SHA-256 equals the digest, and its config is the build's image ID.
- **Cause:** a race in `publish.yml`. The waiter ran before the scan existed, and
  `ImageScanComplete` fails on `ScanNotFoundException`. The image, its scan and its identity are
  sound.
- **No D-91 stop criterion was met:**
  - the identity was admitted;
  - the rebuild matched;
  - no Critical finding, in Grype or in the registry;
  - no digest divergence;
  - the provenance was not attempted, so it did not fail;
  - the budget held;
  - the scope did not change.
  The run stopped on a workflow defect. Following the instruction, nothing was retried.

**Kept:** the tag `v0.8.0-rc.1` (not moved), the pushed image and its candidate tag (not
deleted), the logs and the partial artifacts.

**Cost (estimate):** ECR storage of 0.36 GB, about USD 0.04 a month at the USD 0.10 per GB-month
list price; the push is free inbound data transfer. Within the O-2 envelope and far from the
budget.

**Workflow defect, for a later candidate (code fixed at X):** wait for the scan to exist before
the waiter, or poll `describe-image-scan-findings` and treat `ScanNotFoundException` as pending.
Backlog 0.8-45.

## 7. Second run: one owner-authorized re-dispatch (2026-12-13)

The owner approved one controlled re-dispatch, with the candidate kept: an explicit exception, not
an automatic retry. A third attempt, a manual release tag in the registry, a hand-made
attestation and any gate bypass were excluded.

### 7.1 Checks before the re-dispatch (read only)

- X, the tag `v0.8.0-rc.1` (annotated object `7ac38156…`, on X), D-93 and the candidate entry
  (`authorized`, X) were unchanged on `main` at `9274e46`.
- `publish.yml` still had the template's SHA-256 (`c06622f5…88d9`).
- The registry held one image, the digest of §6, with only the candidate tag, and the scan
  `COMPLETE` with no Critical finding. No `v0.8.0-rc.1` tag existed in the registry.
- No workflow run was in progress. The four leases were released, the watchdog `DISABLED`, the
  budgets at USD 0.00 actual.
- **Idempotence:** with no release tag, the workflow pushes again under a new, unique candidate
  tag, so an immutable tag cannot collide. The equality of the digest was not presumed: an equal
  image ID does not imply an equal manifest digest.

### 7.2 Run 49132773691 (dispatched by the owner at 16:14:42Z; `main` at `9274e46`)

| Step | Result (measured) |
|---|---|
| Candidate identity (online, `--from-tag`) | **admitted**; same conditions as the first run |
| Build | 16:14:59Z → 16:16:50Z (1 min 51 s), image ID `sha256:9b85d870…7666b62f`, manifest `sha256:4c63e42a…7da83` |
| Smoke test, offline | 21 of 21 `ok` |
| Rebuild without cache | 16:16:57Z → 16:18:13Z (1 min 16 s), same image ID and manifest: reproducible |
| SBOM | SHA-256 `84ba3e8ed26bb92ccf3f87cfd8a3a2d876aacdbef9e3b0c746a9b046ce8c4577` |
| Grype | PASS: Critical 0, High 104, Medium 101, Low 19, Negligible 77; blocking 0 |
| Archive | SHA-256 `7b96561da0c91395b78c63031ca4a387fcb509f944f3aa1ac1d57980d92e412b` |
| `publish` job (owner approval) | 16:20:29Z → 16:21:35Z |
| Integrity, then OIDC credentials | passed |
| Push | under `c-da0b69f58f15-49132773691`. Digest `sha256:15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f`, **the same as the first run** |
| Registry image = build | passed (config digest = image ID) |
| Scan wait and gate | passed: the digest's scan already existed (completed 16:08:47Z, during the first run). Critical 0, High 17 |
| Release tag `v0.8.0-rc.1` | added on the digest, and checked |
| Provenance | attested (§7.3) |
| Evidence | digest record complete, `image_digests.validate` passed; sanitizer: no replacement needed |

**Why the SBOM and archive hashes differ between the runs (measured, not a divergence).**
- The two SBOMs differ only in `documentNamespace` (a random UUID) and `creationInfo.created`
  (a timestamp). The rest is equal, 195 packages in each.
- The two archives (`docker save`) have the same members, the same blobs, and identical
  `manifest.json` and `index.json`. Only the modification time of the `blobs/sha256/` directory
  entry differs, which is the export time.
- The image ID, the build manifest and the registry digest are identical across the runs.

**Registry after the run:** one image, the digest above, with three tags:
`c-da0b69f58f15-49128327489`, `c-da0b69f58f15-49132773691` and `v0.8.0-rc.1`. No image was deleted.

### 7.3 Provenance (read through the GitHub API)

- **Attestation:** one, of type `application/vnd.in-toto+json` with SLSA provenance v1. Subject
  `pdr-images/pipeline` at the digest above.
- **Workflow:** `.github/workflows/publish.yml` at `refs/heads/main`. The resolved dependency is
  the executing commit `9274e46`, and the invocation is run 49132773691, attempt 1.
- **Signing certificate:** issued by `sigstore-intermediate`, valid 16:21:30Z to 16:31:30Z, SAN
  `…/.github/workflows/publish.yml@refs/heads/main`.
- **Transparency log:** a Rekor DSSE entry, log index 4378850790.
- **Code identity:** the provenance names the executing commit (the workflow identity, ADR 0011).
  The code's commit, X, comes from the tag and is recorded in `images/digests.json` (`commit`)
  and in the run's `identity.json`.
- **Limitation:** the local GitHub CLI has no `attestation` command. The signature chain was not
  verified locally end to end: the bundle, statement, certificate and log entry were inspected.
  A full verification (`gh attestation verify` or `cosign verify-attestation`) remains possible
  at any time.

### 7.4 The two runs, side by side

| | Run 49128327489 | Run 49132773691 |
|---|---|---|
| Result | failure, at the scan wait | success |
| Push → scan query | 2 s; `ScanNotFoundException` | scan already present |
| Scan completed | 16:08:47Z, 18 s after the push | the same scan |
| Image ID | `sha256:9b85d870…7666b62f` | the same |
| Registry digest | `sha256:15c1a61b…5385b32f` | the same |
| Grype / registry Critical | 0 / 0 | 0 / 0 |
| Release tag, provenance | not reached | added, attested |
| Run duration | 15:32:30Z → 16:08:51Z, including about 28 min of approval wait | 16:14:42Z → 16:21:40Z, including about 1 min of approval wait |

**Rework:** one extra full run, about 7 minutes, and two owner interventions: the re-dispatch
approval and the dispatch with its environment approval. Without the race, the first run would
have succeeded: everything the gates check was equal in the two runs.

## 8. O-2 result and costs

**Result:** the candidate `v0.8.0-rc.1` (code X) is published as `pdr-images/pipeline` at
`sha256:15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f`. The image is
reproducible, scanned with no Critical finding (Grype and the registry), and attested.
`images/digests.json` records it, for this candidate and commit. **O-2 is complete when the
digest pull request merges.** The five identities (ADR 0011):

- **code:** X through the tag;
- **authorization:** `9274e46`, D-93;
- **workflow:** run 49132773691 of `publish.yml` at `9274e46`;
- **image:** the digest;
- **execution:** not applicable to a publication.

| Cost | Value | Level |
|---|---|---|
| Incurred in AWS during O-2 | about USD 0.00: no AWS compute (builds run on GitHub runners); ECR push inbound transfer is free; API calls of the publish role and the read-only checks are not billed | estimate |
| Recurring | ECR storage of one image, 358,493,134 bytes (0.33 GiB): about USD 0.03 a month at USD 0.10 per GB-month. The two pushes share one digest, so there is no second copy | estimate |
| GitHub Actions | 0 billable minutes (public repository) | measured |
| Budgets, month to date | USD 0.00 actual, USD 0.304 forecast (before this storage appears) | measured |
| Envelope | total USD 50, reserve USD 15, C1 cap USD 3 (estimate USD 2.48 for two lifecycles), guardrails about USD 0.31 a month: unchanged | decision |

## 9. O-2 closure (2026-12-13)

The digest pull request #59 merged at 16:38:38Z (merge commit
`1611508e377d30e1d1911cd1e8e4207a933bf086`). Checks at that commit (measured):

- `main`, locally and on the remote, at `1611508`.
- `candidate.py v0.8.0-rc.1 --campaign C1-smoke --from-tag --head 1611508 --images images/digests.json`,
  online: **admitted**. Every condition passes, the image digest included. The records-only delta
  since X holds.
- The registry's `v0.8.0-rc.1` tag is on `sha256:15c1a61b…5385b32f`, and the SHA-256 of the
  registry's manifest equals the digest.
- EEF conformance K1–K9 passes.
- §5 to §8 keep the evidence of both runs.

**Limitations kept:**
- The SBOM and the archive are not byte-identical across runs: a namespace UUID and a timestamp
  in the SBOM, and one directory time in the archive.
- Grype (104 High, on the SBOM) and the registry's basic scan (17 High) are different scanners
  with different databases. Their counts are recorded apart, never added or compared.

**Temporary branch:** `lifecycle-at-x` was deleted after the closure. It pointed at X and had no
commit of its own. The four lifecycle runs stay attached to X by their head commit, and
`candidate.py` still recognizes them after the deletion. No tag was affected.

**O-2 is complete.**

## 10. Provenance: complementary verification (2026-12-13)

The attestation for the digest (GitHub attestation 80602380) was checked locally, offline after
download, with OpenSSL and the Python standard library. The image, the attestation and the
workflow were not modified.

| Check | Result |
|---|---|
| Bundle | Sigstore bundle v0.3, a DSSE envelope with an in-toto statement and SLSA provenance v1 |
| Signature | the DSSE signature over the PAE encoding verifies with the certificate's public key: **Verified OK** |
| Subject and digest | `pdr-images/pipeline`, SHA-256 `15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f` |
| Certificate | issued by `sigstore-intermediate` (O=sigstore.dev), valid 16:21:30Z to 16:31:30Z |
| Certificate identity (Fulcio extensions) | issuer `token.actions.githubusercontent.com`. Repository `matheusjo83/payer-data-readiness-aws`, ref `refs/heads/main`, commit `9274e46`. Build signer `publish.yml@refs/heads/main`, trigger `workflow_dispatch`. Run 49132773691 attempt 1, environment `aws-publish`, GitHub-hosted runner, public repository |
| Rekor entry | kind `dsse` 0.0.1, log index 4378850790. Its payload hash, signature and verifier certificate match the bundle |
| Inclusion | the RFC 6962 Merkle path from the entry leads to the proof's root hash, which equals the checkpoint's root (tree size 31,786,036) |
| Candidate identity | the certificate names the executing commit `9274e46` (the authorization). The code's commit, X, comes from the tag and is recorded in `images/digests.json` and `identity.json` (ADR 0011) |

**Not verified (limitation):**
- the certificate chain up to the Fulcio root;
- the checkpoint's and the inclusion promise's signatures under the Rekor public key;
- the signed timestamp.

These need the Sigstore trust root and a verifier, such as `gh attestation verify` or
`cosign verify-attestation`. The installed GitHub CLI has no `attestation` command, and
downloading a verifier was not done in this session. The trust anchoring stays **pending**: it
is not presumed, and it is carried into the C1 go/no-go.
