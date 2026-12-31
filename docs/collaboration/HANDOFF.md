# Development handoff

## Verified checkpoint — 2026-12-30 (Claude Code, D-125, development resumed)

**Start here.** rc.8 is retired without a tag ([record](../evidence/v0.8.0/rc8-retirement.md)). `main` was `d4efbfe`, equal to GitHub, with no run in progress; five Dependabot pull requests (#126 to #130) are open and are not part of this work.

- **D-125:** three pull requests, merged by the owner: security gate and CI (0.8-109, 0.8-110, 0.8-113, 0.8-115), which contains the records (0.8-109 to 0.8-114 registered); recovery on object storage and isolation (0.8-111).
- **Pull request 2, `security-gate-d125`:** [document 29](../29-security-gate.md). It also holds the two gates of D-126 ([ADR 0017](../adr/0017-integration-and-operation-gates.md)), so it is merged **first** and brings the commits of pull request 1. `operational-security` and `images` stay red on `main` for real findings, until the baseline is replaced. Publication is disabled.
- **#133 merged by the owner on 2026-12-30** (`main` = `7c5d36f`; same tree as the reviewed `dff08af`), and #131 with it (D-127). `publish.yml` is no longer in `main`. `operational-security`, `images` and `k6` are red on `main` on purpose: do not correct them before the new baseline.
- **Pull request 3, `s3-recovery-d125`:** [document 30](../30-object-storage-recovery.md). Offline and simulated; nothing applied. After #133; judged by the gate of `main`.
- **Waits for the original project's final release:** the pin, both patches, images, equivalence, a new C1 baseline, the next candidate. Its shared recipes (0.8-114) are authorized in that project's session.
- **Waits for the owner:** the second reading of the bill of rc.5 to rc.7; the design of the next campaign, with the frozen Synthea dataset (0.8-112).
- Never push the local branch `security-alignment-d123`. No AWS operation, tag, publication, candidate or campaign; watchdog and schedules disabled; NOT SHOWN EQUIVALENT; USD 0.00.

## Verified checkpoint — 2026-12-23 (Claude Code, upstream v3.10.0 adopted offline)

**Then:** this checkpoint, and [document 18, section 7](../18-upstream-v3.10.0-impact.md#7-implementation-log-and-differences-d-110).

- Branch `upstream-v3.10.0`, pull request #121 (D-74, D-110). Offline; no AWS call, IAM change, tag or image publication.
- Separate delivery, planning only: branch `c2-design`, the C1 repeatability plan and the C2 design.
- Found on the way: the adapted side of the equivalence matrix had not run since 2026-12-12 (0.8-98, fixed). Cause of 0.8-09 established; its proposal waits for the owner.
- **History:** the first three equivalence matrices failed, each for a recorded cause ([summary](../evidence/v0.8.0/equivalence-51345476082.md)). The matrix with method 2 passed, below. Still unknown: why
  the CARIN validator stopped once on arm64 (27 of 27 repetitions passed). No retry, tolerance or exclusion was added.
- **Done (D-111, D-112):** both targeted tests ran once; method 2 of the matrix is implemented and tested offline ([record](../evidence/v0.8.0/equivalence-method-2.md)).
- **Done, consolidated validation at `776a493`** ([record](../evidence/v0.8.0/final-validation-776a493.md)): the matrix with method 2 passed, 6 of 6. The regression **failed**: 0 regressions,
  1 pending (size of the Parquet files; the only reference control had the same value as the v3.10.0 run).
- **Done, regression method 2 (D-113)**, offline ([record](../evidence/v0.8.0/regression-method-2.md)): five judging controls per side, the rule, its calibration, the Parquet investigation.
- **D-114:** that memory increase is accepted for C1 only, up to 1.5 times v3.9.0 per operation and side. Before C2: 0.8-101 (memory at 1x, 10x, 30x) and 0.8-102 (performance gates).
- **Done:** the regression with method 2 passed at `947f6bf`, one run ([record](../evidence/v0.8.0/regression-51410989139.md)). 79 measurements are inconclusive: no evidence of equal performance.
- **Done (D-115):** C1 twice in local containers at `af30e64`, one dispatch: passed, exact values equal ([record](../evidence/v0.8.0/c1-local-51414317898.md)). Simulated, not AWS evidence.
- **Done (D-116):** that baseline is approved, `tools/contract/c1-expected.json`, bound to v3.10.0 and the inputs; the sanitizer is corrected (0.8-103) and proved on the existing artifacts.
- **Done:** #121 merged on 2026-12-23.
- **Done offline (D-117):** AWS identifiers in published records contained; no credential found; publication barrier, fail closed, in its own pull request ([ADR 0016](../adr/0016-publication-barrier.md)).
- **Done:** #122 merged on 2026-12-23: the C1 repeatability plan and the C2 design, planning only. C2 is not started.
- **Done:** the barrier merged (#123). The review of the public artifacts and logs ended: no other exposure, no credential.
- **Done offline (0.8-104):** an AWS run is compared with the approved baseline (`tools/contract/compare_aws.py`); the smoke stage records the exact values. Proved on rc.7's evidence.
- **Done:** 0.8-104 merged (#124).
- **Prepared offline (D-118):** the [authorization package of rc.8](../evidence/v0.8.0/rc8-authorization-package.md), draft pull request, rc.8 `proposed`. No tag, image or AWS operation.
- **D-119 applied:** the 12 conditions of execution 2, the [security review](../evidence/v0.8.0/rc8-security-review.md), the consolidated authorization with times and stop points, the [effort record](../evidence/v0.8.0/effort-record-rc8.md).
- **D-120 applied:** the Python versions of the pipeline image are fixed (0.8-106) and proved equal to the validated ones; the 12 High CVEs are [accepted](../evidence/v0.8.0/rc8-accepted-vulnerabilities.md) for the two executions of rc.8 only.
- **Next:** the owner's merge of #125. Then, each with its own authorization: the bill of rc.5 to rc.7, the operational authorization (package, section 6.4), later execution 2. rc.8 stays `proposed`.
- **Blocked:** the C1 repetition, C2, C3, v0.8.0. NOT SHOWN EQUIVALENT on AWS.

## Verified checkpoint — 2026-12-23 (Claude Code, derived EEF reports)

**Start here:** this checkpoint, then the [derived reports](../evidence/v0.8.0/eef-editorial/README.md).

- Branch `eef-editorial`, pull request #120: `tools/eef_report`, reports of the seven attempts and the fixture, collector fixes
  for later runs (0.8-58, 0.8-96), `docs/status.md`. Offline; no AWS call; no IAM, Terraform or workflow change; the kit is unchanged.
- **Approved by the owner on 2026-12-23**, after eight corrections (review score 94, then 98 of 100). Generator 1.1.0 consolidated; package r2 is the
  editorial reference of rc.7. It is also the reference for a future editorial standard of the three clouds; the other repositories are not changed now.
- Backlog 0.8-57 to 0.8-61 and 0.8-96 done; what stays unavailable is in the [gap table](../evidence/v0.8.0/eef-editorial/README.md#gaps).
- **Next:** the owner's manual merge. Then a consolidated proposal for the C2 prerequisites, with the adoption of upstream v3.10.0 (D-74) and the
  repeatability strategy of C1. A proposal only. Also open: the articles.
- **Blocked:** execution 2, C2, C3, v0.8.0. NOT SHOWN EQUIVALENT.

## Verified checkpoint — 2026-12-22 (Claude Code, C1 rc.7 execution 1)

**Start here:** this checkpoint, then the [rc.7 execution 1 record](../evidence/v0.8.0/c1-rc7-execution-1.md).

- Run 51197284240: **C1-smoke completed functionally in AWS**, 11 tasks, no retry; dbt 396 passed, 6 known warnings, 0 errors;
  58 of 58 required indicators. Destroy, audit and independent audit clean. NOT SHOWN EQUIVALENT unchanged.
- rc.7 is `consumed`, USD 0.20 booked (D-109): C1 booked USD 1.02, balance USD 2.98; billing of rc.5 to rc.7 pending.
- History for the articles: [seven attempts](../evidence/v0.8.0/c1-seven-attempts.md).
- **Budget:** USD 50 total, USD 15 reserve, C1 cap USD 4.00: unchanged. Reconcile the bill of rc.5 to rc.7 when it is available.
- **Pull requests:** none open after #119. **AWS:** no work in progress, nothing deployed; the boundary change of D-108 is applied.
- **Evidence:** the full package of the seven attempts is with the owner, outside the repository; the owner makes an independent copy.
- **Next, the owner's choice:** the editorial EEF backlog (0.8-57 to 0.8-61, 0.8-96) and the articles, offline; or the C2 prerequisites (v3.10.0
  assessment after C1, D-74; 0.8-06 credentials); or a repetition of C1, which needs a new candidate.
- **Blocked:** execution 2, C2, C3, v0.8.0: each needs its own approval, and a new run needs a new candidate.
- **Not proven:** repetition, continuous CDC, API, dashboard, SMART flows. NOT SHOWN EQUIVALENT.

## Verified checkpoint — 2026-12-22 (Claude Code, C1 rc.6 execution 1)

**Start here:** this checkpoint, then the [rc.6 execution 1 record](../evidence/v0.8.0/c1-rc6-execution-1.md).

- Run 51185400363: `prepare` passed in AWS (0.8-24 proven); `lakehouse-full-refresh` was refused by the permissions boundary in
  its first state (0.8-95). Export, destroy and audit succeeded; independent audit clean. No retry.
- rc.6 retired with USD 0.14 recorded (D-107); C1 balance USD 3.18. The fix is offline; rc.7 is `proposed`.
- **Next:** the owner's authorization of the [rc.7 package](../evidence/v0.8.0/rc7-authorization-package.md), which includes one IAM apply.
- **Blocked:** execution 2, C2, C3.

## Verified checkpoint — 2026-12-22 (Claude Code, C1 rc.5 execution 1)

**Start here:** this checkpoint, then the [rc.5 execution 1 record](../evidence/v0.8.0/c1-rc5-execution-1.md).

- Run 51160080592 failed in `prepare`, state `Synthea`: the staged inputs never reach the task (0.8-24, now blocking).
  Export, destroy and audit succeeded; registry `audited-clean`, lease released, independent audit clean. No retry.
- rc.5 retired with USD 0.16 recorded (D-105); C1 balance USD 3.32.
- Done offline: 0.8-24, 0.8-91, the preventive review and the new R-1 ([review](../evidence/v0.8.0/c1-contract-review.md)).
- rc.6 is `proposed`, with its [package](../evidence/v0.8.0/rc6-authorization-package.md) (cap USD 3.32).
- **Next:** the owner's review. 0.8-93 (`wal2json` on RDS) is answered: the default version is 16.13, not affected; repeat the
  query in the go/no-go.
- **Blocked:** any new candidate until the owner approves the review and the contract run; execution 2, C2, C3.

## Verified checkpoint — 2026-12-21 (Claude Code, 0.8-75 accepted; rc.5 design proposed)

**Start here:** this checkpoint, then the [rc.5 design proposal](../evidence/v0.8.0/rc5-design.md).

- `main` `e5663aa` (#86, 0.8-75), accepted in the real CI; `protect-main` requires seven checks.
- Branch `acceptance-075-records`: the acceptance record, 0.8-80 (no scheduled runs), 0.8-82 (`cryptography` pin), the
  backlog and the rc.5 proposal. The owner pushes its workflow commit (the automation account has no workflow scope).
- **Next:** the owner's decisions in section 6 of the proposal, then the offline implementation of rc.5.
- **Blocked:** any new candidate until 0.8-76, 0.8-77, 0.8-81 and 0.8-83 are resolved; cycle 2 (0.8-74), C2, C3, watchdog
  activation, GCP or Azure. The evidence bucket stays retained (0.8-79).

## Verified checkpoint — 2026-12-16 (Claude Code, C1 rc.4 cycle 1 and recovery)

**Start here:** this checkpoint, then the [rc.4 cycle 1 record](../evidence/v0.8.0/c1-rc4-cycle-1.md).

- C1 rc.4 cycle 1 (run 49917263176) failed in smoke (0.8-76) and its destroy was refused (0.8-77). Recovered:
  cleanup execute 49946278042 with `evidence=keep`; lease released; registry `destroyed`, not `audited-clean`; the
  evidence bucket is the only retained resource (0.8-79). Independent audit clean of compute, network and temporary
  IAM. Watchdog `DISABLED`, dry run. C1 balance about USD 2.48 (estimate).
- `main` `3fae87b`; this records pull request is the only open one.
- **Next, in order:**
  1. The owner merges this records pull request.
  2. 0.8-75: revalidate the eight-patch package on the new `main`, then the owner applies it (`git am`) in a draft pull request; acceptance runs (full, editorial, records, a negative mix).
  3. Only after the real CI proof and the owner's final authorization: `mutations` and `classify` required.
  4. Then the rc.5 design for 0.8-76 and 0.8-77, for approval.
- **Blocked:** any new candidate until 0.8-76 and 0.8-77 are fixed; cycle 2 (0.8-74), C2, C3, watchdog activation, GCP or Azure.

## Verified checkpoint — 2026-12-16 (Claude Code, rc.4 published; digest recorded)

**Start here:** this checkpoint, then the [rc.4 publication record](../evidence/v0.8.0/rc4-publication.md).

- Tag `v0.8.0-rc.4` on X4' `505032b`; `main` `b5bf6ea` (records only since X4').
- Digest `sha256:692a35f99de72fb46a61f6263b631b7d7dfdebd5c9e742830770d721e4a2c366` (publish run 49695437989),
  Critical 0, provenance attested; `candidate.py --images` admitted with the digest record.
- **Next:** after the owner merges the digest record, O-3 and the go/no-go, then the owner's C1 cycle 1 dispatch.
  After that attempt and its cleanup: CI/CD optimization first (0.8-75).

## Verified checkpoint — 2026-12-16 (Claude Code, D-99: rc.4 authorized at X4')

**Start here:** this checkpoint, then the [rc.4 authorization record](../evidence/v0.8.0/rc4-authorization.md).

- Guardrails applied from X4 (0/3/0). The X4' plan has no changes. Watchdog `DISABLED`, dry run.
- rc.4 is `authorized` at X4' = `505032b` (the merge commit of #81), with a USD 2.73 cap.
- **Next:**
  1. The owner merges this records pull request and creates the tag `v0.8.0-rc.4` on X4'.
  2. Then `candidate.py --from-tag`, `publish.yml` (approved in `aws-publish`), the provenance verification, the digest record pull request, O-3, go/no-go and C1 cycle 1, dispatched by the owner.
- **Recovery rule:** a `cleanup.yml` recovery is complete only after an independent read-only audit that reads IAM directly (D-99).
- **Priority after the next C1 attempt** (whatever its result, once cleanup and recovery are complete): **CI/CD optimization first** (backlog 0.8-75). Do not start it before.
- **Blocked:** cycle 2 (0.8-74), C2, C3, watchdog activation, budget changes, GCP or Azure.

## Verified checkpoint — 2026-12-15 (Claude Code, rc.4 prepared offline)

**Start here:** this checkpoint, then the [rc.4 implementation record](../evidence/v0.8.0/rc4-implementation.md).

- R2 recovery confirmed live: `smoke-12150119-3eff` `audited-clean`, lease released, no residual, watchdog
  `DISABLED` (dry-run by default).
- rc.4 implementation pull request (branch `rc4-sfn-validation`): 0.8-66 (deploy and cleanup), 0.8-70 (roles left
  in the state), rc.3 retired with USD 0.25, rc.4 proposed with a USD 2.73 cap.
- **Next:**
  1. The owner merges the pull request; its merge commit is X4.
  2. The single operational package: guardrails plan from X4 (expected 0/3/0, including a code-only watchdog
     update), apply, authenticated IAM simulation, lifecycle on X4, pre-pin, rc.4 authorization records, tag,
     publication, provenance verification, digest record, O-3, go/no-go, C1 cycle 1.
- **Not authorized:** applies, IAM changes, the rc.4 tag, publication, C1, cycle 2, C2, C3, watchdog activation,
  budget changes, GCP or Azure.

## Verified checkpoint — 2026-12-15 (Claude Code, C1 rc.3 cycle 1 failed; recovery complete)

**Start here:** this checkpoint, then the [rc.3 cycle 1 record](../evidence/v0.8.0/c1-rc3-cycle-1.md) and
backlog rows 0.8-66 to 0.8-69 in `docs/04-release-plan.md`.

- C1 rc.3 cycle 1 (run 49437070391): 125 of 130 created, no tag error (D-1 proven); five state machines failed on
  `states:ValidateStateMachineDefinition` (implicit deny); destroy refused on the RDS-managed secrets.
- Recovery: #75 (RDS-managed secret, proven association) and #76 (state probe for SNS topics) merged; final cleanup
  execute 49514855560 clean; registry `audited-clean`; lease released; watchdog `DISABLED`; independent read-only
  check: 0 campaign resources; permanent resources present.
- Cost: about USD 0.25 for rc.3 cycle 1 (estimate, list prices; billing pending); C1 balance about USD 2.73.
- Evidence originals (sanitized, checksummed) are in the owner's local evidence store, not in the repository.
- **Not authorized:** IAM apply, rc.4 tag or publication, a new C1, cycle 2, C2, C3, watchdog activation, finance
  changes, GCP or Azure changes.
- **Resume (Claude and Codex), next session:** rc.4 preparation, offline first: 0.8-66 (the narrowest scope for the
  validation call), a read-only CloudTrail review of the deploy role's calls and the contract review (provider
  operations, validation calls, implicit resources, destroy dependencies, recovery permissions, export and retention,
  post-provision operations), separating observed, offline-validated and unproven; 0.8-68 and 0.8-69 reviews. Then
  one consolidated operational package for the owner's approval.

## Verified checkpoint — 2026-12-15 (Claude Code, rc.3 published; digest recorded)

**Start here:** this checkpoint, then the [rc.3 publication record](../evidence/v0.8.0/rc3-publication.md).

- Tag `v0.8.0-rc.3` on X3 `d701c9d`; `main` `a951831` (records only since X3).
- Digest `sha256:826aa04db5bab03b63d8c2439f7cd18abf79ca74a32c43511d42fdd742a13e70` (publish run 49428521400),
  Critical 0, provenance attested; `candidate.py --images` admitted with the digest record.
- **Next (D-98 step 7):** after the owner merges the digest record, O-3 (the campaign manifest already names rc.3;
  `campaign.yml` state checked) and the go/no-go, then the owner's C1 cycle 1 dispatch.

## Verified checkpoint — 2026-12-14 (Claude Code, rc.3 authorized at X3; guardrails applied, D-98)

**Start here:** this checkpoint, then the [rc.3 authorization record](../evidence/v0.8.0/rc3-authorization.md).

- `main` at X3 `d701c9d` (merge of #72; #70 and #71 merged before), six required checks green (run 49416113936).
- Guardrails applied from X3 (2 added, 2 changed, 0 destroyed, including a code-only watchdog Lambda update);
  post-apply no changes; watchdog `DISABLED`, dry run. Authenticated IAM simulation 442 rows, 0 mismatches.
- Lifecycle four scenarios verified on X3; `prepin.py` may be pinned (18 of 18). 0.8-65: no regression.
- **Next (D-98, the owner's steps in bold):** **merge this records pull request**, **create the tag
  `v0.8.0-rc.3`** on X3, then publication and digest validation, the digest record, O-3 and go/no-go, and **the C1
  cycle 1 dispatch and `aws-campaign` approval**. Not authorized: cycle 2, C2, C3, alternative B, watchdog
  activation, more IAM changes, retries, finance changes.

## Verified checkpoint — 2026-12-14 (Claude Code, C1 rc.2 cycle 1 failed; ADR 0015, D-97)

**Start here:** this checkpoint, then the [cycle 1 record](../evidence/v0.8.0/c1-rc2-cycle-1.md) and
ADR 0015 (`docs/adr/0015-tag-on-create-control-tags.md`, PR #70).

- C1 rc.2 cycle 1 (run 49388094230) failed in `deploy`: `DenyControlTagRewrite` denied tagging at creation
  (IAM, Logs, Secrets Manager, RDS, ECS, SNS). Destroy 45 of 45; audit clean; S-1 left the registry `destroyed`.
- Recovery (owner-authorized): cleanup plan 49390074497, execute 49390468831 → `audited-clean`. Leases 6 of 6
  released, watchdog `DISABLED`, 0 campaign resources.
- D-97: ADR 0015 alternative A approved (PR #70); B not authorized; S-1 approved. Read-only IAM simulation:
  34 scenarios, 0 mismatches ([record](../evidence/v0.8.0/adr-0015-iam-simulation.md)).
- rc.2 keeps its identity; it is refused once the fix lands (ADR 0011), so C1 needs rc.3.
- **Next:** one offline implementation package for rc.3 (D-1, S-1, IAM matrix creation context, targeted
  review), then one consolidated operational approval package (guardrails apply, rc.3 tag, publish, O-3, C1).
  Not authorized yet: any of those operations, alternative B, finance changes.

## Verified checkpoint — 2026-12-14 (Claude Code, session close: C1 cycle 1 ready, GO)

**Start here:** this checkpoint, then [rc.2 publication](../evidence/v0.8.0/rc2-publication.md).

- `main` at `00799e5` (merge of #69), six required checks green (run 49191424746). No open pull request.
- rc.2 `authorized` (D-96), X2 `c331c789fbbff490563fecd169f8873f5cefbae1`, tag `v0.8.0-rc.2`; digest
  `sha256:5d60baeb…8f82b` recorded; `candidate.py --from-tag --images`: admitted. Full provenance
  verification passed (Sigstore chain, Rekor).
- **O-3 done:** the owner enabled `campaign.yml` (state `active`); no campaign dispatched.
- **C1 go/no-go: GO**, 17 of 17 (read only, 2026-12-14): registry `smoke-12131709-1158`
  `audited-clean` (the only entry); all 5 leases `released`; watchdog schedule `DISABLED`; 0 resources
  tagged `pdr:campaign`; budgets USD 50, month spend 0.00, forecast 0.30 (AWS budget figures);
  `aws-campaign` needs the owner's approval.
- **Finance:** USD 50 total, USD 15 reserve, USD 3 C1 cap; rc.1 USD 0.01 recorded; rc.2 cap USD 2.99;
  C1 projection USD 2.47 to 2.49 (estimates, gross list prices; nothing billed is confirmed).
- **EEF 1.0.0** stays the official framework (72 indicators, 58 required for C1, 13 checkpoints,
  K1–K9 offline). The C1 attempt 1 package (run 49138425217, `campaign-report`, expires 2027-03-13)
  was downloaded and verified (41 checksums, EEF manifest clean, sanitizer 0 replacements) and kept
  outside the repository for the C1 evidence pull request. NOT SHOWN EQUIVALENT unchanged.
- Editorial backlog 0.8-57 to 0.8-61 (not C1 blockers); 0.8-56 (tag-triggered workflows).
- **Next (owner):** `gh workflow run campaign.yml --ref main -f release=v0.8.0-rc.2 -f campaign=C1-smoke -f execution=1`,
  then approve `aws-campaign`. Agent: follow read only, apply the stop criteria, collect the EEF
  package, export, cleanup and audit; report; cycle 2 only after full success of cycle 1 and the
  owner's decision. No C2 or C3.

## Verified checkpoint — 2026-12-14 (Claude Code, rc.2 published, D-96 steps 1 to 4)

**Start here:** [rc.2 publication](../evidence/v0.8.0/rc2-publication.md).

- Tag `v0.8.0-rc.2` at `c331c78` (owner); `candidate.py --from-tag` admitted.
- `publish.yml` run 49187482014: digest `sha256:5d60baebe749b79f5e4156e219e07f7e442a8ef2b87c2d141ee191c68d58f82b`,
  registry scan Critical 0 / High 17, SLSA v1 attestation (Rekor 4384235678). `images/digests.json` now names rc.2;
  rc.1's record stays in git history and in `o2-publication.md`.
- `gh attestation verify` (CLI 2.107.0, checksum verified): passed; four negative controls refused.
- **Next:** owner merges the record; O-3 (`gh workflow enable campaign.yml`);
  go/no-go; C1 cycle 1 (owner dispatch). Cycle 2 only after cycle 1 succeeds and the owner decides.

## Verified checkpoint — 2026-12-13 (Claude Code, rc.2 authorized at X2, D-96)

**Start here:** [rc.2 authorization](../evidence/v0.8.0/rc2-authorization.md).

- X2 `c331c789fbbff490563fecd169f8873f5cefbae1` (merge of #68): CI run 49182896578 green; lifecycle
  49182911901 to 49182920021 verified; `prepin.py` may be pinned; IAM replay 0 mismatches.
- Records: rc.2 `authorized` at X2, D-96, `publish.yml` active, campaign manifest on rc.2; rc.1
  `retired` with its history.
- **Next (owner):** merge; then the operational package (tag, publish, digest, O-3, go/no-go,
  C1-1; C1-2 only after C1-1 and the owner's decision). Budget USD 50 / 15 / 3 unchanged.

## Verified checkpoint — 2026-12-13 (Claude Code, recovery complete, 0.8-50)

**Start here:** [rc.2 authenticated validation](../evidence/v0.8.0/rc2-authenticated-validation.md) §7.

- `smoke-12131709-1158`: registry `audited-clean`, lease released (outcome `clean`), independent
  inventory 0 resources. `campaign.yml` stays disabled.
- **Next (each under the owner's authorization):** the rc.2 pre-pin check at X2 (`prepin.py`,
  full validation), the rc.2 records pull request, tag, publication, O-3, C1. Second cycle NO-GO.

## Verified checkpoint — 2026-12-13 (Claude Code, keyed cleanup handoff, 0.8-52)

**Start here:** [rc.2 authenticated validation](../evidence/v0.8.0/rc2-authenticated-validation.md) §6.

- Cleanup plan `clean` (run 49171125364). Execute (run 49171278579) refused before any action:
  `compare_with_plan` read the empty hash list as missing; `allowed_keys` iterated the
  Assessment (would raise on any non-empty plan). Lease released by verify (outcome
  `inconsistent`); registry `active`; nothing deleted.
- **This pull request:** both fixed; `tests/test_cleanup_handoff.py` and two fake-cloud runs of
  the keyed path; account ID removed from keys before hashing (0.8-53, salt is public in logs);
  6 mutations detected.
- **Next (owner):** merge; cleanup plan; execute; then the independent audit.

## Verified checkpoint — 2026-12-13 (Claude Code, guardrails applied; guardrails topic in the inventory, 0.8-51)

**Start here:** [rc.2 authenticated validation](../evidence/v0.8.0/rc2-authenticated-validation.md).

- **Done with the owner's authorization:** `campaign.yml` disabled; #62 merged (`5dd0b22`);
  guardrails plan and apply of the saved plan (2 added, 5 changed, 0 destroyed; post-apply plan
  `No changes`; watchdog `DISABLED`, dry run). Two cleanup plans: `inconsistent` (KMS and
  messaging), then `inconsistent` (messaging only).
- **Cause, measured with `iam:SimulatePrincipalPolicy`:** `DenyAlertTopicChanges` refuses
  `sns:ListTagsForResource` on the guardrails topic, the account's only topic.
- **This pull request:** the inventory identifies the topic by exact name in the listed account and
  region; the deny is kept; no IAM change. 4 code mutations, all detected.
- **Next (owner):** merge, then dispatch the cleanup plan again. Execute, verify, audit and
  registry reconciliation each need their own authorization. The second cycle is NO-GO.

## Verified checkpoint — 2026-12-13 (Claude Code, ADR 0014 accepted (D-95); rc.2 implementation pull request)

**Start here:** [rc.2 implementation record](../evidence/v0.8.0/rc2-implementation.md) §8–§9.

- **Done offline:** D1 to D5, the IAM matrix (`tools/checks/iam_matrix.py`, 420 rows, 0
  mismatches), the rendered policies checked in `tools/terraform/check.sh`, `iam_simulate.py` for
  the authenticated replay, service-linked roles in the guardrails root, 25 new mutations (all
  detected), rc.1 `retired` and rc.2 `proposed` (cap USD 2.99, cumulative).
- **`publish.yml`:** the active copy and its manifest are removed (the template changed, D3);
  the rc.2 authorization records re-activate it. `campaign.yml` is unchanged.
- **Owner's steps:** dispatch `cleanup.yml` in plan mode for `smoke-12131709-1158` (read only;
  expected `inconsistent` with the old IAM); disable `campaign.yml`; merge the pull request.
- **Not done (needs the owner):** guardrails apply, cleanup execute, registry or lease changes,
  the rc.2 tag and publication, C1. The second cycle is NO-GO.
- **Next:** the guardrails plan (§8), then the authenticated validation and the recovery.

## Verified checkpoint — 2026-12-13 (Claude Code, C1 attempt 1 failed; rc.2 design, ADR 0014 proposed)

- **C1 attempt 1** (run 49138425217, rc.1) failed before apply and created no resource: the
  administrative inventory lists 0 resources across 13 services ([record](../evidence/v0.8.0/c1-attempt-1.md)).
  It left one registry entry (`smoke-12131709-1158`, `active`) and one lease (`held` until
  19:35:19Z), both awaiting recovery. The second cycle is NO-GO.
- **Causes and design:** [ADR 0014](../adr/0014-rc2-c1-corrections.md), proposed, with D1 to D5.
  The review also found D2b (audit S3 fail-open) and D2c (campaign SNS topic not creatable).
- **Not done (needs the owner):** cleanup execute, registry or lease changes, the guardrails
  apply, the rc.2 tag and publication, a new C1.
- **Next:** the owner approves ADR 0014 and chooses the recovery path. The agent implements
  offline, in one pull request.

## Verified checkpoint — 2026-12-13 (Claude Code, O-2 complete; O-3 pull request, D-94)

- **O-2 complete:** #59 merged (`1611508`). `candidate.py --from-tag --images` admits rc.1 for
  C1-smoke online. `lifecycle-at-x` was deleted, and its runs are still recognized.
- **Provenance:** the signature, the certificate identity and the Rekor inclusion were verified
  locally. The anchoring to the Sigstore trust root is pending ([O-2 record](../evidence/v0.8.0/o2-publication.md) §10).
- **O-3 (D-94):** #49 is closed (its code is already in X). The new records-only pull request
  carries the `campaign.yml` copy and `approved-campaign.json` ([O-3 record](../evidence/v0.8.0/o3-activation.md)).
- **Next:** the owner merges the O-3 pull request; the agent reads the workflow state; the owner
  enables it; the agent runs the read-only C1 go/no-go. A C1 dispatch needs its own authorization.

## Verified checkpoint — 2026-12-13 (Claude Code, O-2 published; digest pull request open)

**Start here:** [O-2 record](../evidence/v0.8.0/o2-publication.md) §5–§8.

- **Published:** `v0.8.0-rc.1` (code X `da0b69f`, tag on X) as `pdr-images/pipeline` at
  `sha256:15c1a61b92554aad7e02839913c0b2201a9fe9e3f83c22c86bef0f0d5385b32f`. Release tag in the
  registry, scan Critical 0, Grype Critical 0, SLSA provenance attested. `images/digests.json` is
  in the digest pull request, which waits for the owner's merge. O-2 completes on that merge.
- **Two runs, both recorded:**
  - 49128327489 stopped at the ECR scan waiter (`ScanNotFoundException`, a race; 0.8-45).
  - 49132773691 succeeded after one owner-authorized re-dispatch. The digest was the same in both.
- **Lifecycle window:** the lifecycle runs on X were renewed on the temporary branch
  `lifecycle-at-x` (0.8-44). Keep the branch until O-2 completes.
- **AWS:** no temporary resource. Watchdog DISABLED. Leases released. Registry 0 entries. ECR: one
  image. Budgets USD 0.00 actual. Recurring ECR storage about USD 0.03 a month (estimate).
- **Next:** merge the digest pull request; then the O-3 authorization (#49 stays a draft until then).

## Verified checkpoint — 2026-12-13 close (Claude Code, O-2 authorization, D-93)

**Start here:** [session close](../evidence/v0.8.0/session-close-2026-12-13.md). It has the
state, AWS safety, costs, articles index, risks and the resumption script.

- **X:** `da0b69f58f15cb726181a02082862d65e997e622`, the merge of #57. CI is green and EEF K1–K9
  passes. There is no tag. The pre-pin simulation kept the suite green.
- **Open:** the O-2 pull request, records only (rc.1 `authorized` at X, D-93 appended, the
  `publish.yml` copy and its manifest, narrative records). It waits for the owner's merge.
  - **O-2 execution suspended by the owner:** no tag, no dispatch, no publication until the
    owner resumes it explicitly.
- **AWS (verified at close):** no temporary resource. Watchdog schedule DISABLED. Leases
  released. Registry empty. ECR repository with 0 images. Budget month-to-date USD 0.00.
- **After the O-2 merge, only ADR 0011 records may change.** Anything else needs rc.2.

## Verified checkpoint — 2026-12-13 (Claude Code, pre-pin check, 0.8-43; after #56)

- **Not pinned.** X was not pinned at `64399a7`: six tests asserted the pre-activation state and
  would have failed in the O-2 and O-3 record pull requests (tests are fixed at X).
- **Fix pull request:** the six tests are state-aware, with no relaxation. It is verified in four
  states: now, O-2, digest and O-3.
- **Next:** merge the fix; X = its merge commit; then the O-2 pull request (prepared, rebased on
  the new X).

## Verified checkpoint — 2026-12-13, latest (Claude Code, published EEF kit 1.0.0, D-92)

- **Context:** #55 merged (`64399a7`). GCP then published EEF kit 1.0.0: tag `eef-kit-v1.0.0`,
  commit `b232b6d`, tar SHA-256 `70718580…`. It is not the `3db0f9a` snapshot vendored in #55:
  16 shared files differ, 6 were added, and K9 is new.
- **This pull request (ADR 0013, 0.8-41):**
  - the published kit replaces the snapshot, unchanged;
  - `eef.lock` and a root `KIT-MANIFEST.json`;
  - the AWS platform schema moved to `eef/providers/aws/contracts/platform/`, applied by
    `eef.providers.aws.platform`;
  - adapter 1.0.0; profile 2.0.1 (lock path only);
  - K1–K9 pass offline and in the CI step;
  - the fixture package and earlier records are kept
    ([record](../evidence/v0.8.0/eef-kit-1.0.0-reconciliation.md)).
- **Kit conflicts K-1 and K-2:** proposed to the source (0.8-42), not patched here.
- **Next:**
  1. the owner merges; X = this pull request's merge commit, in place of `64399a7` (D-92);
  2. the O-2 pull request (records only) with X. Its approvals row is now D-93, not D-92.
- **Not authorized:** O-3, C1, settings or IAM changes, any change to the GCP repository. Azure
  waits for a complete AWS or GCP implementation.
## Verified checkpoint — 2026-12-13, later (Claude Code, EEF adoption, D-91)

- **Merged:** #53 and #54 (`71a7ef9`). Owner decision D-91: technical approval, EEF formalized,
  O-2 conditional.
- **EEF pull request (this one):** ADR 0012; kit 1.0.0 vendored unchanged from the GCP repository
  at `3db0f9a` (`eef.lock.json`); `eef/providers/aws/`; `platform.aws` v1; `results/eef/` in every
  package; K1–K8 pass offline and in CI.
  - **Profile 2.0.0:** no masking of required evidence.
  - **Indicators reconciled:** 72 = 58 + 10 + 1 + 2 + 1.
- **Next:**
  1. merge the EEF pull request; X = its merge commit, with CI green;
  2. the owner's two settings, then the agent reads them;
  3. the O-2 pull request (records only).
- **Not authorized:** O-3 activation, C1, settings or IAM changes by the agent.

## Verified checkpoint — 2026-12-13 (Claude Code, identity, reproducibility, Evidence Collector)

- **O-1 closed by the owner.**
- **#53:**
  - reproducible builds (measured locally; the runner is pending);
  - ADR 0011 candidate identity, implemented and tested offline;
  - the campaign template ready for O-3.
- **Evidence Collector pull request:**
  - contract `pdr-evidence-contract 1.0.0`;
  - collection in deploy, smoke, destroy, export and report;
  - the report and the second execution need complete required evidence;
  - a fixture package.
- **Read-only check of the settings:** `aws-publish` has **no required reviewer** (7 protection
  rules, not 8); the tag ruleset `protect-release-tags` is **absent**. 6 environments, 7 secrets.
- **Next:** merge #53, then the collector; then the O-2 block
  ([C1 go/no-go](../evidence/v0.8.0/c1-go-no-go.md)).
- **Not authorized:** O-2, O-3, C1, any IAM or setting change by the agent.

## Verified checkpoint — 2026-12-13 00:05Z (Claude Code, O-1 concluded)

- **F-12 third run** (`--only endpoints`, `main` at `4834ad6`): 8/8. F-12 concluded, 15/15.
- Audit clean; O-1 about USD 0.057 of USD 0.10 (estimate).
- **Next: O-2.** The authorization block is in `docs/evidence/v0.8.0/o1-results.md` and the
  pull request.
- **Real blocker for O-2:** the image build is not reproducible until the A-81 fix is applied, and
  `publish.yml` requires a rebuild with the same image ID.

## Verified checkpoint — 2026-12-12 (Claude Code, D-90: Experimental Evidence Framework registered)

- Registered only: the Experimental Evidence Framework (EEF-01 to EEF-07) in the
  [release plan](../04-release-plan.md#planned-initiative--experimental-evidence-framework-eef),
  with its dependencies and position (after guardrails, lease, cleanup and watchdog are stable;
  before C1). D-90 in [approvals](../05-approvals.md).
- No implementation, no resource, no authenticated call; work in progress and the campaign
  authorization criteria unchanged. A detailed brief from the owner comes next.
- The O-1 checkpoints (above and below) are the current operational state.

## Verified checkpoint — 2026-12-12 23:35Z (Claude Code, O-1 executed)

- **O-1 ([results](../evidence/v0.8.0/o1-results.md)).**
  - `cleanup.yml` active.
  - A2 passed (run 49036495112).
  - Watchdog dry-run rehearsal passed.
  - F-12, two runs:
    - the first stopped on throttling, with nothing left;
    - the second gave 13/15, with the NAT gateway 7/7 and two endpoint cases inconclusive by
      throttling.
  - Final audit clean. Cost about USD 0.057 of USD 0.10 (estimate).
- **Open.**
  - A third F-12 run (`--only endpoints`, no NAT gateway) needs the owner's decision.
  - #49 (O-3 draft: the operational `campaign.yml`) is merged only under O-3.
- **Not authorized:** O-2, O-3, C1.

## Verified checkpoint — 2026-12-12 (Claude Code, D-89: O-1 prepared; B2 and B3 done offline)

- **Pull requests, owner merges in this order:**
  - #44 `o1-prep`: B4 activation table, F-12 DryRun script, custom AWS endpoints refused.
  - #45 `activate-cleanup` (draft, stacked on #44): merge only under the O-1 authorization.
  - `c1-path` (stacked on #44): B2 `prepare` and `smart-key-writer`, B3 candidate, O-2 and O-3
    preparation ([C1 path](../evidence/v0.8.0/c1-path.md)).
- **Nothing ran on AWS.** No write, no IAM change, no tag, no publication, no activation.
  Read-only: the workflow states (`campaign` is `disabled_manually`).
- **Waiting for the owner:** the merges; then O-1 (A2 and F-12), O-2 (`aws-publish`, rc.1
  authorization, tag and ruleset, publication) and O-3 (operational `campaign.yml`, go/no-go, C1).

## Verified checkpoint — 2026-12-12 (Claude Code, A1b complete; C1 readiness, D-88)

- **A1b:** run 49024253617, 29/29 in the four roles. The workflow `campaign` was disabled after
  the run, the read-back agrees, and CloudTrail shows one assume-role per job.
- **The strategy changed (D-88).** The guardrails' scope is frozen. Offline work, read-only AWS
  and GitHub queries, commits, pushes and pull requests no longer need individual authorization.
  The owner still merges.
- **Branch `c1-readiness` (pull request open).**
  - B1: the ECS workload settings.
  - B5: the cleanup SDK.
  - The TLS guard in `pdr-step`.
  - The A1b results and the [C1 readiness](../evidence/v0.8.0/c1-readiness.md) review.
- **Waiting for the owner.**
  - The decisions on B2 (data between tasks; recommended: a `prepare` machine with the
    generated data in S3) and B3 (C1's release identity; recommended: a candidate
    `v0.8.0-rc.N`).
  - Then the operational blocks O-1 to O-3.
- **Next offline work, needing no authorization:**
  - the F-12 DryRun script;
  - B4: the generalized activation check, with the `cleanup.yml` activation pull request;
  - B2 and B3 once decided.

## Verified checkpoint — 2026-12-12 (Claude Code, registry initialized; A1b activation pull request open, D-86/D-87)

- **AWS.** `registry/deployments.json` was created empty at 19:58Z, by one conditional write,
  after the checks. The read-back is identical, and only that version was added. The watchdog is
  `DISABLED` and in dry-run.
- **Branch `a1b-activation`.**
  - `3eb6019`: the activation preparation. It was made before the registry check, an order
    deviation that is recorded.
  - Then D-87: `disable-retry` in the four credentials steps, exact credentials inputs, and
    one-attempt clients.
  - The hash went from `888b3cd7…` (#41) to `741bc011…`, **proposed for the owner's review**.
  - 7 retry mutations; 51 tests on Python 3.12 with PyYAML, with none skipped.
- **Waiting for the owner.**
  - The review of the new hash and the merge of the activation pull request.
  - Then, each with its own authorization: the A1b run, disabling the workflow, the operator's
    read-back.
- **Not authorized.** Running A1b, other AWS writes, IAM, apply, C1 to C3.

## Verified checkpoint — 2026-12-12 (Claude Code, A1b validation-only workflow; F-13 corrected offline)

- **State.** `main` is at `d065417`. The branch `a1b-option-b` holds:
  - `f9488c4`: the first preparation, kept in the history;
  - the restructure into a validation-only `campaign.yml`;
  - F-13, in its own commit;
  - the records.
- **Done.**
  - **Structural lock.** A1b runs only from `infra/github/validation/campaign.yml`: one free-text
    input, five fixed jobs, and allow-listed commands and actions. `tools/checks/a1b_workflow.py`
    checks it, and 31 mutations are caught. Its SHA-256 is in `approved.json`. The operational
    template has no A1b mode.
  - **Identifiers.** Nothing crosses jobs. No hash or HMAC of an identifier is used. The run job
    proves the bucket through the registry, with an expected owner.
  - **F-13.** The template's seven role jobs install `tools/requirements-aws.txt`, hash-pinned,
    before their credentials; checked in a fresh environment.
  - **A1a rehearsal.** The regression test was added, and the corrected rehearsal equals the
    pre-run one (`117d776a…`).
- **Waiting for the owner.** The review and merge of the pull request. Then, each with its own
  authorization:
  - the activation: the path- and hash-bound `check_repo.py` exception and the copy of the file;
  - the A1b run;
  - the operator's read-back;
  - deactivation after the run.

  Still open: A2 and the F-12 dry run.
- **Not authorized.** The move or activation of `campaign.yml`, IAM, apply, A1b, AWS writes,
  C1 to C3.

## Verified checkpoint — 2026-12-12 (Claude Code, A1a resumed and complete with limitations)

- **State.** `main` is at `9412ee4` (the merge of #39). The branch `a1a-resume` holds the revised
  script, the offline rehearsal and the records.
- **Done.** Under D-84 the run resumed from step 7 at 18:23Z (20.4 s, exit code 0).
  - Step 7 was refused by S3 (501).
  - Ten contests had one winner each.
  - Both test leases were released through conditional writes.
  - Both deletions were refused by W4 (403).
- **AWS now.** The two test objects under `leases/` are `released`, with 3 and 20 versions and no
  delete marker. The bucket policy and lifecycle are unchanged. Nothing else was touched.
- **Limitations.**
  - W4's two wildcard statements and plain HTTP are shown only in the simulator. Plain HTTP is to
    be reviewed before C1.
  - The run used the administrator session. A1b and A2 are still required.
- **Waiting for the owner.** The merge of the A1a resumption pull request; then A1b (needs the
  GitHub environments), A2, and the F-12 dry run, each with its own authorization.
- **Not authorized.** Everything listed in D-84.

## Verified checkpoint — 2026-12-12 (Claude Code, A1a stopped at step 6)

- **State.** `main` at `287627e`. A1a ran 12:49Z on the real state bucket with the operator's
  session: steps 1 to 5 passed; step 6 (`If-Match: *`) got S3's 501, not W4's 403; the script
  stopped. Branch `a1a-lease-validation`: the script and this record.
- **AWS now:** one test object `leases/a1-validation-20261212-4a559e8d.json`, two versions,
  status `held` (expired); the `-race` key was never written; bucket policy unchanged.
- **Waiting for the owner:** amend steps 6 and 7 and resume on the same keys (recommended), or
  release only, or leave it. Plain HTTP needs its own decision.
- **Not authorized:** A1b, A2, the F-12 dry run, any change to the bucket policy or lifecycle,
  and everything else listed in the authorization.

## Verified checkpoint — 2026-12-12 (Claude Code, after-apply plan and level M)

- **State.** `main` at `d9ddf3f`. Plan after the apply: no changes (exit code 0). Level M on the
  deployed roles: the 170 M-pre scenarios give identical decisions; V72 to V75 unchanged (D-83
  stays limited to the apply). Branch `guardrails-post-apply-validation`: this record only.
- **Prepared, not run:** the A1 protocol (A1a with the operator's session now; A1b with the
  GitHub roles after the environments exist) and the F-12 dry-run protocol
  ([record](../evidence/v0.8.0/guardrails-post-apply-validation.md), sections 5 and 6).
- **Local:** evidence folders `700`; backend configuration file `600`; historical checksums
  verified.
- **Resume.** Wait for the owner's authorization of A1. Nothing else runs.

## Verified checkpoint — 2026-12-12 (Claude Code, guardrails apply D-83)

- **State.** `main` at `e98dbce`. The `e5183ae` plan was **applied**: 14 added, 8 changed,
  0 destroyed (11:25Z, 15 s). Branch `guardrails-apply-e5183ae`: this record only.
- **AWS now:** both managed guardrail policies attached to the five GitHub roles; the watchdog's
  policy with F-12; the W4 bucket policy; the Lambda's new code, **dry-run, schedule
  `DISABLED`**; the registry `pdr-images/pipeline`, empty. No campaign infrastructure.
- **Accepted for this apply only:** V72 to V75 (D-83). The real F-12 validation is required
  before C1.
- **Not authorized:** every validation (plan after apply, M, A1, A2, F-12 dry run),
  environments, secrets, image publication, the watchdog, workflows, deploy, C1 to C3, A-80.
- **Resume.** Wait for the owner. The sequence of the next validations is in the
  [apply record](../evidence/v0.8.0/guardrails-apply-e5183ae.md), section 7.

## Verified checkpoint — 2026-12-12 (Claude Code, plan and M-pre from `e5183ae`)

- **State.** `main` at `e5183ae` (#35, F-12, merged by the owner; CI green). Branch
  `guardrails-plan-e5183ae`: this record only, one pull request, not merged.
- **Done:** plan 14 to add, 8 to change, 0 to destroy (the `0b7ca07` plan plus the F-12 policy
  and its five attachments; watchdog policy and Lambda hash differ by F-12 only); M-pre 170
  scenarios (95 earlier as expected; F-12 71 of 75; V72 to V75 the default-VPC limitation);
  consolidated apply proposal ([record](../evidence/v0.8.0/guardrails-plan-main-e5183ae.md)).
- **Not done and not authorized:** the apply (including the registry's creation), the F-12 dry
  run, every item of D-82's list.
- **Resume.** Wait for the owner's decision on the apply proposal. If anything changes on `main`
  under `infra/terraform` or the packaged `lifecycle` files, or in the state, plan again.

## Verified checkpoint — 2026-12-12 (Claude Code, F-12 offline fix, D-82)

- **State.** `main` at `662af66` (every consolidation PR merged, #18 and #20 to #34; CI green).
  Branch `f12-nat-endpoint-protection` from it, one pull request, not merged.
- **Done:** the guardrails plan from `0b7ca07` (8 to add, 8 to change, 0 to destroy) and its M-pre
  (95 scenarios, 94 as expected; W12 gave finding F-12), recorded in
  [the plan record](../evidence/v0.8.0/guardrails-plan-main-0b7ca07.md). The owner chose option 2
  (D-82). The offline fix: six single-condition tag denies in `pdr-github-network-guardrails` and
  the watchdog's policy; fail-closed VPC and name checks in the code
  ([record](../evidence/v0.8.0/f12-nat-endpoint-protection.md)).
- **Tests on the branch:** 622 unit tests OK (37 integration skips); 117 lease and code mutations
  and 57 IAM mutations, all detected; `check.sh` exit 0; integrity 14 registers, 0 problems.
- **Not done and not authorized:** merge, apply, effective IAM changes, the registry, image
  publication, environments or secrets, the watchdog, operational workflows, real validations,
  deploy, C1 to C3. Spend in this session: none beyond the authorized plan and M-pre calls (no
  list price).
- **Resume.** After the owner merges: a new guardrails plan from the merged `main` (the `0b7ca07`
  plan becomes obsolete evidence), the new M-pre with the F-12 scenarios, then the consolidated
  apply proposal (it names the creation of `pdr-images/pipeline`). Then wait for the owner.

## Verified checkpoint — 2026-12-11 (Claude Code, cleanup review and watchdog proposal)

- **State.** `main` is at `11c345a` (PR #11 merged by the owner at 15:06Z, on `96885ec`). The
  review commit `bbf9703` was pushed after that merge, so it and the documentation go to `main`
  through PR #12 from branch `cleanup-review-and-watchdog-proposal` (a new branch from the old
  branch's head; nothing rewritten, no force push). One worktree, no stash.
- **Built and merged (PR #11):** the lease (A-71), the cleanup plan, execute and verify stages,
  the not-runnable `infra/github/templates/cleanup.yml`, the AROA/AIDA sanitizer pattern, the
  `interrupted` lifecycle scenario.
- **In PR #12:** two lease fixes found by the new mutation runner, eight tests,
  `tools/checks/lease_mutations.py` (28 mutations, all detected; in the `adapters` job), the verify
  job without `actions: read`, document 19 section 12 (as built), document 21 (watchdog
  proposal, A-72 to A-76), documents 04, 05, 17 and status.
- **Tests at `bbf9703`:** 447 collected in one run with the development dependencies, 418 passed,
  0 failed, 29 skipped (28 need `PDR_INTEGRATION=1` with PostgreSQL, 1 needs a real Docker CLI).
  Ruff, `check_repo.py` (0 findings, with the new files staged), actionlint, zizmor (also the
  auditor persona on the template) clean.
- **Not done and not authorized:** guardrails apply; any AWS call after the D-78 plan; IAM
  validation levels M, A, C; moving `cleanup.yml` into `.github/workflows/`; watchdog changes or
  activation; C1. Spend USD 0.00 (budget USD 50, C1 USD 3).
- **Resume.** Watch PR #12's checks; the owner merges. Then, under separate authorizations:
  the guardrails apply (G1, G2, A-70, A-71 and the D-78 fix), documents 20 and 21 decisions.
  The `k6` workflow's `upstream` jobs fail by design (recorded zlib Critical); they ran because
  `tools/security/` changed and fail the same way on `main`.

## Verified checkpoint — 2026-12-10

- **Objective and ownership.** Codex resumed the local v0.7.0 integration from Claude Code. The branch is
  `v0.7.0-upstream-v3.9.0`; the starting commit and last runtime evidence anchor is `a9f09e3`.
  There was one clean worktree, no stash, and the branch matched its cached origin ref. Local
  `main` was 14 commits behind cached `origin/main`. The GitHub PR query returned no AWS PRs.
- **Baseline.** AWS v0.6.0 was published at `b010cb1` with upstream v3.7.0; D-67 and its
  [release evidence](../releases/v0.6.0.md) supersede earlier pending status. The v0.7.0 pin is
  upstream v3.9.0 at `7920c4d` in the read-only local checkout. The GitHub latest upstream release
  corroborates the pin. Local upstream Phase 12 Docker volumes show earlier work under that
  naming convention. The validated implementation and release artifacts are still dependencies.
- **Memory and interruption.** Project-scoped Claude memory records the direct v3.7.0 to v3.9.0
  assessment, superseding the earlier per-release plan. The latest session stopped while observing
  four CI runs for `a9f09e3`. Git, D-67 through D-69 and the final GitHub run independently
  corroborate the implemented pin, key delivery, and local test results. The earlier offline
  four-case equivalence result applied to `c5cc106`.
- **Approvals and spend.** D-65 and D-66 cover the isolated proxy and local k6 mitigation. D-68
  and D-69 cover local v0.7.0 implementation and free CI. Session AWS ceiling and actual spend:
  USD 0.00. C3 requires both a validated registry digest and explicit AWS authorization.
  Security architecture, final planning and release approval remain open. Current approvals and
  acceptance conditions are in [the approvals log](../05-approvals.md) and [the backlog](../04-release-plan.md).
- **Implemented and evidenced.** A-52 verified by the two latest adapted outage-proof jobs and the
  Terraform default-profile assertion. The test exercises interruption and recovery without HAPI
  restart or republish. A-49 HAPI persistence was shown locally. A-58 key delivery and its local
  tests are recorded in the [impact assessment](../15-upstream-v3.9.0-impact.md). A-53's prior
  k6 run 48367465875 passed the derived scan on both architectures and failed the upstream scan
  on both as expected for the recorded Critical. Registry digest validation remains pending.
- **Open acceptance.** At `a9f09e3`, CI 48385981817, images 48385987310 and regression
  48385997589 succeeded. Equivalence run 48385992389 passed both 1× scale cases and its two
  outage proofs. Both CI-suite comparisons failed. The arm64 pre-stop export state, x86_64
  identity-review warning count, and PAS/quality report differences need triage.
- **Environment.** No active benchmark or project test was found at intake, and read-only Docker
  inventory returned no running containers. Existing volumes included upstream and Phase 12
  data. Standard sandbox blocks TCP/Unix sockets; approved loopback execution and cached
  Terraform providers allowed local validation. Docker and GitHub inventory required approved
  read-only access. The full matrix was not rerun locally.
- **Changes and evidence.** The continuity update adds this handoff, work log, Phase 12 design
  proposal and AGENTS.md, links the protocol through CLAUDE.md, updates status, backlog,
  assessment and matrix, clarifies the PostgreSQL note in upstream.lock, and tightens the k6
  workflow's package and image configuration assertions. See the [work log](WORK_LOG.md) for
  validations and exact run links.
- **Resume.** Work from the same branch after verifying current ownership. Start with the
  A-62 artifact triage in the [work log](WORK_LOG.md), based on all six CI artifacts from run
  48385992389. The [post-CDC evidence](../evidence/v0.7.0/a62-ci-cdc.md) traces the stale review
  decision and linkage differences to changed candidate data and records the matched-input
  replay on local Parquet and emulated S3. The original CI acceptance is still open. Focus
  remaining investigation on the unseeded suite. The [FHIR pre-stop diagnostic](../evidence/v0.7.0/a62-fhir-pre-stop.md)
  covers both worker orderings locally. A natural arm64 upstream rerun and the four A-62 cases
  remain outstanding. Keep the current acceptance rules and HAPI assertions. The [Phase 12 design proposal](PHASE_12_AUDIT_DESIGN.md) is planning input for a
  later integration based on the released upstream auditor.

- **Candidate preparation.** The [execution plan](../16-execution-plan.md) is
  an owner-review draft. Publishing the branch requires explicit permission.
  For free CI after approval, push the final commit without force, verify the
  remote SHA, and dispatch equivalence and regression on that ref. The k6
  path filter can start its run on push; check for a run on the exact SHA
  before dispatching another. Use the SHA and job outcomes as the evidence
  anchor rather than the branch name alone.

- **Published candidate.** After authorization, `48457cc` was pushed and
  verified on the branch. [Regression](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48649078932)
  passed. [k6](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48649030265)
  passed both derivative jobs, with both upstream jobs retaining the Critical
  finding. The [equivalence run](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48649070996)
  on that SHA completed. All workload jobs and both outage proofs succeeded,
  but both CI comparisons were rejected. Both scale cases passed. See the
  [new artifact trace and proposal](../evidence/v0.7.0/a62-ci-cdc.md#published-candidate-rerun)
  before deciding how to validate exact post-CDC identity across the CI sequence.

- **D-70 acceptance implementation.** The owner approved the
  [matched CDC acceptance path](../evidence/v0.7.0/a62-ci-cdc.md#approved-matched-cdc-acceptance)
  on 2026-12-10. Keep the unseeded CI functional gate. The matched suite adds
  two comparison cases without changing the two scale cases. The full revised
  The first revised [GitHub matrix](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48658643195)
  at `cfa2562` matched CDC inputs and outputs on both architectures. The
  `fhir-validate-all` target in the matched suite needed messages generated by
  the unseeded API checks. The runner now uses Gold-only profile targets for
  matched data and retains full validation in the original functional suite.
  A single retry of pinned Temurin setup covers the runner HTTP 409.
  The corrected [run 48669477693](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48669477693)
  at `5faaa85` passed all 20 jobs, both unseeded functional verdicts and all
  four matched and scale comparisons.

- **v0.7.0 release.** Keep `5faaa85` as the runtime evidence
  anchor. See the [release notes](../releases/v0.7.0.md) and
  [execution plan](../16-execution-plan.md), which reconcile to the committed
  USD 29.54 gross estimate. Actual AWS spend is recorded as USD 0.00.
  Fresh [regression](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48676530821)
  and [CI](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48676537066)
  passed on the same SHA. The owner approved the plan and GitHub publication
  under D-71. See the [release gate](../evidence/v0.7.0/release-gate-v0.7.0.txt).
  The next campaign in the plan is C1, subject to separate AWS authorization.
  C3 also requires the validated k6 registry digest.

- **v0.8.0 C1 only.** The owner authorized the smoke test under D-72. STS
  succeeded through the named profile. The [C1 preflight](../evidence/v0.8.0/c1-preflight.md)
  records the region, estimate, input checks and provisioning blockers.
  Implement the C1-only live controller and verify protected OIDC, registry
  initialization, watchdog and cleanup before provisioning. AWS spend so far
  is USD 0.00.

- **D-73 offline implementation (2026-12-10, Claude Code).** The owner set up a GitHub
  OIDC provider, a permission-less role trusted by branch `main`, and the repository variables
  `AWS_ROLE_ARN` and `AWS_REGION` by hand. The owner approved the offline implementation, then
  **the D-73 direction and a local commit only**. Committed locally on `v0.8.0-c1-smoke`, not
  pushed:
  - per-responsibility GitHub roles in `modules/iam-guardrails/github.tf` (deploy, remove-only
    cleanup, run, audit, publish) with shared Deny statements;
  - a campaign boundary confined to campaign data, secrets, images and work;
  - the run role denied passing key-reading execution roles;
  - the opt-in provider import (`roots/guardrails/imports.tf`);
  - the authentication check workflow and its exception, plus environment confinement in
    `check_repo.py`;
  - the campaign template on per-job environments and secrets, with jobs of 55 minutes or less
    except benchmark;
  - `tools/lifecycle/billing.py`;
  - [document 17](../17-oidc-iam-roles.md), [ADR 0010](../adr/0010-github-oidc-trust-and-role-separation.md),
    D-73, and backlog items 0.8-01 to 0.8-08.

  Open: **V-1**. It is not documented whether IAM evaluates `job_workflow_ref` for a non-reusable
  workflow, and GitHub states that custom claims are unsupported in AWS. The binding fails
  closed, and the first `aws-oidc-check` run settles it. Tests are in document 17, section 14:
  unit 374 (29 skipped with the pinned dev dependencies), integration 28 of 28, Terraform,
  Ruff, actionlint and zizmor all pass. No AWS call, push, workflow run or IAM change. AWS spend
  USD 0.00.
- **Open finding: equivalence on the v0.7.0 tag.** The tag-push runs at `5498330`, which has
  documentation-only changes since `5faaa85`, were not in the release record. Equivalence
  [48678520244](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48678520244)
  failed `compare`: ci-matched x86_64 was **NOT SHOWN EQUIVALENT** because the reference failed
  `fhir-validate-pdex` and the adapted run failed `fhir-validate-provider`; the matched control
  also failed its workload checks. ci-matched arm64 and both scale cases were EQUIVALENT. The
  unseeded ci cases had functional PASS with diagnostic data differences. k6
  [48678520295](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48678520295)
  failed only the Grype step of the two upstream jobs (the retained Critical); the derived jobs
  passed. The matched FHIR validation is therefore not reproducible run to run on identical
  runtime. It needs triage before equivalence evidence is relied on again. Not presumed expected.
  Formally recorded as NOT SHOWN EQUIVALENT in the
  [tag-run record](../evidence/v0.7.0/tag-run-48678520244/README.md); backlog 0.8-09.
- **Publication (2026-12-10).** With the owner's authorization, branch `v0.8.0-c1-smoke` was
  pushed without force and
  [PR #1](https://github.com/matheusjo83/payer-data-readiness-aws/pull/1) was opened to `main`.
  - `main` is still at v0.6.0 (`b010cb1`). The PR is a fast-forward with no conflict, so it also
    carries the already published v0.7.0 commits.
  - Only `ci` ran (`pull_request`); its five jobs passed, with no AWS authentication. No other
    workflow was triggered.
- **Owner's manual set-up done (2026-12-10, reported by the owner, GitHub side verified read-only).**
  - Reported by the owner (the AWS side was not read: no AWS call):
    - the trust of the temporary role was replaced with the JSON of document 17, section 11.1;
    - the role has no infrastructure permissions;
    - no permanent credential exists.
  - Verified through the GitHub REST API:
    - `aws-campaign` exists, with required reviewer `matheusjo83`, self-review allowed, no wait
      timer and no administrator bypass;
    - its custom branch policy allows only branch `main`, with no tag;
    - its only secret is `PDR_OIDC_CHECK_ROLE_ARN`, and it has no variables;
    - there are no repository variables or secrets;
    - the subject is still immutable and the repository is public.
  - Not verified: the OIDC provider's audience, on the AWS side.
- **V-1 prerequisite still missing.** `aws-oidc-check.yml` exists only on this branch.
  `workflow_dispatch` needs the file on the default branch, and the trust names
  `@refs/heads/main`. The check can run only after PR #1 is merged.
- **Before merging, note:** `main` has no branch protection or ruleset (R8). Merging PR #1 would
  trigger the push workflows `ci`, `images`, `k6` and `ducklake-stress`; none uses AWS. On `main`,
  `k6` is expected to repeat the known Grype failure of the upstream jobs (retained Critical).
- **Merge (2026-12-11).** The owner set up ruleset `protect-main`, which was validated read-only:
  - active on `main` only, with no bypass actors;
  - deletion and non-fast-forward pushes blocked;
  - a pull request required, with 0 approvals and review threads resolved;
  - strict required checks `checks`, `lint`, `security`, `terraform`, `adapters` (GitHub
    Actions).

  PR #1 was merged with a merge commit, `dbfc777` (parents `b010cb1`, `1c4cfe0`). The branch was
  kept and no tag or release changed. Runs on `main`:
  - `ci`, `images` and `ducklake-stress` succeeded;
  - `k6` failed only the Grype step of the two upstream jobs (the known retained Critical), and
    the derived jobs passed.

  `aws-oidc-check.yml` is registered on `main`, identical to the reviewed file, and has 0 runs.
- **Upstream v3.10.0 assessed (2026-12-11).** [Document 18](../18-upstream-v3.10.0-impact.md), D-74
  proposed, backlog 0.8-10. The pin is unchanged.
- **V-1 passed and D-73 accepted (2026-12-11).**
  - The owner merged PR #2 (`05e7329`).
  - The owner authorized one `aws-oidc-check` run and approved its `aws-campaign` gate. Run
    48700735970 passed in 16 s.
  - IAM evaluates `job_workflow_ref`, so the trust is unchanged.
  - The log has no account ID or ARN. Credentials are masked. The role unique ID appears (R2).
  - Evidence: [v1-oidc-check.md](../evidence/v0.8.0/v1-oidc-check.md).
  - The owner then accepted D-73 and approved D-74: C1 stays on v3.9.0, and v3.10.0 is adopted
    after C1 and before C2.
- **Guardrails plan (2026-12-11).** 1 import, 29 to add, 1 to change (provider tags), 0 to destroy.
  D-75: the watchdog reservation is optional (the account Lambda quota is 10), and the first apply
  uses local state in `~/.pdr/state/`, then migrates it.
- **Guardrails applied (2026-12-11, 0.8-02).** The owner merged PR #4 (`46197cc`) and authorized
  the apply on a fresh plan: 1 imported, 29 added, 1 changed, 0 destroyed. The state was migrated
  to the created bucket; a later plan showed no changes. The owner subscribed an email address to
  the alert topic. Evidence: [guardrails-apply.md](../evidence/v0.8.0/guardrails-apply.md).
- **0.8-03 in progress (2026-12-11).** The owner merged PR #5 (`e3fda1d`) and removed
  `PDR_OIDC_CHECK_ROLE_ARN`; both verified through the GitHub API (`aws-campaign` holds no
  secret, no repository secret or variable). On branch `retire-temporary-oidc-role`, committed
  and pushed with the owner's authorization, pull request to `main` open (merge not authorized): `aws-oidc-check.yml` and its `check_repo.py` exception removed;
  `tests/test_oidc_check.py` now refuses the exception's return; `aws-campaign` reserved for
  `campaign.yml` only. The V-1 evidence is unchanged.
- **0.8-03 done (2026-12-11).** The owner merged PR #6 (`50d3166`) and deleted the temporary role
  in the console after confirming it had no policy and no boundary; the provider and the
  guardrails roles were kept (the owner's statement). Read-only checks with the owner's profile:
  `iam:GetRole` returns `NoSuchEntity`; CloudTrail event history in all 17 enabled regions, final
  lookup at 12:41:07Z (past the delivery delay), shows one `AssumeRoleWithWebIdentity`, by run
  48700735970 (02:49:29Z), and none after it; the OIDC provider is present and unchanged since
  the guardrails apply. Evidence:
  [temporary-role-retirement.md](../evidence/v0.8.0/temporary-role-retirement.md). Recorded on
  branch `record-temporary-role-retirement`, pull request to `main` (merge by the owner).
- **Environments and secrets (2026-12-11).** The owner merged PR #7 (`24c7e9c`), created
  `aws-campaign-cleanup`, `aws-campaign-run` and `aws-audit`, and added the four role secrets.
  Validated read-only through the GitHub API:
  - four environments, branch `main` only, no tags, no variables, no wait timer, no admin bypass;
  - only `aws-campaign` has a reviewer;
  - one secret each, with the expected name;
  - no repository secret or variable; `protect-main` unchanged;
  - no workflow on `main` uses the environments.

  Evidence: [github-environments.md](../evidence/v0.8.0/github-environments.md).
- **0.8-04 design approved with refinements (D-76, 2026-12-11).**
  [Document 19](../19-cleanup-workflow-design.md) has been revised:
  - G1 reviewed action by action against the AWS Service Authorization Reference;
  - G2 reviewed for every role;
  - plan under a read-only session policy;
  - ownership cross-check, lease-based mutual exclusion and lock rules;
  - plan, execute and verify jobs;
  - the C1 gates.

  Open: A-70 (default security group tagging conflicts with create-time-only EC2 tagging) and
  A-71 (lease object).
- **D-77 (2026-12-11).** The owner merged PR #8 (`c5ab382`) and approved A-70 option (a) and A-71,
  with conditions.
- **G1, G2, A-70, A-71 IAM, offline (2026-12-11).** On branch `iam-g1-g2-guardrails`:
  - the shared denies moved to the managed policy `pdr-github-guardrails`, because the deploy
    inline policy was at 9,865 of 10,240 characters;
  - tag-conditioned removals;
  - no tag removal for any role, and EC2 tags only at creation;
  - D1 (default VPC, read at plan time) and D2 (permanent);
  - lease paths;
  - the default security group untagged in the campaign root through the provider alias
    `aws.untagged`;
  - finding F1 (`ecs:DeregisterTaskDefinition` has no resource type).

  Tests: IAM 20/20, mutations 16/16, `check.sh` clean. Evidence:
  [iam-g1-g2-offline.md](../evidence/v0.8.0/iam-g1-g2-offline.md).
- **D-78 (2026-12-11).** The owner merged PR #9 (`7587d51`) and authorized the guardrails plan
  (done), the cleanup and lease offline, the IAM validation matrix and the watchdog proposal.
- **Plan.** `6 add, 6 change, 0 destroy`. The review found that the cleanup role lost three
  refresh reads; the fix is on branch `fix-cleanup-refresh-reads`.
  - The raw and sanitized plans are kept outside the repository, in the approved working
    directory. Its seven changed files now carry `7587d51` plus the fix, and the originals sit
    beside them.
  - The remote state's lineage differs from the local pre-migration copy; the content is
    identical.
- **Resume.** Authorized offline (D-77):
  - the cleanup implementation with the lease protocol, on a separate branch after the IAM
    pull request;
  - the watchdog act-mode proposal.

  Not authorized: any merge, AWS call, plan against AWS, apply, or C1.
