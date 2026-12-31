# Collaboration work log

## 2026-12-09 — Claude Code (recovered checkpoint)

- `a9f09e3`: constrained the equivalence exception for AUDIT-02 container-count
  wording in `tools/equivalence`, verified local HAPI persistence, and started the
  final GitHub checks. See [implementation log](../15-upstream-v3.9.0-impact.md#9-implementation-log-v070-local-d-68).

## 2026-12-10 — Codex

- Started from clean `a9f09e3`. Recovered project-only memory and independently
  verified release v0.6.0, current pin, and the final CI outcomes. The artifacts
  from [equivalence run 48385992389](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48385992389)
  include the four reports and both proxy proofs. Scale 2/2 equivalent, CI
  0/2 shown equivalent. [Regression 48385997589](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48385997589)
  succeeded.
- Added `AGENTS.md` and `docs/collaboration/`; updated `CLAUDE.md`,
  `docs/04-release-plan.md`, `docs/15-upstream-v3.9.0-impact.md`, `docs/status.md`,
  `docs/compatibility-matrix.md` and `upstream.lock`. Hardened the package
  comparison and configuration checks in `.github/workflows/k6.yml`.
- Local unit discovery ran 346 tests, 246 passed and 100 skipped. The first
  run demonstrated socket restrictions; the approved loopback run passed.
  Terraform fmt, validation, mocked tests (71 passed), TFLint and Checkov passed
  with cached providers and no backend. Actionlint passed for the k6 workflow.
  A local Docker command stub accepted the zlib-only replacement and rejected
  an extra removal, a changed binary hash and changed image configuration.
  The offline release gate remains
  negative: owner approval, recorded spend and execution plan are outstanding.
- The continuity change is identified by the commit containing this entry.
  The k6 workflow change still needs a real image matrix run. A-62 still needs
  CI-suite equivalence triage. AWS spend USD 0.00.

## 2026-12-10 — Codex, A-62 artifact triage

- Downloaded all six CI-suite artifacts from run 48385992389 at `a9f09e3`.
  The PAS audit and repeated-decision checks passed in all six runs. The
  concurrent review selected approval on the arm64 adapted side and denial
  on both arm64 upstream sides. The check deliberately races two reviewers
  and derives its expected transition sequence from the winner; all three
  x86_64 sides selected approval.
- The arm64 adapted export was `accepted` in the pre-stop observation; all five
  other runs observed `in-progress`. The upstream code samples before stopping
  the database. Timing is plausible, but `accepted` lacked an upstream control
  observation in this run.
- The x86_64 identity-review assertion warned on two rows in the reference and
  three each in the upstream control and adapted run. This establishes
  upstream variation in the warning count; the current dbt gate still
  requires an exact match. In the final quality check, x86_64 linkage recall
  was 0.9733 in both upstream runs and 0.9726 adapted. Arm64 was 0.9729 in both
  upstream runs and 0.9733 adapted. Precision was 1.0 on every side.
- Next, correlate post-CDC candidate and truth-table differences with the
  generated changes before proposing a deterministic diagnostic replay.
  Preserve the original CI suite and its acceptance conditions. No gate,
  runtime code, or AWS resource changed in this follow-up.

## 2026-12-10 — Codex, A-62 post-CDC identity trace

- Queried all six exports with DuckDB. PBM truth matched across the artifacts
  and every CDC reconciliation reported zero unmatched rows. The extra x86_64
  dbt warning came from the same candidate disappearing in the upstream
  control and adapted runs after its ZIP changed. Each changed reviewed link
  involved a legacy member whose ZIP differed.
- Added [reproducible evidence and diagnostic replay design](../evidence/v0.7.0/a62-ci-cdc.md)
  and linked it in the handoff and v0.7.0 assessment. CI acceptance and all
  AWS restrictions remain in effect.

## 2026-12-10 — Codex, A-62 deterministic replay

- Ran upstream's unchanged `change_batch_test.py` from a temporary copy on a
  disposable PostgreSQL 16.16 instance. Five of five checks passed, including
  the different-seed negative control.
- Replayed 200 identical events against independent PostgreSQL source and
  catalog databases. Compared the local Parquet reference to the patched
  adapted path on a loopback S3 emulator. All ten source digests matched before
  and after the batch, all ten tables reconciled on each side, and the selected
  dbt CDC build passed before and after on both sides. See the
  [recorded parameters and fingerprints](../evidence/v0.7.0/a62-ci-cdc.md#matched-input-replay-results).
- Extended the replay to PBM and dbt identity models. Selected candidate, link
  and decision fields matched for all 253 cardholders and 183 audit rows,
  and all 48 quality metric rows matched. Both sides emitted the same
  reduced-fixture warning for 183 unapplied decisions. The CI gate is still open.
- A Phase 12 stack was running at intake. The diagnostic used its own
  temporary databases, ephemeral loopback ports and temporary source copies.
  The temporary containers and emulator were stopped by the replay harness.
  No AWS operations or changes to the CI acceptance rules. AWS spend USD 0.00.

## 2026-12-10 — Codex, A-62 FHIR outage timing

- Reviewed 22 preserved failure-check reports, including two arm64 upstream
  reports from run 48376703307. Only the adapted arm64 case in run 48385992389
  naturally observed `accepted` before the database stop. All four
  database-down assertions passed in every report.
- Ran the pinned upstream database-down check against a local Provider Access
  handler and a disposable PostgreSQL database. Forced both claim orderings
  using synthetic fixtures, with a superuser and a non-superuser database
  owner. The initial attempt failed to reconnect on its ephemeral Docker
  port; the repeated diagnostic used a stable loopback port.
- Recorded the fixture boundaries and results in the
  [FHIR pre-stop evidence](../evidence/v0.7.0/a62-fhir-pre-stop.md). The CI
  equivalence verdict and gate rules remain open and unchanged, respectively.
  AWS spend USD 0.00.

## 2026-12-10 — Codex, v0.7.0 candidate preparation

- Replayed the unchanged comparison job locally on the 12 artifacts from
  run 48385992389. The full verdict objects matched the stored reports in
  all four cases. Both scale cases were equivalent and both CI cases
  remained open. The replay used prior workload artifacts.
- Drafted the [execution plan](../16-execution-plan.md) for owner review.
  Regenerated the cost model output from the tracked snapshot and matched
  the tracked JSON byte for byte. Actionlint passed and 47 release gate,
  scan, sanitization and SMART key unit tests passed.
- The owner authorized a normal push of this branch and free GitHub
  equivalence, regression and k6 validation. No AWS spend is authorized.

## 2026-12-10 — Codex, authorized candidate CI

- Pushed `48457cc` to `origin/v0.7.0-upstream-v3.9.0` after owner approval
  and verified the remote SHA. Equivalence and regression were dispatched
  for that SHA. k6 started on the push.
- [Regression 48649078932](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48649078932)
  passed all 12 jobs. The reference and adapted reports showed zero
  regressions with identical dataset and CDC inputs.
- [k6 48649030265](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48649030265)
  passed both derived jobs, including binary, package and container
  configuration checks and zero blocking Grype findings. The workflow's
  aggregate failure was from both pinned upstream jobs retaining the
  expected Critical zlib CVE-2026-4738. C3 still requires a validated
  registry digest and separate authorization.
- [Equivalence 48649070996](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48649070996)
  was running when this checkpoint was recorded. All six scale workload
  jobs completed successfully; the six CI workloads and final comparison
  were pending. Treat their final result separately from the offline replay.
- The offline release gate identified the draft plan file and remained
  negative pending owner release approval and recorded spend in the gate
  file. Final security CI review remains pending. AWS spend was USD 0.00.

## 2026-12-10 — Codex, final candidate compare triage

- Reviewed all four reports and six CI snapshots from
  [equivalence run 48649070996](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48649070996)
  at `48457cc`. The comparer completed and rejected the CI cases. Both scale
  comparisons passed, as did all workload jobs and both outage proofs.
- Joined differing claim IDs back to identity links and the legacy candidate.
  Each architecture's two PBM claim differences involved one cardholder and
  a changed legacy ZIP. The arm64 adapted side and upstream control had the
  exact same stale review decision keys, with three additional stale
  decisions in the arm64 reference. CDC reconciled on all six sides.
- Documented the results and an acceptance proposal in
  [A-62 evidence](../evidence/v0.7.0/a62-ci-cdc.md#published-candidate-rerun).
  The comparator, quality thresholds and remote candidate remain unchanged.
  AWS spend USD 0.00.

## 2026-12-10 — Codex, D-70 matched CDC gate

- Implemented the approved acceptance change. The unseeded `ci` matrix still runs
  the original functional and resilience sequence. Its diagnostic data reports
  remain available. The new `ci-matched` suite gates on equal CDC evidence and
  compares outputs after the controlled batch. The original scale and regression
  gates, FHIR checks, and quality thresholds remain in effect.
- Ran the new runner through both actual `cdc-check` entry points against
  PostgreSQL and dbt, with local disk on the reference and loopback S3 on
  the adapted side. All ten table fingerprints matched before and after
  the 200-event batch; both reconciliations had zero unmatched rows.
- Targeted local test discovery passed 44 tests. Ruff, Actionlint, offline
  Zizmor and the repository checks passed. The full revised GitHub matrix
  is separate release evidence. No AWS calls or spend.
- Published `cfa2562` and dispatched [equivalence run 48658643195](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48658643195).
  The previous run's archived CI artifacts passed both functional verdicts
  under D-70, while the data differences remained in the reports.
  In the new run the unseeded arm64 control failed during the Temurin
  setup step with HTTP 409 (error code 1001), before the workload. The
  six matched jobs were still running at this checkpoint.

## 2026-12-10 — Codex, matched validation dependency correction

- The first D-70 run finished with both scale cases equivalent, identical
  matched CDC inputs, dbt and business outputs, and matching incremental
  publication and HAPI restart assertions on both architectures. The two
  matched cases failed `fhir-validate-all` because it reads Payer-to-Payer
  and PAS messages from the unseeded API checks.
- Selected the three upstream Gold-only validators for matched runs and
  preserved the full validator in the original unseeded sequence. Added a
  regression check for producer ordering and one pinned Temurin retry for
  the setup failure. Targeted local unit tests, Ruff, Actionlint and offline
  Zizmor passed. See the [D-70 evidence](../evidence/v0.7.0/a62-ci-cdc.md#first-matched-candidate-on-github).

## 2026-12-10 — Codex, revised A-62 matrix accepted

- Verified [run 48669477693](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48669477693)
  on `5faaa85`: 20 of 20 jobs passed. Read all six reports. Two unseeded
  functional verdicts passed, both matched CDC cases were equivalent, and
  both scale cases were equivalent.
- Closed the equivalence portion of A-62 for that commit under D-70.
  Recorded the known unseeded variance separately. The earlier regression
  and k6 results are associated with `48457cc`. No release, registry
  publication, deployment or AWS spend.

## 2026-12-10 — Codex, v0.7.0 release readiness

- On the same runtime SHA `5faaa85`, [regression 48676530821](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48676530821)
  passed all 12 jobs. Both reports found zero regressions with identical
  workload inputs. [CI 48676537066](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48676537066)
  passed all five jobs, including security, lint and mocked Terraform. The
  dependency scan reported zero blocking findings and no waivers. The prior
  equivalence workflow on the same SHA remains the A-62 evidence.
- Drafted the [release notes](../releases/v0.7.0.md), regenerated the
  committed estimate byte for byte, and corrected the documentation total to
  USD 29.54. Recorded actual AWS spend USD 0.00 under v0.7.0 and left the
  approved limits intact. The targeted local suite passed 75 tests.
- Saved [the online readiness gate](../evidence/v0.7.0/release-readiness-v0.7.0.txt).
  The only pending condition is explicit release approval. No tag, GitHub
  release, image publication, AWS deployment or cloud spend.

## 2026-12-10 — Codex, v0.7.0 publication

- The owner approved the execution plan and GitHub tag and release under
  D-71. The [release notes](../releases/v0.7.0.md) retain the successful
  equivalence, regression and CI runs at `5faaa85`.
- Recorded the [online release gate](../evidence/v0.7.0/release-gate-v0.7.0.txt)
  for the approved release snapshot. The planning estimate is USD 29.54,
  actual AWS spend is USD 0.00, and all AWS operations require separate approval.

## 2026-12-10 — Codex, initial C1 readiness

- Recorded D-72 approval for C1 in us-east-1. Confirmed the named AWS
  profile with STS in read-only mode. IAM returned no GitHub OIDC provider,
  tagged inventory returned no project resource, and the protected
  GitHub environment was absent. Suppressed account and principal identifiers.
- Verified all 50 locked input files and the USD 2.16 estimate within the
  USD 3 allocation. Corrected the preflight error for a null AWS spend cap
  and connected the watchdog to its approved registry key offline. The
  schedule stays disabled and defaults to dry-run.
- [C1 readiness](../evidence/v0.8.0/c1-preflight.md) records why no cloud
  resources were provisioned.

## 2026-12-10 — Claude Code, D-73 OIDC and IAM separation (offline)

- Scope: owner-approved offline implementation only. No push, merge, workflow run, AWS call,
  Terraform apply or import, image publication or IAM change. AWS spend USD 0.00.
- Read-only checks:
  - GitHub REST: the repository is public, OIDC `use_immutable_subject: true`, zero environments.
  - Source of `aws-actions/configure-aws-credentials` at `dc15517b`: GitHub OIDC token, then
    `sts:AssumeRoleWithWebIdentity`, then `sts:GetCallerIdentity`; it logs the role unique ID.
  - GitHub and AWS documentation on environments, subjects, IAM claim keys and Cost Explorer
    pricing.
- Files:
  - `infra/terraform/modules/iam-guardrails/{main,github,variables,outputs}.tf` and its tests;
  - `infra/terraform/roots/guardrails/{imports,variables,outputs}.tf` and `tests/guard.tftest.hcl`;
  - `.github/workflows/aws-oidc-check.yml`;
  - `tools/checks/check_repo.py`;
  - `infra/github/templates/campaign.yml`;
  - `tools/lifecycle/billing.py`;
  - `tests/test_oidc_check.py`, `tests/test_billing.py`, `tests/test_campaign_template.py`;
  - `docs/17-oidc-iam-roles.md`, ADR 0010 with its index entry and an ADR 0007 pointer, D-73 in
    `05-approvals.md`, S-02 in `08-security-requirements.md`, status and this handoff.
- Tests (local):
  - `python -m unittest discover -s tests`: 367 tests OK, 102 skipped (the skipped tests depend on
    optional modules or services).
  - `tools/terraform/check.sh`: exit 0. `iam-guardrails` 14 of 14, guardrails root 4 of 4, all
    profiles pass; TFLint clean; Checkov 0 failed.
  - Mutation runs on the IAM tests: a renamed watchdog Deny, widened state scope, the state bucket
    in the deploy bucket list, a wildcard environment subject, a write on the audit role, a delete
    on the run role and an exemption of the GitHub roles were all detected. Two test gaps found
    this way were fixed.
  - `test_oidc_check`: 36 scope-widening mutations, all refused.
  - Ruff, actionlint and zizmor (auditor persona): no findings.
- Evidence review: the equivalence and k6 runs on tag `v0.7.0` (handoff, open finding).
- Pending:
  - owner review of D-73;
  - commit and publication;
  - environment and trust set-up (document 17, sections 7 and 11);
  - one authorized `aws-oidc-check` run;
  - a Cost Explorer price line at the next snapshot refresh;
  - triage of the A-62 tag-run failure.

## 2026-12-10 — Claude Code, D-73 pre-commit verification and local commit

- Scope: the owner approved the D-73 direction and a local commit only. No push, merge, workflow
  run, AWS call, Terraform apply or import, image publication or campaign.
- OIDC compatibility:
  - The owner and repository IDs and the immutable subject prefix were confirmed through the
    GitHub REST API.
  - AWS names `job_workflow_ref` as a GitHub condition key, but GitHub states that custom claims
    are unsupported in AWS and documents the claim only for reusable workflows. This stays open
    as V-1.
  - The trust was not weakened: the binding fails closed. Environment confinement was added to
    `check_repo.py` as a fallback.
- IAM (R3):
  - Cleanup is split from deploy: the reviewer-free environment previously held the create-capable
    deploy role.
  - The run role is denied passing `*-exec-*` roles (a key exfiltration path through
    `RunTask` overrides).
  - The boundary gained `NotResource` Deny statements for data, secrets, images and work, plus a
    6,144-character size test.
  - The audit role also trusts the deferred `reconcile.yml`.
  - Four new mutations were planted and all were detected.
  - The trust residuals R3a and R3b are recorded for Access Analyzer.
- Credentials: every job except benchmark is 55 minutes or less, with explicit
  `role-duration-seconds: 3600` (tested). Destroy went from 90 to 55 minutes. Benchmark refresh
  is mandatory before C2 (0.8-06).
- Tests:
  - Unit tests in a scratch venv with `tools/requirements-dev.txt` pins: 374 OK, 29 skipped
    (28 integration, 1 docker-shim by design). The system Python gave 374 OK, 102 skipped.
  - Integration tests on local containers (pinned `postgres:16`, upstream legacy image, moto on
    loopback): 28 of 28 OK. Three earlier attempts failed on the harness: `psql` wrapper
    resolution, mounts, and a reused container. They are kept here; pass criteria were not
    changed.
  - `lineage.py --check` OK.
  - Containers and moto were stopped afterwards.
- Finance: C1 estimate USD 2.26 (2.16 plus a USD 0.10 Cost Explorer cap) of USD 3; USD 50 global
  unchanged; cost-model line pending (0.8-05).
- Backlog: 0.8-01 to 0.8-08 in `04-release-plan.md`.

## 2026-12-10 — Claude Code, v0.7.0 tag equivalence record

- Scope: documentation only, in a separate commit from the D-73 security change. No workflow run.
- The `equivalence-reports` artifact of run 48678520244 was archived unchanged under
  `docs/evidence/v0.7.0/tag-run-48678520244/`, with `SHA256SUMS` and the artifact digest. The
  sensitive-value scan found nothing.
- ci-matched x86_64 is formally recorded as NOT SHOWN EQUIVALENT. A release-notes addendum says
  full x86_64 equivalence is not claimed. Backlog 0.8-09 covers the FHIR validation
  instability.
- No gate, threshold, volatile entry or earlier evidence changed.

## 2026-12-10 — Claude Code, push and pull request for D-73

- Scope: the owner authorized a push of `v0.8.0-c1-smoke` and a pull request to `main` only.
  Merge, manual workflow runs, IAM changes, Terraform apply or import, ECR publication,
  campaigns and release v0.8.0 are not authorized.
- Remote state:
  - `origin/main` (`b010cb1`, v0.6.0) is an ancestor of the branch: no divergence, no commit
    missing locally, no open pull request.
  - The branch adds three unpublished commits (`9556341`, `6aa3286`, `75100d4`) on top of the
    published `v0.7.0-upstream-v3.9.0`. The pull request therefore also carries the 24 v0.7.0
    commits, which `main` never received.
- Sensitive data:
  - `check_repo.py`: 364 files, 0 findings.
  - Added lines and messages of all 27 commits: 0 findings.
  - Only test placeholder account IDs and the existing author identity appear.
  - The PR body was scanned the same way.
- Triggers reviewed:
  - Only `ci.yml` reacts to a pull request. It reads contents only and uses no secrets, AWS
    action or environment.
  - Push-triggered workflows are limited to `main`, tags, or paths unchanged since the published
    tag.
  - `aws-oidc-check`, `lifecycle` and `regression` are manual only.
- Push without force; [PR #1](https://github.com/matheusjo83/payer-data-readiness-aws/pull/1)
  opened.
- CI [48693401187](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48693401187):
  checks, lint, security, terraform and adapters all succeeded. The log has no AWS
  authentication. The PR is mergeable and clean.
- This entry and the handoff update are pushed to the same branch as a documentation-only
  commit.

## 2026-12-10 — Claude Code, manual set-up verification (read-only)

- Scope: record the owner's manual set-up, then check the PR and the V-1 prerequisites. No merge,
  workflow run, AWS call or provisioning. No sensitive value is recorded.
- Owner-reported, AWS side not read:
  - the trust of the temporary role matches document 17, section 11.1, with the immutable `sub`
    and `job_workflow_ref`;
  - the role has no infrastructure policy;
  - no permanent credential exists.
- GitHub REST, read-only:
  - environment `aws-campaign`: reviewer `matheusjo83`, `prevent_self_review: false`, no wait
    timer, `can_admins_bypass: false`;
  - its branch policy allows `main` only, with no tag;
  - one environment secret, `PDR_OIDC_CHECK_ROLE_ARN`, and no environment variables;
  - no repository variables or secrets;
  - OIDC subject still immutable, prefix unchanged; repository public.
- PR #1:
  - open, not a draft, mergeable and clean, 28 commits, head `0d79118`;
  - `ci` succeeded twice;
  - no review decision is required.
- Findings:
  - `aws-oidc-check.yml` is not registered: it is not on `main`, so V-1 needs the merge first.
  - `main` has no branch protection or ruleset (R8).
  - A merge would trigger `ci`, `images`, `k6` and `ducklake-stress` on `main`. None of them
    uses AWS or publishes anything. `k6` should repeat the known upstream Grype failure.
- These handoff and work-log edits are not committed: no commit or push was authorized in this
  step.

## 2026-12-11 — Claude Code, main protection, merge of PR #1, v3.10.0 assessment

- Ruleset `protect-main`, validated through the GitHub REST API (read-only):
  - active; `refs/heads/main` only; no bypass actors;
  - deletion and non-fast-forward pushes blocked;
  - pull request required: 0 approvals, review threads resolved;
  - strict required checks: `checks`, `lint`, `security`, `terraform`, `adapters` (integration
    15368).
  - Residual R8: the owner, as administrator, can still edit or disable the ruleset. Squash and
    rebase remain allowed merge methods.
- Before the merge:
  - environment `aws-campaign` unchanged;
  - PR #1 head `1c4cfe0`, with all five checks successful on that head;
  - no concurrent change;
  - earlier commits contained in the branch;
  - equivalence evidence checksums verified.
- The merge was authorized by the owner: a merge commit pinned to the head, `dbfc777`. The branch
  was kept, no ruleset was bypassed, and no tag or release changed.
- Runs on `dbfc777`:
  - `ci` 48696513948 succeeded;
  - `images` 48696513902 succeeded;
  - `ducklake-stress` 48696514127 succeeded (23 minutes);
  - `k6` 48696514004 failed only the Grype step of `upstream (amd64)` and `upstream (arm64)`.
    This is the same pattern as tag run 48678520295, the retained Critical. Not suppressed.
- `aws-oidc-check.yml` on `main` is identical to the reviewed file. The exception rule finds
  nothing, and the workflow has 0 runs. Its only explicit AWS call is `sts get-caller-identity`.
- Upstream v3.10.0 assessment (read-only clone outside the repository):
  - [document 18](../18-upstream-v3.10.0-impact.md), D-74 proposed, backlog 0.8-10;
  - patch `0001` fails `git apply --check`; patch `0002` applies;
  - v3.10.0 does not touch the FHIR validation steps behind 0.8-09.
- No AWS call or workflow run. AWS spend USD 0.00.

## 2026-12-11 — Claude Code, V-1 authentication check, D-73 accepted, D-74 approved

- The owner merged PR #2 as `05e7329`; only `ci` ran.
- Authorized by the owner: one `aws-oidc-check` run.
  - Run 48700735970 was dispatched on `main`.
  - The run waited at the `aws-campaign` gate. The owner approved it; Claude Code did not.
  - The job succeeded in 16 s, with the line `result: pass (the expected role was assumed)`.
- The log was reviewed in a scratch directory and is not copied into the repository:
  - no account ID or ARN;
  - credentials masked;
  - the role unique ID present (R2);
  - one sanitizer match, a false positive (a masked variable).
- Conclusion: IAM evaluates `job_workflow_ref` for this non-reusable workflow, with the immutable
  environment subject. V-1 is resolved and the trust is unchanged.
- The owner accepted D-73 and approved D-74 (C1 on v3.9.0; v3.10.0 after C1, before C2).
- Recorded:
  - evidence `docs/evidence/v0.8.0/v1-oidc-check.md`;
  - document 17, ADR 0010 and its index;
  - D-73 and D-74, backlog 0.8-01 and 0.8-10;
  - document 18, the compatibility matrix, status and this handoff.
- AWS: only the STS calls of the check. No provisioning, IAM change, Terraform or ECR. AWS spend
  USD 0.00.

## 2026-12-11 — Claude Code, guardrails plan (0.8-02) and D-75

- Authorized by the owner: a read-only OIDC provider check and a plan, with no apply.
- Session: the local named profile (an assumed role), us-east-1. No identifier was printed.
- Provider:
  - URL is GitHub's, client IDs exactly `sts.amazonaws.com`;
  - one thumbprint, no tags;
  - it is the only OIDC provider in the account.
- Plan, run in a scratch copy with a local backend override (no repository change, no state
  written):
  - 1 import, 29 to add, 1 to change (the provider's default tags only), 0 to destroy;
  - no name conflicts with existing resources.
  - Two harness errors before the final plan are kept here: the scratch copy lacked `lifecycle/`.
- Findings:
  - the account Lambda quota is 10, so the reservation of 1 would fail (fixed by D-75);
  - the alert topic has no subscription (the owner adds one after the apply);
  - the owner's manual USD 50 budget exists alongside the planned one;
  - the deploy role's inline policy is 9,865 of 10,240 characters.
- D-75 (owner): the watchdog reservation becomes optional, and the first apply uses local state
  migrated to the created bucket. Tests: `budget-guardrails` 6 of 6, including the reservation
  cases.

## 2026-12-11 — Claude Code, guardrails apply (0.8-02)

- Authorized by the owner: after PR #4 (D-75) was merged as `46197cc`, a fresh plan and then the
  apply on that plan.
- Source: `git archive` of `46197cc` in a working directory outside the repository; the local
  named profile, us-east-1; Terraform 1.17.3, AWS provider 6.75.0.
- Plan: 1 to import, 29 to add, 1 to change (provider tags), 0 to destroy; watchdog reservation
  none (D-75).
- Apply: 1 imported, 29 added, 1 changed, 0 destroyed, no error.
- State: migrated from local state to the created bucket (`guardrails/terraform.tfstate`); local
  copies outside the repository, owner-only. A later plan showed no changes (output not kept).
- The owner subscribed an email address to the alert topic.
- Recorded (this branch, `guardrails-apply-evidence`): evidence
  `docs/evidence/v0.8.0/guardrails-apply.md`; backlog 0.8-02 done; document 17 section 16;
  status; handoff.
- AWS: the guardrail stack only. Session spend USD 0.00 (measured: no priced calls); about
  USD 0.05 a month from now on (estimate).
- Pending: 0.8-03 (retire the temporary role), environment secrets, 0.8-04 (`cleanup.yml`).

## 2026-12-11 — Claude Code, retire the temporary authentication check (0.8-03, local only)

- Authorized by the owner: local preparation only. No commit, push, merge, IAM change, role
  deletion, Terraform against AWS, secret or deploy.
- Verified read-only through the GitHub API: PR #5 merged as `e3fda1d`; environment
  `aws-campaign` holds no secret; no repository secret or variable; `aws-campaign` is the only
  environment; `aws-oidc-check` has one run, 48700735970 (2026-12-11T02:46:21Z, success); no open
  pull request; one worktree, clean, no stash.
- Branch `retire-temporary-oidc-role` from `main` at `e3fda1d`:
  - removed `.github/workflows/aws-oidc-check.yml`;
  - `tools/checks/check_repo.py`: the exception and its rules removed (D-25 has no exception);
    `aws-campaign` reserved for `campaign.yml`;
  - `tests/test_oidc_check.py`: the exception's mutation tests replaced by tests that refuse its
    return; the environment-confinement tests kept;
  - residual references updated: document 17 (sections 8, 11.3, 11.6, 16), ADR 0010, security
    requirement S-02, the comment in `modules/iam-guardrails/github.tf` (comment only), status,
    backlog 0.8-03. Historical records unchanged, the V-1 evidence included.
- Tests: `check_repo.py` 0 findings; unit tests 372 OK (102 skipped); `tools/terraform/check.sh`
  passed (Checkov 127 passed, 0 failed); Ruff, actionlint and zizmor (offline, auditor) clean.
- AWS: no call. Spend USD 0.00.
- The owner then authorized commit, push (no force) and the pull request only. Rechecked before
  the commit: `origin/main` still `e3fda1d`, no open pull request; the `github.tf` change is
  comment-only (no non-comment line, `terraform fmt` clean); no account ID, ARN, key or endpoint
  in the added lines.
- Pending: the owner's merge; after it, role deletion by the owner and the CloudTrail check, each
  under separate authorization.

## 2026-12-11 — Claude Code, record the temporary role retirement (0.8-03)

- Verified read-only through the GitHub API: PR #6 merged by the owner as `50d3166`
  (2026-12-11T12:18:18Z), required checks green.
- The owner deleted the role `github-payer-data-readiness-aws` in the AWS console (no policy, no
  boundary, confirmed before the deletion); provider and other roles kept (the owner's statement).
- Authorized by the owner: `iam:GetRole` on the deleted role, read-only CloudTrail lookups and
  local records only. No AWS change, commit, push, pull request, Terraform, secret, `cleanup.yml`
  or campaign.
- AWS calls (profile `pessoal`): `iam:GetRole` (`NoSuchEntity`, 12:29:05Z);
  `ec2:DescribeRegions` (17 enabled regions, to scope the lookups); `cloudtrail:DescribeTrails`
  (no trail); `cloudtrail:LookupEvents` by resource name in us-east-1 (`CreateRole`,
  `UpdateAssumeRolePolicy`, `DeleteRole` at 12:23:39Z, all by the root user identity) and by event
  name `AssumeRoleWithWebIdentity` in all 17 regions (one event, the V-1 run at 02:49:29Z).
  Raw output kept outside the repository (contains account identifiers). Repeated in all
  17 regions up to 12:31:53Z and, with the owner's authorization, a final time up to 12:41:07Z
  (past the usual 15-minute delivery delay): same single event, no new role event.
- Provider, read-only with the owner's authorization: `iam:ListOpenIDConnectProviders` (one),
  `iam:GetOpenIDConnectProvider` (client ID `sts.amazonaws.com`, one thumbprint, ten `pdr:`
  tags); CloudTrail provider events: the creation (00:35:14Z) and one tagging (03:17:30Z,
  consistent with the guardrails apply), no delete, thumbprint, client ID or untag event.
- Tests: `check_repo.py` 0 findings; unit tests 372 OK (102 skipped); the new evidence passes
  `sanitize.py` unchanged (0 replacements).
- Files (branch `record-temporary-role-retirement`): new
  `docs/evidence/v0.8.0/temporary-role-retirement.md`; document 17 (sections 11.3, 11.6, 16),
  backlog 0.8-03, status, handoff, this log.
- Spend: USD 0.00 (estimate, no priced call).
- The owner authorized commit, push (no force) and the pull request; the merge stays with the
  owner. The owner sets up the environments and secrets (document 17, section 11.3) by hand.
- Pending: the owner's merge; environments and secrets; 0.8-04.

## 2026-12-11 — Claude Code, environments validation and cleanup design (0.8-04)

- Verified read-only: PR #7 merged by the owner as `24c7e9c` (2026-12-11T12:49:50Z); no open
  pull request, one clean worktree, no stash; local `main` fast-forwarded to `24c7e9c` with no
  concurrent change.
- Authorized by the owner: read-only GitHub API validation, local records and the design of
  `cleanup.yml`. No AWS call, implementation, commit, push, merge, Terraform, campaign, image
  publication or new environment.
- GitHub API calls (read-only):
  - environments, their deployment branch policies, secret names (values never requested) and
    variables;
  - repository secrets and variables, the OIDC subject customization, the workflows on `main`,
    and ruleset 29247946.

  Result: as the owner stated and as document 17, section 11.3 requires; no divergence.
- Design read: `teardown.py`, `inventory.py`, `tags.py`, `watchdog.py`, `simulate.py`,
  `campaign.yml` template, `modules/iam-guardrails` (cleanup policy), `budget-guardrails`
  (watchdog schedule disabled and handler in dry-run by default, as the C1 preflight records).
- Findings for the owner (design document, section 2.1):
  - G1: the cleanup role's EC2 removals are not scoped by tag (`Resource = "*"`, region
    condition only);
  - G2: tag-removal verbs (`ec2:DeleteTags`, `rds:RemoveTagsFromResource`) are inherited;
  - G3: the registry is one object (versioned, recoverable);
  - G4: destroy may need non-removal calls (hypothesis until C1).
- Files (branch `github-environments-and-cleanup-design`, not committed):
  - new: `docs/evidence/v0.8.0/github-environments.md`, `docs/19-cleanup-workflow-design.md`;
  - changed: document 17 (sections 11.3, 16), backlog 0.8-04, status, handoff, this log.
- Spend: USD 0.00 (no AWS call).
- Pending: the owner's decisions A-63 to A-69; commit and pull request of these records.

## 2026-12-11 — Claude Code, D-76: cleanup design refinements (0.8-04)

- The owner approved A-63 to A-69 and option A, subject to refinements (G1, G2, cleanup
  safeguards). Recorded as D-76 in the approvals log.
- Preservation check before editing:
  - one worktree, no stash, no open pull request;
  - `origin/main` at `24c7e9c`, no remote change since;
  - the local uncommitted records of the previous step intact;
  - no other agent's work found.
- AWS documentation read through the web-fetch agent:
  - the EC2 Service Authorization Reference: every cleanup EC2 action supports
    `aws:ResourceTag`; no condition key identifies a default VPC; `ec2:CreateAction` is
    available on `CreateTags`;
  - the RDS reference, partly read: `RemoveTagsFromResource` supports `aws:TagKeys`;
  - the EC2 guide on tagging at creation;
  - the IAM guide on tag-based access control.

  Pages not read in full are noted in document 19.
- New finding: `aws_default_security_group` in `modules/network` tags the VPC's default security
  group after creation, which create-time-only EC2 tagging forbids. Decision A-70 opened with
  three alternatives. A-71 (lease object) is also open.
- Files: document 19 rewritten; approvals (D-76), document 17 section 16, backlog 0.8-04,
  status, handoff, this log.
- No AWS call; spend USD 0.00.

## 2026-12-11 — Claude Code, G1, G2, A-70, A-71 IAM change (offline, D-77)

- Preservation check:
  - PR #8 merged by the owner (`c5ab382`);
  - no open pull request, no stash, one worktree;
  - local `main` fast-forwarded with no concurrent change.
- References read through the web-fetch agent: the AWS Service Authorization Reference pages for
  EC2 (`TerminateInstances` in full), RDS, ECS, Logs, Step Functions, Scheduler, Lambda, ECR,
  Secrets Manager, IAM and S3; the S3 conditional-writes guide; the STS session-policy pages; the
  IAM evaluation logic; the `configure-aws-credentials` README. Raw and summary-only rows are
  marked in the evidence.
- Provider source read at tag `v6.75.0` (GitHub API, public): EC2 resources tag on create;
  `aws_default_security_group` tags only on a difference.
- Branch `iam-g1-g2-guardrails`:
  - `modules/iam-guardrails` (main, github, variables, outputs, tests);
  - campaign root (providers alias, the locked default group, tests);
  - `modules/network` (the default group moved out);
  - guardrails root (`aws_vpcs` data source, test);
  - new `tools/checks/iam_mutations.py`, `tests/test_iam_mutations.py`;
  - evidence `iam-g1-g2-offline.md`;
  - D-77; documents 17 and 19; backlog 0.8-12; status; handoff.
- Tests:
  - IAM `terraform test` 20/20;
  - `tools/terraform/check.sh` exit 0 (Checkov 0 failed, no waiver added);
  - mutations 16/16 detected;
  - unit tests 375 OK (102 skipped);
  - `check_repo.py` 0 findings;
  - Ruff clean.

  First attempts failed and were fixed:
  - `terraform validate` refuses a module with `configuration_aliases` run alone, so the
    default group moved to the root;
  - the mutation harness needed the whole `infra/` tree and module registration.
- No AWS call; spend USD 0.00.
- PR #9 opened. The first CI run (48793409453) failed `lint`: Ruff EXE001, a shebang without the
  executable bit on `tools/checks/iam_mutations.py`. The local Ruff run on the two files did not
  apply the repository-wide check. Fixed with the executable bit; run 48794249019 passed 5/5.
- Pending: the owner's review and merge; the guardrails plan and apply (separate authorization);
  then the cleanup implementation.

## 2026-12-11 — Claude Code, guardrails plan (D-78) and cleanup read fix

- Preservation check:
  - PR #9 merged by the owner (`7587d51`); local `main` fast-forwarded;
  - no open pull request, no stash, one worktree;
  - other branches untouched.
- Before the plan:
  - the caller's account equals the applied state's account guard (compared locally, not
    printed);
  - backend unchanged and `.terraform` not reinitialized;
  - lock file identical;
  - remote state: one version, no lock, same 25 resources and attributes as the local
    pre-migration copy.

  The lineage and serial differ (recorded as a finding).
- Working directory: the seven files changed since `46197cc` were replaced from `7587d51`, with
  the originals kept in `pre-7587d51/`.
- Plan from `7587d51`: `6 to add, 6 to change, 0 to destroy`. The 13 drift entries are all
  computed values read for the first time.
- Review from the plan JSON:
  - the eight moved denies are unchanged (registry deny strengthened with leases);
  - one default VPC is denied;
  - the widenings are only leases, F1 and statement merges.
- Regression found: cleanup lost `s3:GetAccelerateConfiguration`,
  `s3:GetReplicationConfiguration` and `secretsmanager:GetResourcePolicy`, which a destroy
  refresh calls.

  Fixed on `fix-cleanup-refresh-reads`:
  - a deploy-reads-are-cleanup-reads assertion;
  - mutation 17.

  Results:
  - IAM tests 20/20;
  - mutations 17/17;
  - second plan, from the fix: the same counts, with only the cleanup policy differing.
- One process slip: a policy summary cut a line before the account mask was applied, so part of
  an account ID appeared in a local terminal only. Nothing was written to the repository or any
  log. Later scripts mask before cutting.
- No apply, import, `state rm`, `force-unlock` or destroy. No IAM change. Spend USD 0.00.


## 2026-12-11 — Claude Code, cleanup review, mutation runner and watchdog proposal (PR #12)

- Preservation and sync:
  - PR #10 merged by the owner (`1b8d7c1`, 14:40Z).
  - PR #11's base was still `fix-cleanup-refresh-reads` and was retargeted to `main` through the
    REST API (`gh pr edit` failed on a Projects-classic GraphQL deprecation). Its diff against
    `main` held only its own commit.
  - A local `git rebase` onto `origin/main` was undone at once with `git reset --keep` to the
    pushed head, because publishing it would have needed a force push. Nothing was pushed from it.
  - The owner merged PR #11 at 15:06Z on `96885ec`. The review commit `bbf9703` was pushed after
    that, so it goes to `main` through PR #12 from a new branch at the same head. No history was
    rewritten.
- CI findings on PR #11, fixed in `96885ec`:
  - **EXE001:** a shebang without the executable bit, the same as PR #9.
  - **Nine `check_repo.py` findings in new files:** the local run had reported 0 findings
    because the files were not yet tracked.
  - Fixes: placeholder-account ARNs in tests, split regex literals, dummy moto keys set by name.
  - The lesson is saved in local memory: stage new files before the check, and set the
    executable bit on every file with a shebang.
- Review and mutation run (`bbf9703`):
  - `tools/checks/lease_mutations.py` applies 28 mutations.
  - **First run: 11 survived:**
    - two were mutation errors (one deleted a step instead of moving it; one removed one of two
      redundant protections, now mutated together);
    - nine were test gaps.
  - **Two of the gaps were code defects:**
    - `Lease.ensure()` passed after the local deadline;
    - a retried release whose first write landed was reported as a lost lease.
  - Neither path is called by the merged code.
  - **Second run:** 28 of 28 detected.
  - The first mutation run copied provider binaries and filled `/tmp` (ENOSPC). The temporary
    directory was removed automatically; the runner now copies only `git ls-files` output.
- Template: the verify job loses `actions: read`. It calls no GitHub API. zizmor's auditor
  persona is now clean.
- Documentation:
  - document 19, section 12 (as built, proof categories, residual risks, pending);
  - document 21 (watchdog proposal, A-72 to A-76; IAM W1 narrowing and W2 Step Functions reads,
    not applied);
  - documents 04 (0.8-04, new 0.8-13), 05 (open A-72 to A-76), 17 and status;
  - the handoff.
- Tests at `bbf9703`, one run with the development dependencies:
  - 447 collected, 418 passed, 0 failed, 29 skipped (28 need `PDR_INTEGRATION=1` and
    PostgreSQL, 1 a real Docker CLI);
  - Ruff, `check_repo.py`, actionlint and zizmor clean.
- `k6` workflow: its `upstream` jobs failed on `173f6dc`. This is by design: the recorded zlib
  Critical. The run was triggered by the change under `tools/security/`, and the jobs fail the
  same way on `main`.
- No AWS call, no apply, no IAM change, no watchdog change. Spend USD 0.00.

### Effort record (for the technical article; local clock, UTC)

| Item | Estimated | Measured |
|---|---|---|
| This phase (sync, review, mutation runner, fixes, documents, PR) | 1.5 to 2 h (given to the owner before the phase) | 14:57:49Z to 15:16Z wall clock for sync, review, fixes and most documents, by the local clock (AI-assisted; no separate human working time measured) |
| Unit suite, standard library only | — | 13.0 to 13.3 s per run |
| Whole suite with the development dependencies (447 tests) | — | 223.6 s |
| Moto-backed modules (115 tests, earlier run) | — | 189.3 s |
| Mutation run, 28 mutations | — | 75.9 s (first), 71.7 s (second) |
| CI wait, PR #11 first commit (`173f6dc`) | — | failed checks reported in about 20 s; run superseded and cancelled after 5 min 18 s |
| CI wait, `96885ec` | — | 6 min 32 s (14:59:31Z to 15:06:03Z), all five required checks green |

Human interventions (owner):
- merged PR #10 (14:40Z) and PR #11 (15:06Z);
- interrupted one test command to ask for the remaining time, then chose "PR with code and tests
  first";
- authorized this phase.

Problems and corrections are listed above, in order.

## 2026-12-11 — Claude Code, review before the watchdog and any AWS step (no commit)

- **Sync and preservation:**
  - PR #12 was merged by the owner (`6334336`, 15:27:34Z).
  - Local `main` was fast-forwarded; no open PR, no stash, one worktree.
  - Both code fixes and the mutation runner are confirmed on `main`.
  - The edits below are on the local branch `review-next-steps-local`, uncommitted (commit not
    authorized).
- **Local memory:**
  - The overwritten file was compared with its original, recovered from the session
    transcript: 25 of 25 fact lines present.
  - A snapshot of the memory directory and the recovered original are kept outside the
    repository.
  - New rule: snapshot first, targeted edits only, diff afterwards.
- **Documents updated locally:**
  - document 19:
    - 12.6, session policies by job (plan read only; execute controlled removals; verify reads
      plus the registry and lease writes);
    - 12.7, the intent-to-call window, risk reduced, not eliminated;
    - gate 7, the campaign side of the lease;
  - document 20:
    - section 4, protocols for levels S, M, A and C;
    - section 5, state of the D-78 plan;
  - document 21:
    - section 14, W1 and W2 in detail;
    - section 15, decision records A-72 to A-76;
    - the cleanup's `max_runtime_s` corrected to 2700;
  - document 17 (session policy wording);
  - status;
  - the docstrings of two tests;
  - the new [review record](../evidence/v0.8.0/next-steps-review.md) (k6, the untested tests,
    the effort record, the critical path to C1).
- **Findings:**
  - the D-78 plan files are stale: the watchdog package includes `lifecycle/`, which changed
    after them. A new plan from `main` is required before any apply;
  - a break-glass lease has no platform bound;
  - `aws-preflight` does not exist;
  - the Docker-shim test needs the absence of Docker, so it runs nowhere;
  - the 28 integration tests run in CI (`adapters`, 65.9 s on PR #12).
- **CI wait:** PR #12, 7 min 32 s.
- No AWS call, no Terraform run, no commit, push or merge. Spend USD 0.00.
- **Follow-up (15:38Z):** the owner approved this review for a pull request and recorded D-79
  (A-72 to A-76 with conditions) and D-80 (parallel offline work, one guardrails plan, M-pre).
  - Work fronts are logged separately from here on: documentation, guardrails plan, M-pre,
    `campaign.py`, watchdog, break-glass, tests, images, `aws-preflight`.
- **Front: guardrails plan (D-80).**
  - The approved working directory was synchronized with `git archive 6334336`; the originals are
    kept.
  - Plan run 15:40:40Z–15:40:54Z (14 s): 6 to add, 7 to change, 0 to destroy, as the hypothesis.
  - The plan, JSON and hashes are kept outside the repository.
- **Front: IAM simulation M-pre.**
  - 15:43:14Z–15:45:00Z, 74 scenarios: 70 as expected, 4 differing, with no weaker protection.
  - Six extra probes explained D11.
  - Findings: the watchdog's policy has no deployment-id condition, no permanent-resource deny
    and no default-VPC deny. They go into the W1 implementation.
  - Spend: USD 0.00 (estimate; IAM and the plan's API calls have no charge).

## 2026-12-11 — Claude Code, offline work of D-80 (fronts logged separately)

All times are UTC. Intervals overlap where fronts ran in parallel, so **none is added up**.
Figures are measured unless marked as estimates.

- **Front: documentation (PR #13).**
  - Created 15:39:46Z; merged by the owner 15:58:08Z.
  - CI: the first run was cancelled by a new push (15:39:49Z–15:47:23Z); the second passed
    (15:47:06Z–15:57:32Z, 10 min 26 s).
- **Front: tests.**
  - The 28 PostgreSQL integration tests ran locally in isolated `pdr-itest-*` containers
    (15:47:47Z–15:49:08Z; 28 OK in 80.7 s, none skipped). The containers were removed; no other
    project's container was touched.
  - The Docker-absent shim test now runs on machines with Docker (PR #14): a `python3` wrapper
    replaces the system path, the shim is unchanged, and a manual mutation was caught.
  - PR #14: created 15:48:38Z, merged by the owner 16:15:41Z. CI 8 min 51 s and 8 min 36 s
    (two runs).
- **Front: `campaign.py` (PR #15, [document 22](../22-campaign-controller.md)).**
  - Stages preflight to report; Terraform supervision; the lease across jobs.
  - Tests and mutations: 30 tests; 15 mutations (43 of 43 detected).
  - Open decisions: A-77 to A-80.
  - PR #15: created 16:13:50Z, merged by the owner 16:44:23Z. CI 13 min 2 s and 16 min 31 s.
- **Front: watchdog and W1/W2 (PR #16, document 23 on its branch).**
  - Lease protocol, activity signals, protected set, limits.
  - W1 and W2 in Terraform source only, with the IAM condition keys checked against the
    reference's machine-readable form.
  - Tests and mutations:
    - 33 new tests;
    - 18 code mutations and 6 IAM mutations, all detected;
    - `terraform test` 21 of 21.
  - Not applied. Created 16:52:21Z; CI pending at the time of writing.
- **Front: break-glass (PR #17, document 24 on its branch).**
  - Authorization record, operator, lease, intent, timeout, suspend detection, and a command that
    dies with the wrapper.
  - 22 tests; 11 mutations (54 of 54 detected).
  - Stacked on #15; retargeted to `main` after #15 merged.
- **Front: images, `aws-preflight`, cost, critical path (this change).**
  - The image proposal (A-81) and the `aws-preflight` instructions. The environment and secret
    names were checked through the API (names only).
  - The C1 cost reassessment: two lifecycles fit USD 3; a retry does not (estimate).
  - The critical path, updated (review record, section 5).
- **Defects found and fixed during the work:**
  1. The template passed the deployment ID into `run:` through an expression. It now uses an
     environment variable (template injection hardening; zizmor clean).
  2. The watchdog acted on the rest of a deployment after a listing error. It now stops.
  3. Its first concurrency test assumed overlap. Two sequential invocations acted twice in the
     fake, because the fake never changed state; real AWS would show `deleting`. The test now
     models the state change.
  4. A transient intent failure would have been retried: mutation
     `watchdog-continues-after-lease-loss` survived until the test modelled a single transient
     failure.
  5. The watchdog policy's new denies duplicated the text of two IAM mutation targets. The
     conditions moved to locals, and the IAM mutation check passed again.
  6. `preexec_fn` is unsafe with threads (Ruff PLW1509). It was replaced by a launcher that execs
     the command.
  7. Literal ARN patterns in the new code were reported by `check_repo.py`. They were rewritten in
     the repository's placeholder form.
- **Human interventions:**
  - three merges by the owner;
  - the owner merged `main` into two branches;
  - no other intervention.
- **AWS:** no call except the authorized plan and M-pre (front entries above). Spend USD 0.00
  (estimate: STS, IAM simulation and plan reads have no list price).
- **Not done:** the lifecycle-simulation scenario `watchdog` (test 20); a level-M simulation of
  W1 and W2; `publish.yml`; W4.

## 2026-12-12 — Claude Code, guardrails plan from `0b7ca07`, M-pre and F-12 (D-82)

- **Plan and M-pre (authorized, PR #34, merged).** After the consolidation merges: plan from
  `0b7ca07`, 8 to add, 8 to change, 0 to destroy; M-pre 95 scenarios, 94 as expected. W12: the
  default-VPC deny had no effect on `DeleteNatGateway`; probes showed the same for
  `DeleteVpcEndpoints` (finding F-12). The SSO token had expired once; the owner renewed it.
- **F-12, option 2 (D-82), offline, this change.**
  - Official reference checked: neither action lists `ec2:Vpc`; both list `aws:ResourceTag`.
    IAM operator semantics checked (a negated operator is true for an absent key; `Null`).
  - Six single-condition denies in `nat-endpoint-protection.json`, loaded into the new managed
    policy `pdr-github-network-guardrails` (the shared policy is at 5,718 of 6,144 characters) and
    into the watchdog's policy. Nothing widened; the default-VPC denies kept.
  - Code: `protected_reason` keeps a NAT gateway or endpoint whose VPC or whose default VPCs are
    unknown; `watchdog.select` requires the deployment's own unprotected VPC and the registry's
    name prefix.
  - Tests: 20 new; the watchdog lease fixtures now carry a VPC and a name; `terraform test`
    `f12_nat_endpoint_identification`; 12 IAM and 8 code mutations, all detected.
- **Defects found during the work:** a surviving code mutation (the test did not isolate the VPC's
  own protection); six watchdog tests failing on the fake cloud's names (the check was stricter
  than the cleanup's); both fixed, with a test and a mutation each
  ([record](../evidence/v0.8.0/f12-nat-endpoint-protection.md), section 5).
- **Human interventions:** the owner merged the consolidation PRs and #34, renewed the SSO login
  and chose option 2.
- **AWS:** the plan and M-pre calls only, before this change; none in it. No list price.
- **Not done:** the new plan and M-pre (after the merge), the real validation (proposal only),
  the apply (not authorized).

## 2026-12-12 — Claude Code, guardrails plan from `e5183ae` and M-pre (after F-12)

- After the owner merged #35 and `main` CI passed: working directory refreshed from
  `git archive e5183ae` (matched); state checked (no write since the apply, no lock held); plan
  14 to add, 8 to change, 0 to destroy; compared with `0b7ca07` resource by resource.
- M-pre: 170 scenarios (95 earlier, 75 F-12). V72 to V75 differ: the default-VPC limitation,
  expected and recorded apart, expectations not changed. W12 is now denied by three F-12
  identification denies, not by the default VPC: shown by three further simulations.
- First draft of the record attributed W12 to one deny only; the probe showed three; corrected
  before commit.
- **AWS:** STS, S3 version listing, plan reads, `simulate-custom-policy`, one `DescribeVpcs`.
  No change. No list price.
- **Not done:** the apply (proposal only), the dry-run validation.

## 2026-12-12 — Claude Code, guardrails apply of the `e5183ae` plan (D-83)

- **Before:** #36 merged by the owner (records only, the plan's inputs unchanged: the plan stayed
  valid). CI green on `e98dbce`. Checks of section 2 of the record. Dependency order derived from
  the plan's configuration; partial-apply and W4 recoverability shown before the apply.
- **Attempt 1, 11:06Z:** failed before any change (expired SSO token in the S3 backend). Not
  retried automatically; reported to the owner.
- **Attempt 2, 11:25Z, after the owner renewed the login and authorized it:** checks repeated;
  14 added, 8 changed, 0 destroyed, 15 s.
- **After:** read-only checks, all as planned. The evidence folder outside the repository was
  listable by other local users (mode 755); restricted to 700.
- **For the article (measured, this phase):** the F-12 fix offline from about 02:30Z to the
  pull request at about 03:40Z (assisted by AI; one surviving mutation and six failing tests found
  and fixed on the way); plan 12 s; M-pre 3 min 19 s for 170 scenarios plus three probes; the
  apply 15 s. Human interventions: four approvals (D-82, the plan, D-83, the retry), two merges
  (#35, #36), two SSO renewals. Findings: F-12; the W12 explanation corrected by probes before
  commit; the folder permissions. Limitations: V72 to V75; nothing AWS-validated yet.
- **AWS:** STS, S3 reads, IAM, Lambda, Scheduler, ECR, ECS, RDS, EC2 and tagging reads; the apply.
  Cost estimate USD 0.31 a month; to be reconciled with the bill.

## 2026-12-12 — Claude Code, plan after the apply and level M

- **Sync:** #37 merged by the owner (`d9ddf3f`); CI green; no stash, no open pull request; other
  worktrees hold untracked caches only. Thirteen historical checksums verified. The backend
  configuration file was `644` inside a `700` folder: set to `600`.
- **Plan after the apply, 12:15:18Z to 12:15:30Z (12 s):** exit code 0, no changes; nine drift
  entries, all read-only mirrors of the apply, each compared with the applied document.
- **Level M, 12:23:05Z to 12:24:38Z (93 s):** 186 scenarios (170 of the M-pre on the deployed
  roles and the live bucket policy; 16 supplementary W4 per role). Decisions identical to the
  M-pre; V72 to V75 unchanged. Waited for `main` CI before it.
- **Prepared:** the A1 protocol (two phases: the GitHub roles need the environments) and the F-12
  dry-run protocol. Found while preparing: the bucket's lifecycle rule expires noncurrent lease
  versions after 30 days, so version protection holds against principals only; recorded.
- **For the article (measured, not summed where they overlap):** apply attempt 1 at 11:06:24Z
  failed on an expired SSO token; recovery (the owner's login and authorization, then the
  repeated checks) until attempt 2 at 11:25:00Z: 18 min 36 s wall clock, mostly waiting for the
  owner; apply 15 s; plan after the apply 12 s; M-pre 3 min 19 s (170 scenarios); level M 93 s
  (186 scenarios). Human interventions in this step: the merge of #37 and the authorization.
- **AWS:** STS, IAM reads and simulations, S3 reads, Lambda, Scheduler and ECS reads, the plan's
  refresh. No change. Cost estimate under USD 0.001; to be reconciled with the bill.

## 2026-12-12 — Claude Code, A1a (W4 and the lease protocol on real S3), stopped at step 6

- **Preparation:** #38 merged by the owner (`287627e`); the script `tools/validation/a1a_lease.py`
  written (key guard, no SDK retries, error classes, stop at the first unexpected outcome);
  guard tested offline; two rehearsals against a local fake S3 (no AWS), which also showed that
  the fake does not enforce bucket policies. Pre-checks, keys registered at 12:44:30Z; waited for
  `main` CI.
- **Run, 12:49:12Z to 12:49:18Z (6.4 s):** steps 1 to 5 passed; step 6 got 501 `NotImplemented`
  from S3 instead of W4's 403; stopped. 6 PUT (2 accepted), 13 reads; about 1 KB stored;
  estimate about USD 0.00006.
- **After:** the S3 documentation read (no statement on `If-Match: *` or on the order of
  evaluation). Nothing retried, resumed or released. One test lease left `held`.
- **For the article:** preparation from the merge of #38 (12:40Z, GitHub) to the run at 12:49Z (script, rehearsals, checks, CI wait); the
  run 6.4 s; 6 of 12 steps run, 5 passed; one defect in the expectation (S3, not W4, answers
  `If-Match: *`); limitation: an administrator session, no plain-HTTP check.

## 2026-12-12 — Claude Code, A1a resumed from step 7 (D-84), complete with limitations

- **Preparation.** #39 was merged by the owner at 13:14:49Z (`9412ee4`), and the branch was taken
  from it.
  - The script was revised: resume mode, proof of the first run's object, the D-84 criterion,
    independent rounds, and one release write.
  - `a1a_rehearsal.py` was written. 18 offline scenarios against moto behaved as expected.
  - The first rehearsal found two defects of the rehearsal itself, not of the script. moto still
    ran the injected requests, and its own policy evaluation answered one scenario. The script
    stopped correctly in both cases.
  - The script was committed at 18:22:46Z (`3deeb5a`, SHA-256 `f74a46a1…`).
  - The read-only pre-checks ran at 18:23:00Z.
- **Run, 18:23:14Z to 18:23:34Z (20.4 s), exit code 0.**
  - Step 7 was refused by S3 (501).
  - All 10 rounds had one winner (200) and one 412. `p0` won every round.
  - Both leases were released.
  - Both deletions were refused with 403, with S3 naming a resource-based policy deny.
  - Requests: 32 PUT (21 accepted), 35 GET, 6 LIST and 2 DELETE (refused).
  - About 4.6 KB was stored. The estimate is about USD 0.0002.
- **For the article (measured; overlapping times not summed).**
  - From the merge of #39 to the owner's authorization: not measured.
  - From the authorization to the script commit: not measured.
  - From the commit to the run: 28 s. The run took 20.4 s.
  - 10 of 10 contests had exactly one winner.
  - One rehearsal defect was found and fixed before AWS was touched.
  - Limitations: the administrator session; W4's wildcard statements and plain HTTP are shown
    only in the simulator.

## 2026-12-12 — Claude Code, GitHub environments reconciled; A1b option B prepared offline (D-85)

- **Reconciliation (read only).**
  - #40 was merged by the owner at 18:43:11Z.
  - The GitHub API at 18:44:39Z showed five environments, six secrets, six rules, no variables,
    and the repository's OIDC prefix.
  - The trust policies were read from IAM: each role's environment and `job_workflow_ref`.
  - `terraform output -raw state_bucket` was compared with the backend, the bucket listing, the
    location and the owner, without displaying the name.
  - Earlier, at 18:34:56Z, `aws-preflight` was seen in GitHub's default state between its
    creation and its configuration.
- **Finding that changed the plan.** The trusts accept only `campaign.yml`, `cleanup.yml`,
  `reconcile.yml` and `publish.yml` on `main`.
  - A separate A1b workflow would be refused by STS.
  - The post-apply record had wrong environment names; it is corrected.
  - The owner chose option B.
- **Option B (offline).**
  - `campaign.yml` has the mode `a1b-validation`: four serial role jobs and skipped campaign jobs.
  - `a1b_roles.py` was written.
  - The account hash moved from the plan artifact to a job output after review: a 12-digit
    number's hash can be enumerated.
  - The run role's bucket check is an HMAC with a per-run salt.
  - The moto rehearsal passes 12 of 12; 8 template and plan tests were added; an integrity
    register was added.
  - The full unit suite with the dev dependencies passed: 630 tests, OK.
- **Defects found in my own rehearsals.**
  - Angle brackets in injected messages made the XML invalid, and botocore lost the code.
  - This also affected the A1a rehearsal rerun after its placeholder change: scenario 2 counted as
    passing without its attribution.
  - Both are fixed, and the attribution is now asserted. The A1a record is corrected.
- **Found.** F-13: the campaign jobs never install boto3 (0.8-20).
- **AWS.** STS, IAM, S3 and Terraform output reads only. No change; cost negligible, to be
  reconciled.
- **For the article.**
  - From the reconciliation read (18:44:39Z) to this record (19:01Z): about 16 minutes. The time
    of the owner's message was not measured.
  - Human interventions: the owner's GitHub set-up and the choice of option B.

## 2026-12-12 — Claude Code, A1b validation-only workflow, identifier review, F-13 (owner's review of D-85)

- **The owner's conditions.**
  - The first active `campaign.yml` allows A1b only, structurally.
  - No enumerable hash.
  - F-13 corrected offline in its own commit.
  - A regression test for the A1a rehearsal.
  - Push and a pull request, with no merge.
- **Concurrent work checked.**
  - `origin/main` is still `d065417`; there is no open pull request and no stash.
  - The other local worktrees hold only untracked build directories.
  - The unmerged local branches `a79-c1-scope-docs` and `backup/a81-resolution-5000819` were
    left untouched.
- **Structural lock.**
  - The mode was removed from the template, which is back to `main`'s version.
  - The validation-only file was written, with an allow-list checker.
  - Two of my mutations needed fixing: one regular expression did not match, and the test
    compared unchanged text.
  - Now 31 of 31 are caught, each by the expected rule.
- **Identifiers.**
  - My first version's SHA-256 of the account, in a job output, was enumerable.
  - The HMAC of the bucket needed a salt that crossed jobs as a job output, which anyone who can
    read the run can see.
  - Both were removed. Nothing crosses jobs. Each job checks its own role and account, and run
    reads the registry with an expected owner.
  - I first considered using the wording of run's 403 as the bucket proof. I rejected it: the
    same message can come from a bucket in another account.
- **F-13.**
  - `tools/requirements-aws.txt` pins seven wheels by hash. botocore was pinned to the
    development version, 1.44.20, instead of the newest compatible one.
  - Fresh-venv check: the install, `pip check`, both controllers' imports, and eight clients.
  - The local interpreter is 3.14 and the runner's is 3.12; the wheels are pure Python.
- **Rehearsals.** A1b: 16 of 16. A1a: 18 of 18, summary equal to the pre-run rehearsal
  (`117d776a…`).
- **AWS and GitHub.** No call in this round: everything was offline.

## 2026-12-12 — Claude Code, A1b activation (D-86): stopped at the registry check

- **Synchronization.**
  - #41 was merged by the owner at 19:42:13Z (`428bf97`).
  - All six checks had passed.
  - There were no concurrent changes.
- **Python 3.12 (offline).** The pinned `python:3.12-slim` image, with no network and no
  credentials. Results:
  - the hash-checked install of the seven wheels, `pip check`, the imports and the 8 clients;
  - `NoCredentialsError` on a remote call;
  - 35 pertinent tests OK, 16 skipped (PyYAML).
- **Integrity.**
  - The approved hash is unchanged and equals #41.
  - The ruleset was read: active, no bypass, five strict required checks. The owner is the only
    collaborator, and there is no CODEOWNERS file.
  - A coherent change to the workflow and the manifest is caught by the structural check when it
    leaves the allow lists, and by review otherwise. That is recorded, not hidden.
- **Prepared locally** (branch `a1b-activation`, not pushed):
  - the byte-for-byte copy in `.github/workflows/`;
  - the `check_repo.py` exception: fixed path, hash, copy and structure, lifting the two OIDC
    rules only;
  - 12 tests;
  - no SDK retries in the identity and listing clients.
- **Found.** `configure-aws-credentials` retries `AssumeRoleWithWebIdentity` up to 12 times by
  default. Disabling it changes the approved bytes, so the decision is the owner's.
- **Registry read (read only).**
  - The first attempt, at 19:44Z, failed locally because the SSO token had expired; no request
    was sent. The owner renewed the session.
  - At 19:50:46Z:
    - the identity, the profile and the region are as expected;
    - the bucket equals the Terraform output;
    - **`registry/deployments.json` is absent**, with no version;
    - `leases/` holds only A1a's keys, unchanged since 18:23Z.
  - The work stopped before the push and the pull request, as instructed. Initialization is
    proposed as option 1: the empty registry, by conditional create.
- **Measured.** From the owner's merge (19:42:13Z) to the registry read (19:50:46Z): about
  9 minutes. Mostly this was preparation done in parallel; it is not the total effort.
- **Human interventions.** The merge of #41 and the SSO renewal.
- **Cost (estimate).** Under USD 0.00005 for the reads.

## 2026-12-12 — Claude Code, registry initialization and the one-attempt OIDC revision (D-87)

- **Order deviation, recorded.** Local commit `3eb6019` was prepared before the registry check
  it depended on. It is kept as it is, with no rewrite.
- **Registry (the one authorized write).**
  - The offline validation with the real readers (`Registry`, `put_json`,
    `unresolved_deployments`, `watchdog.run`, `cleanup.registry_entry`, moto `register`) passed.
  - Three runs:
    - stopped by my over-broad marker precondition: Terraform's lockfile markers are expected;
    - then an `SSLError` in a read;
    - then complete, 19:58:20Z to 19:58:39Z.
  - The write was made once: 200, read-back identical, S3's checksum matches, one version added,
    nothing else changed. The watchdog is `DISABLED` and in dry-run.
- **The workflow revision.**
  - `disable-retry: true` in the four credentials steps. At the pinned commit, it covers both the
    token and the assume-role call.
  - The checker requires the exact credentials inputs.
  - The hash went from `888b3cd7…` to `741bc011…`, proposed rather than approved. Source and copy
    are identical.
- **Tests.**
  - 7 retry mutations, and a static test of one-attempt clients.
  - Rehearsals: A1b 16/16 (`b8a87d04…`) and A1a 18/18 (`117d776a…`), unchanged.
  - Python 3.12 with PyYAML: 51 tests, none skipped.
- **Times, measured separately.** These are not summed, because they overlap with waiting.
  - AWS operations (the initialization runs): 19:57:06Z to 19:58:39Z.
  - Offline validation and script: about 19:52Z to 19:56:54Z.
  - Workflow revision, tests and records: 19:58:39Z to about 20:05Z.
  - Human interventions: the D-87 approval and, before it, the SSO renewal. Their duration was
    not measured.
- **Cost (estimate).** Initialization: 1 PUT plus reads, under USD 0.0001. That is not a billed
  amount.

## 2026-12-12 — Claude Code, A1b run and C1 readiness (D-88)

- **A1b.**
  - Read-only pre-checks, all passing: CI, hash, registry, watchdog, budgets, campaigns.
  - One dispatch at 20:46:19Z.
  - The owner approved `aws-campaign`.
  - 29/29; the workflow was disabled at 20:50:16Z; read-back and CloudTrail agree
    ([results](../evidence/v0.8.0/a1b-results.md)).
- **C1 readiness.** Five blockers found:
  - B1 (no workload settings in the ECS tasks) and B5 (the cleanup SDK) fixed offline;
  - B2 and B3 presented for decision;
  - B4 prepared.
  - A TLS guard was added: `pdr-step` refuses the emulator's plain-HTTP settings on AWS.
- **Times by category (D-88 methodology; measured where marked, otherwise not measured).**

  | Category | Interval (UTC) | Measured |
  |---|---|---|
  | Human wait: the merge of #42 after its checks | about 20:10Z to 20:35:37Z | approximate start (the checks' end was not recorded) |
  | CI on `main` for the merge commit | 20:35:39Z to about 20:46Z | yes, from the run |
  | Real execution: A1b run | 20:46:21Z to 20:49:46Z (3 min 25 s) | yes |
  | Human wait inside it: the deploy approval | 20:46:36Z to 20:48:42Z (about 2 min) | yes |
  | Cloud configuration (read-only checks, read-back, CloudTrail, workflow disable) | about 20:38Z to 20:39Z, 20:50Z to 20:51Z, 20:55Z | yes, from the commands |
  | Application development (B1, the data-gap analysis) | about 20:42Z to 20:55Z, interleaved | approximate |
  | Security implementation (TLS guard, cleanup SDK) | interleaved with the above | not separated |
  | Tests | within the above, plus the final suites | see the pull request |
  | Rework | none in this block | — |

  Intervals overlap; they are not summed.
- **Cost (estimate, not billed):** A1b under USD 0.0005, the reads under USD 0.0001.

## 2026-12-12 — Claude Code — D-89: B2, B3, O-2 and O-3 preparation (branch `c1-path`)

- B2: `prepare` and `smart-key-writer` state machines; `pdr_adapters.artifacts` (SHA-256
  manifests per deployment, restore before consumers); seed creates the legacy schema on AWS; C1
  spec runs the three machines; smoke job 55 min, lease TTL 8,700 s.
- B3: `candidates` in `release-gates.json` (rc.1 `proposed`), `tools/release/candidate.py`,
  `gate.py` refuses non-final versions, preflight, deploy, publish and release paths.
- Cost: C1 USD 2.16 → 2.48 (estimate); all campaigns USD 29.86.
- Times (D-88 methodology; approximate, from commit and command times): application development
  (B2) about 21:33Z to 22:10Z; release and security mechanisms (B3) about 22:10Z to 22:35Z;
  tests interleaved; documentation about 22:35Z to 22:55Z. Rework: the key writer first placed in
  `prepare`, moved to its own machine after reading upstream (it reads the lakehouse); three
  controller tests adapted to the three-machine workload. Real execution: none. Human wait: none.

## 2026-12-12 — Claude Code — O-1 executed (A2, F-12 twice, watchdog, audit)

- A2 and the watchdog rehearsal passed.
- F-12:
  - run 1 stopped on `RequestLimitExceeded` during creation; fixed in #48;
  - run 2 gave 13/15, with two endpoint DryRun calls throttled;
  - `--only endpoints` and DryRun spacing prepared offline.
- The audit is clean. Times and cost are in `docs/evidence/v0.8.0/o1-results.md`.
- Rework attributed to throttling under the one-attempt policy:
  - one fix pull request and its CI;
  - one extra run;
  - the spacing follow-up.

## 2026-12-12 — Claude Code — D-90: Experimental Evidence Framework registered (branch `eef-backlog`)

- Files: `docs/04-release-plan.md` (new section, items EEF-01 to EEF-07), `docs/05-approvals.md`
  (D-90), the handoff and this log.
- Documentation only. No code, no AWS call, no resource; the campaign authorization criteria and
  the work in progress are unchanged.
- Tests: `tools/checks/check_repo.py`.
- Pending: the owner's detailed brief, then EEF-01 (design and ADR).

## 2026-12-13 — Claude Code — F-12 third run, O-1 concluded

- Endpoints only, no NAT gateway, DryRun calls spaced 3 s apart: 8/8, no throttling.
- The two cases left inconclusive by the second run are shown.
- The audit is clean.



## 2026-12-13 — Claude Code — candidate identity, reproducibility, Evidence Collector

- **#53:**
  - A-81 fix with a dedicated BuildKit builder pinned by digest; pipeline and api reproducible
    (measured locally);
  - ADR 0011: the code is the tag's commit; the authorization is at a descendant with a
    records-only delta checked for meaning; five identities;
  - `publish.yml` builds from the tag;
  - `campaign.yml` gate, with disable-retry.
- **Evidence Collector:** `tools/evidence/` (contract, collectors, package);
  `tools/lifecycle/campaign.py` integration; 18 collector tests; fixture package; go/no-go and
  O-2 block; effort consolidation.
- **Read-only checks:** environments, secrets (names only) and rulesets. Two divergences:
  `aws-publish` has no reviewer, and there is no tag ruleset.

## 2026-12-13 — Claude Code — EEF adoption (D-91)

- **Reference.** The GCP repository was read only, through `git archive` of `3db0f9a` (its
  `main`). Its working tree had uncommitted changes, which were not used. All 58 kit files match
  the kit manifest.
- **Vendored and added.** The kit is vendored unchanged and Ruff excludes it. Added:
  - the AWS adapter, sanitizer pack (the repository table), catalogue and style;
  - the `platform.aws` v1 schema;
  - `results/eef/` in the collector's package.
- **Profile 2.0.0 and a fix.** The profile refuses a not_applicable required indicator and a
  missing value without a reason. A defect was fixed: `upstream.version` could be recorded as
  measured with no value.
- **Indicator count corrected.** 72 = 58 required, 10 complementary (not 9), 1 C2, 2 C3, 1
  future.
- **Conformance and tests.** K1–K8 pass on the regenerated fixture; 17 new tests.


## 2026-12-13 — Claude Code — published EEF kit 1.0.0 reconciled (D-92)

- **Release read.** The public release `eef-kit-v1.0.0` of the GCP repository was read through the
  GitHub API: tag object → `b232b6d`. The tar SHA-256 `70718580…` is verified and its listing
  inspected before extraction in a scratch directory. The GCP repository was not modified.
- **Trial first.** On a disposable worktree, now removed, 772 of 774 tests passed with the
  published kit. Two kit conflicts were found (K-1, K-2) and the K9 layout (K-3).
- **Changed.**
  - The 64 shared files were replaced; `eef.lock` (kit format) replaces `eef.lock.json`, and
    `KIT-MANIFEST.json` is at the root.
  - The `aws-v1` schema moved to `eef/providers/aws/contracts/platform/`. Added:
    `eef/providers/aws/platform.py` and the adapter version.
  - The collector validates through the AWS validator; profile 2.0.1; the CI step runs K1–K9.
  - Docs: ADR 0013, D-92, 0.8-41 and 0.8-42, the reconciliation record, notes in the status,
    methodology, go/no-go and the #55 record.
- **Tests.** `tests/test_eef_aws.py` 22 (5 new, registered in
  `tools/checks/required/eef-kit-official.json`). Full suite and repository checks: see the pull
  request.
- **Kept.** The committed fixture package (profile 2.0.0) is unchanged and conformant. Its
  re-rendering differs only by a chart legend.
- **Pending.** Owner merge; X = merge commit; O-2 pull request (approvals row D-93).
## 2026-12-13 — Claude Code — pre-pin check: state-asserting tests (0.8-43)

- **Pin stopped.** #55 merged (`64399a7`), and its six CI jobs on `main` were checked. The O-2
  records were prepared on a local branch, but the suite failed in two tests that assert the
  pre-O-2 state. A simulation of the digest and O-3 records found four more.
- **Why it matters.** Tests are fixed at X (ADR 0011), so X could not be pinned at `64399a7`.
- **Fix.** The six tests now accept only the earlier or the exact activated state. The suite is
  green in the current state and with all the later records applied.
- **New X.** X becomes this fix's merge commit. rc.1 was never pinned or tagged.

## 2026-12-13 — Claude Code — session close (D-93)

- **X confirmed.** #57 merged (`da0b69f`); its six CI jobs on `main` passed. EEF K1–K9 and the
  kit integrity pass at X. The tag is absent.
- **O-2 pull request.** It was rebuilt at X with D-93, because #56 took D-92. The first
  preparation, at `64399a7`, is kept on a local branch and was never pushed.
- **Read-only AWS checks at close.** No temporary resources. The watchdog is DISABLED. Leases
  are released and the registry is empty. ECR holds 0 images. Budgets show USD 0.00 actual and a
  USD 0.304 forecast; no Cost Explorer query was made.
- **Tag-index observation.** The tag index lists 12 stale VPC-endpoint entries, while `describe`
  returns none. Recorded as an observation.
- **O-2 execution suspended** by the owner.

## 2026-12-13 — Claude Code — O-2 publication (D-93)

- **#58 merged** by the owner (`9274e46`); six CI jobs passed on `main`.
- **Pre-publication check.** The online `candidate.py` found no lifecycle run within 200 commits
  of X (the newest was 243 commits back). The offline pre-pin simulation had skipped that
  condition. With the owner's approval, the four scenarios were dispatched on the temporary branch
  `lifecycle-at-x` at X (runs 49127101291, 49127104009, 49127106536, 49127109372; `verify`
  passed in all). No code changed (0.8-44).
- **Read-only AWS checks.** Leases released, registry empty, watchdog DISABLED, ECR empty, no
  temporary resource, budgets USD 0.00. Result: GO.
- **Publish run 49128327489 (owner).** Build, identity, reproducibility, SBOM and Grype passed. The
  push succeeded, but the ECR scan waiter failed 2 s after the push with `ScanNotFoundException`
  (a race; 0.8-45). There was no release tag and no attestation. Nothing was retried, and the tag
  and image were kept.
- **Publish run 49132773691.** One owner-authorized re-dispatch. It succeeded with the same digest,
  `sha256:15c1a61b…5385b32f`. The release tag was added, and the provenance attested (Rekor
  4378850790).
- **Records:** `o2-publication.md` §1, §4–§8, `images/digests.json`, backlog 0.8-44 and 0.8-45,
  status, handoff. Checks: `check_repo` 0 findings; `candidate.py --images` admits C1-smoke
  (offline view).
- **Pending:** the owner's merge of the digest pull request; the O-3 authorization; deleting
  `lifecycle-at-x` after O-2.

## 2026-12-13 — Claude Code — O-2 closure and O-3 records (D-94)

- **O-2 closed.** #59 merged (`1611508`). The online `candidate.py --from-tag --images` admits rc.1
  for C1-smoke. The registry tag is on the digest, and EEF K1–K9 passes. `lifecycle-at-x` was
  deleted, and its four runs are still recognized.
- **Provenance verified locally** (OpenSSL, the Python standard library): the DSSE signature, the
  certificate identity, and the Rekor entry and its Merkle inclusion. Downloading a Sigstore
  verifier was not done; the trust anchoring stays pending (O-2 record §10).
- **O-3:** #49 closed (its template, test and `check_repo` changes are in X). New branch
  `o3-activation`: the `campaign.yml` copy (SHA-256 `58e8a688…`), `approved-campaign.json`, D-94,
  the O-3 record, status, handoff.
- **Costs:** the ECR storage of the published image (0.36 GB, about USD 0.04 a month) sits inside
  the guardrail estimate's `registry_gb = 2` line, so it is not counted twice.

## 2026-12-13 — Claude Code — C1 attempt 1 and the rc.2 design (ADR 0014, proposed)

- **Provenance:** `gh attestation verify` (GitHub CLI 2.107.0, downloaded by the owner, checksum
  verified) passed for the rc.1 digest: signer workflow, source commit `9274e46`, GitHub-hosted
  runner, SLSA v1, Rekor timestamp. Two negative controls failed as expected (another digest; a
  wrong source digest).
- **C1 go/no-go:** 17 items GO, read only. The owner enabled `campaign.yml` and dispatched C1.
- **Run 49138425217:**
  - preflight passed;
  - deploy stopped at `terraform plan` (D1);
  - destroy and audit could not list Lambda, KMS, logs and SQS (D2a).
  No apply, no resource (administrative inventory: 0). No retry.
- **Review:** D2b (audit S3 fail-open) and D2c (SNS topic) found by reading the policies against
  the code and the campaign root.
- **Records:** ADR 0014, `c1-attempt-1.md`, backlog 0.8-46, status, handoff.

## 2026-12-13 — Claude Code — rc.2 implementation (ADR 0014 accepted, D-95)

- **D1–D5** implemented as the ADR's amendments state; tests in `test_versions`, `test_iam_matrix`,
  `test_inventory_d2`, `test_ecr_scan_wait`, `test_prepin`, `test_iam_simulate`, `test_campaign`
  (`DeployStateTest`, three D5 moto runs) and `test_candidate` (cumulative cap).
- **Matrix:** 420 rows, 0 mismatches; 24 on `main`'s policies. It found, before X2: the absent ECS
  and RDS service-linked roles (measured read-only), `kms:DescribeKey` for the RDS managed
  secret, and the cleanup role's destroy of capacity providers and S3 bucket configuration.
- **Negative result kept:** a code mutation (`state-bucket-not-protected`) survived once the
  inventory stopped reading permanent buckets; `test_11` now also checks the cleanup's own
  protection directly, and the mutation is detected again.
- **Checks:** unit suite (standard library and moto), IAM mutations 69/69, code mutations 130/130,
  lifecycle simulation (seven scenarios, residual audit clean), Terraform check, ruff,
  `check_repo`, `security_integrity`.
- **Read-only AWS:** service-linked roles absent; Budgets month to date USD 0.00, last updated
  before the attempt (not evidence for it). No Cost Explorer.
- **Correction:** the campaign's `reconcile` stage writes the registry; there is no `reconcile.yml`.


## 2026-12-13 — Claude Code (guardrails applied; guardrails topic in the inventory, 0.8-51)

- With the owner's authorization: guardrails plan from `5dd0b22` (2 to add, 5 to change, 0 to
  destroy; the fifth is the watchdog Lambda code hash), apply of the saved plan, post-apply plan
  clean. Cleanup plans 49163578314 and 49165544900 stayed `inconsistent`; the second only on
  `messaging`. `iam:SimulatePrincipalPolicy` showed `DenyAlertTopicChanges` refusing the tag read
  of the guardrails topic. The inventory now identifies that topic by exact name; the deny is kept.
  An IAM-level alternative was drafted and dropped (the ADR rejects weakening a guardrail for a
  read). See [record](../evidence/v0.8.0/rc2-authenticated-validation.md).

## 2026-12-13 — Claude Code (keyed cleanup handoff, 0.8-52)

- Cleanup plan `clean` after #63; the owner-authorized execute stopped before any action on two
  pre-existing defects of the keyed handoff (A-71). Fixed with the first tests of that path; the
  salt is public in step logs, so keys are hashed without the account ID (0.8-53). Lease released by verify, registry
  `active`. See [record](../evidence/v0.8.0/rc2-authenticated-validation.md#6-recovery-cleanup-plan-clean-first-execute-refused-2026-12-13-after-63).

## 2026-12-13 — Claude Code (recovery of smoke-12131709-1158 complete, 0.8-50)

- After #64: cleanup plan `clean`, execute `clean` (0 actions), verify `audited-clean`, lease
  released; independent administrator inventory 0 resources. Recorded in
  [rc.2 authenticated validation §7](../evidence/v0.8.0/rc2-authenticated-validation.md#7-recovery-completed-2026-12-13-after-64).

## 2026-12-13 — Claude Code (pre-pin validation at 2d31add, 0.8-54)

- Lifecycle scenarios on `2d31add`: success `success`; failure, cancel, timeout ended failed by
  design with `verify` success. `prepin.py` would have refused them (it read the run's own
  conclusion). `iam_simulate.py` on the applied roles: 421 rows, 6 mismatches, all tool artifacts
  (placeholder account in `iam:PermissionsBoundary`; ECS list rows on a cluster ARN), each replayed
  by hand with the right context: allowed, and the boundary condition still denies another
  boundary. Fixed in one pull request; X2 moves to its merge. Replay with the fix (read only,
  owner's profile): 421 rows, 0 mismatches (353 allowed, 68 denied, all as expected).

## 2026-12-14 — Claude Code (state-asserting pre-pin test, 0.8-55)

- The rc.2 records pull request (#67) failed CI: `test_prepin` read the live `release-gates.json`
  and required rc.2 `proposed`. The same class as #57; the pre-pin simulation of the records,
  done for rc.1, was skipped this time. Fixed (a pre-pin view of the gates in the test); the
  records are now simulated on the fix (unit suite, standard library and moto) before the new X2.
## 2026-12-13 — Claude Code (rc.2 authorized at X2 c331c78, D-96)

- X2 = merge of #68 (the first X2, merge of #66 at b129bfd, was dropped when #67's CI failed on a state-asserting test, 0.8-55). CI on X2 reused; lifecycle scenarios dispatched on X2 (simulator only),
  `verify` success in all four; `prepin.py` may be pinned (18/18). Records pull request: rc.2
  authorized, publish activation, campaign manifest on rc.2, EEF record of the recovery and the
  two audit runs kept apart. See [record](../evidence/v0.8.0/rc2-authorization.md).

## 2026-12-14 — Claude Code (rc.2 tagged, published, digest recorded; D-96 package steps 1 to 4)

- **Tag:** the owner created `v0.8.0-rc.2` at X2 `c331c78`; `candidate.py --from-tag` at `main` `0a48e3c`:
  admitted. The four tag-triggered workflows failed as on rc.1 (0.8-56).
- **Publication:** run 49187482014 (owner approved `aws-publish`), both jobs green, no re-dispatch.
  Digest `sha256:5d60baeb…8f82b` (not equal to rc.1's, as expected).
- **Validation (read only):** manifest hash equals the digest; repository immutable; scan Critical 0;
  archive and SBOM hashes; attestation subject, provenance, certificate identity, DSSE signature,
  Rekor time; three negative controls. Full `gh attestation verify` (CLI 2.107.0 on the owner's
  authorization, checksum verified): passed; four negative controls refused.
- **Record:** `images/digests.json` replaced by the run's record (byte copy); evidence
  `rc2-publication.md`; backlog 0.8-56; status; handoff.

## 2026-12-14 — Claude Code (O-3, C1 go/no-go GO, session close)

- **#69 merged** (`00799e5`); CI green. `candidate.py --from-tag --images`: admitted.
- **O-3:** the owner ran `gh workflow enable campaign.yml`; state read as `active`; no new run.
- **Go/no-go:** GO, 17 of 17, read only (registry, leases, watchdog schedule, tagging API, budgets,
  environments). Nothing dispatched.
- **EEF:** attempt 1 package downloaded and verified (kept outside the repository until the C1
  evidence pull request); fixture shared as a zip marked SIMULATED. Editorial backlog 0.8-57 to 0.8-61.
- **Interventions this session (owner):** merges #67, #68, #69; tag; `aws-publish` approval; GitHub CLI
  download authorization; O-3 enable.

## 2026-12-14 — Claude Code (C1 rc.2 cycle 1, recovery, ADR 0015)

- Reconciliation, read only: baseline unchanged since the session close; GO.
- **C1 rc.2 cycle 1** (owner dispatch and `aws-campaign` approval): run 49388094230 failed in `deploy`
  (tag on create denied by `DenyControlTagRewrite`); destroy 45 of 45; audit clean; registry `destroyed` (S-1).
  No retry.
- **Recovery** (owner-authorized): cleanup plan 49390074497, execute 49390468831 → `audited-clean`.
- **ADR 0015** proposed (#70); D-97 approved alternative A. Read-only `iam:SimulateCustomPolicy`: 34 of 34.
- **Evidence:** packages of rc.1 attempt 1 and rc.2 cycle 1 added under `docs/evidence/v0.8.0/campaigns/`
  (redactions listed); `c1-session-close` merged into this records pull request.
- **Interventions (owner):** dispatch, environment approval, two cleanup authorizations, D-97.

## 2026-12-14 — Claude Code (rc.3 implementation, guardrails apply, rc.3 authorization records)

- **rc.3 implementation** merged (#72, X3 `d701c9d`), after #70 (ADR 0015) and #71 (evidence records).
- **Guardrails (D-98):** the plan from X3 showed a fourth change, a code-only update of the watchdog Lambda
  (it packages `lifecycle/`). Stopped; the owner extended D-98 (alternative A, no `-target`). Apply 2 added,
  2 changed, 0 destroyed; post-apply no changes; watchdog `DISABLED`, dry run.
- **Authenticated IAM simulation:** 442 rows, 0 mismatches (re-run once: the output path named a directory).
- **0.8-65:** no regression (`iam:CreateRole` decisions identical before and after rc.3); kept for after C1.
- **Lifecycle** four scenarios on X3 verified; **prepin** may be pinned (18 of 18).
- **Records:** rc.3 authorized at X3, manifests name rc.3, D-98 appended
  ([record](../evidence/v0.8.0/rc3-authorization.md)).
- **Interventions (owner):** three merges, D-98 and its Lambda extension.

## 2026-12-15 — Claude Code (rc.3 tag, publication, digest record; D-98 step 6)

- Tag `v0.8.0-rc.3` on X3 by the owner; `candidate.py --from-tag` admitted for C1-smoke and publication.
- `publish.yml` run 49428521400 (owner approved `aws-publish`): digest `sha256:826aa04d…13e70`; reproducible;
  registry scan Critical 0; Grype blocking 0; SBOM and archive match the record.
- Provenance: DSSE signature, certificate, Rekor entry and three negative controls verified; full
  `gh attestation verify` passed (CLI 2.107.0 downloaded and checksum-checked by the owner); a fourth negative
  control (the candidate commit as source digest) fails as designed.
- Tag-triggered `release`, `k6`, `ducklake-stress`, `equivalence`: not required tests; same as rc.1 and rc.2 (0.8-56).
- `images/digests.json` is the run's record (byte copy); `candidate.py --images` admitted.
  ([record](../evidence/v0.8.0/rc3-publication.md)).

## 2026-12-15 — Claude Code (C1 rc.3 cycle 1 and its recovery)

- **Go/no-go GO**; the owner dispatched C1 rc.3 cycle 1 (run 49437070391) and approved `aws-campaign`.
- **Deploy:** 125 of 130, no tag error (D-1 proven); five state machines denied `states:ValidateStateMachineDefinition`
  (0.8-66). Destroy refused on the RDS-managed secrets (0.8-67); 2 × `db.t4g.small` left running.
- **Recovery (owner's R2 authorization):** #75 merged; plan 49443301857 clean; execute 49443457388 refused by the
  campaign run's lease (0.8-68); scheduled execute 49459007598 residual (sweep did not wait for RDS, 0.8-69); plan
  49506504743 inconsistent (no topic probe); #76 merged; plan 49514695392 clean; execute 49514855560 clean,
  `audited-clean`. No automatic retries; each step owner-authorized.
- **Cost:** about USD 0.25 (estimate; billing pending); C1 balance about USD 2.73.
- **Interventions (owner):** dispatch and approval, R2, two merges, scheduled-dispatch authorization, recovery choice,
  AWS session renewal. ([record](../evidence/v0.8.0/c1-rc3-cycle-1.md)).

## 2026-12-15 — Claude Code (rc.4 preparation, offline)

- **Reconciliation:** `main` `580e423`, recovery R2 confirmed live (registry `audited-clean`, lease released, no
  residual, watchdog `DISABLED`), Budgets USD 0.00 actual (billing delay).
- **Preventive review:** CloudTrail of run 49437070391 and cleanup executes 49459007598 and 49514855560; provider
  6.75.0 source; AWS references. The unexplained destroy exit 1 of 49459007598 was the cleanup role's plan-time
  `states:ValidateStateMachineDefinition` denial.
- **Fixed:** 0.8-66 (deploy and cleanup, `"*"` in the region), 0.8-70 (campaign roles left in the state are residual).
  Backlog: 0.8-69, 0.8-71, 0.8-72.
- **Checks:** matrix 478/0; 8 new mutations detected; module tests 27; unit 889 OK; moto suites 146 OK.
- **Rework:** a prepin fixture and a candidate test assumed the live gates file (frozen at the rc.2 view).
- **Interventions (owner):** AWS session renewal. ([record](../evidence/v0.8.0/rc4-implementation.md)).

## 2026-12-16 — Claude Code (D-99: guardrails, validation, rc.4 records)

- **Guardrails:** applied from X4 `6278f15` (0/3/0, 16 s, post-apply no changes); IAM simulation 447/0.
- **Lifecycle and pre-pin on X4:** 4 scenarios; pre-pin 18/18.
- **0.8-73:** found by the D-99 validation (roles invisible when the state is missing), fixed in #81. The owner moved the pin to X4' `505032b`. X4' plan: no changes. Lifecycle re-run on X4' in parallel.
- **Cost guard:** analysed (no conflict for cycle 1). 0.8-74 blocks cycle 2.
- **Priority recorded:** 0.8-75 (CI/CD optimization first after the next C1 attempt).
- **CI time:** about 20 to 30 min a required run; the X4 → X4' revalidation was the main wait.
- **Interventions (owner):** merges of #80 and #81, D-99 and its extension.

## 2026-12-16 — Claude Code (rc.4 tag, publication, digest record; D-99)

- Tag `v0.8.0-rc.4` on X4' (owner-authorized); `candidate.py --from-tag` admitted for C1-smoke and publication after #83.
- `publish.yml` run 49695437989 (owner approved `aws-publish`): digest `sha256:692a35f9…2c366`; reproducible;
  registry scan Critical 0; Grype blocking 0; SBOM and archive match the record.
- Provenance: DSSE signature, certificate, Rekor entry and three negative controls verified; full
  `gh attestation verify` passed (CLI 2.107.0 downloaded and checksum-checked by the owner); a fourth negative
  control (the candidate commit as source digest) fails as designed.
- Tag-triggered `release`, `k6`, `ducklake-stress`, `equivalence`: not required tests; same as rc.1 to rc.3 (0.8-56).
- `images/digests.json` is the run's record (byte copy); `candidate.py --images` admitted.
  ([record](../evidence/v0.8.0/rc4-publication.md)).
- **Interventions (owner):** `aws-publish` approval, merge of #83, CLI 2.107.0 download.

## 2026-12-16 — Claude Code (C1 rc.4 cycle 1, recovery, CI optimization offline; D-99)

- O-3 and the go/no-go (17 of 17, independent IAM audit) reused valid evidence; GO. The automation account dispatched
  one C1 cycle 1 on the owner's authorization (run 49917263176; `aws-campaign` approved by the owner).
- Deploy 130 of 130; first successful export; smoke failed (0.8-76); destroy refused (0.8-77); EEF 51 of 58.
- Recovery on the owner's authorization after the lease expired: two read-only plans (54 eligible, 0 inconsistencies,
  same digest), cleanup execute 49946278042 `evidence=keep`; lease released; registry `destroyed`; independent
  read-only audit. Evidence bucket retained (0.8-79); its 39 objects byte-identical to the run artifact and the
  owner's copy.
- 0.8-75 phases 1 and 2 prepared offline (owner-only package, not applied); 0.8-78 found and fixed there.
- No retry, no apply, no IAM, ruleset, workflow or environment change. NOT SHOWN EQUIVALENT unchanged.
- **Interventions (owner):** dispatch authorization, `aws-campaign` approval, recovery authorization.

## 2026-12-21 — Claude Code (0.8-75 acceptance record, schedules removed, rc.5 design)

- 0.8-75 acceptance recorded from the runs of 2026-12-16 ([record](../evidence/v0.8.0/ci-075-acceptance.md)).
- 0.8-80: weekly triggers of `images` and `k6` removed (owner's request). 0.8-82: `cryptography` pin restored; the
  conflict and the fix reproduced with pip.
- 0.8-81 recorded from the scheduled `images` run 50834442778. `k6` is red by design (D-65), not a regression.
- rc.5: the read-only task conditions simulated with `bwrap`; 0.8-76 found wider (0.8-83). Design proposed, not implemented.
- No AWS call, apply, tag or publication.
- **Interventions (owner):** request to remove the schedules.

## 2026-12-21 — Claude Code (rc.5 offline implementation; read-only reconciliation)

- #92 ready after the owner pushed `959c0e1`: CI 7 of 7 green on that commit; no `schedule` trigger left.
- Branch `rc5-fixes`: 0.8-76, 0.8-77, 0.8-83 implemented offline, 0.8-84 found and fixed
  ([record](../evidence/v0.8.0/rc5-implementation.md)). Read-only simulation of the task's filesystem.
- Reconciliation: budgets read (free calls). December net USD 0.00 with credits included, so no gross figure. No Cost
  Explorer query.
- No apply, tag, publication or campaign. NOT SHOWN EQUIVALENT unchanged.
- **Interventions (owner):** push of `959c0e1`.
## 2026-12-21 — Claude Code (billing reconciliation, read only)
- The owner read the Billing console: gross USD 1.36, credits 1.36, net 0.00, month open.
- Read-only checks (free calls): KMS 0.88 is Identity Center's multi-Region key (account, not project); RDS 10.478
  instance-hours match rc.3 and rc.4 (11.1 expected); NAT 1 h is the F-12 validation; no other hourly resource left.
- C1 scenarios for caps 3.00 and 4.00 on three spend bases; EEF cost entries; backlog 0.8-85
  ([record](../evidence/v0.8.0/billing-2026-12-21.md)).
- No new paid query, no change to resources or budgets.
- **Interventions (owner):** Billing console reading.
- Owner's review (D-100): USD 2.48 is the two-lifecycle C1 projection, not one cycle; margins recomputed. 0.41 billed
  beside 0.52 booked (guardrails keep 0.52). KMS key kept as an account cost (0.8-85 closed). Cap 4.00 prepared, not
  applied. 0.8-81: no exception; Debian has no fixed perl in any release.
- Dependabot: AWS SDK pins grouped; the duplicate tools/security entry removed (#94/#98, #95 to #97).

## 2026-12-21 — Claude Code (authorization package 0.8-77 and 0.8-79, offline)

- #99, #100, #101 merged; Dependabot: #98 closed (duplicate), #93 and #95 to #97 superseded by #101 (boto3 line fixed
  in the hashed requirements). `images` on `main` fails only on 0.8-81 (perl), as expected; no exception (D-100).
- [Package](../evidence/v0.8.0/cleanup-079-authorization.md): cleanup role plan and apply (expected 0/1/0),
  authenticated simulation, `delete-verified` of the retained bucket, independent audit, registry. Estimated under
  USD 0.01. Timing: the bucket's lifecycle expires its objects from 2026-12-24 00:00 UTC.
- No AWS operation. NOT SHOWN EQUIVALENT unchanged.

## 2026-12-21 — Claude Code (D-101 executed: 0.8-77 and 0.8-79)

- Guardrails apply 0/1/0 (cleanup `EvidenceVersionReads`), post-apply `No changes`, watchdog `DISABLED`.
- IAM simulation 454 rows, 0 mismatches; targeted checks on the real bucket as expected.
- `cleanup.yml` 50923325171 (plan) and 50923599757 (execute): evidence verified, bucket deleted, verdict `clean`,
  registry `audited-clean`. The independent audit agrees.
- Rework: a throttled parallel simulation; one sequential run lost to a wrong `--out`.
- **Interventions (owner):** authorization D-101.
([results](../evidence/v0.8.0/cleanup-079-results.md))

## 2026-12-21 — Claude Code (D-102: rc.4 retirement and the C1 allocation, records)

- `release-gates.json`: rc.4 `retired`, USD 0.25 recorded (booked estimate). The USD 0.41 billed gross for rc.3 and rc.4
  together goes to the new `cost/campaign-ledger.json`, not split.
- `cost/cost-model.json`: C1 USD 4 (C2 12 → 11). Total 50 and reserve 15 unchanged. 2.48 covers both C1 lifecycles.
- Effective with the owner's merge. No AWS operation.

## 2026-12-21 — Claude Code (0.8-74 offline, simulation fixes, rc.5 contract review)

- 0.8-74 (D-102): cumulative financial control of the second execution; 8 tests, 5 mutations detected; integrity 0 problems.
- 0.8-87: `iam_simulate.py` checks `--out` first and retries throttling; 3 tests.
- [rc.5 contract review](../evidence/v0.8.0/rc5-contract-review.md): evidence reused (inputs unchanged since `14a4c0d`);
  gap R-1 (dbt under a read-only root); finding 0.8-86 (in-run guard not cumulative).
- No AWS operation. NOT SHOWN EQUIVALENT unchanged.

## 2026-12-22 — Claude Code (0.8-86, R-1, 0.8-81 removal, rc.5 package)

- 0.8-86: run budget shared with 0.8-74, preflight → deploy → registry → in-run guard; 13 tests, 8 mutations detected.
- [R-1](../evidence/v0.8.0/r1-readonly-dbt.md): the C1 workload under the ECS contract locally, 10 of 10 steps; found
  and fixed 0.8-89 (DSN quoting), which would have failed C1's lakehouse refresh.
- [0.8-81](../evidence/v0.8.0/perl-0.8-81-resolution.md): no Debian fix; proposed removal of the perl packages, scan
  passes on all four images, no waiver.
- [rc.5 authorization package](../evidence/v0.8.0/rc5-authorization-package.md), a proposal. No AWS operation.
  NOT SHOWN EQUIVALENT unchanged.

## 2026-12-22 — Claude Code (C1 rc.5 execution 1)

- One authorized dispatch (run 51160080592): deploy 130/130, `seed` and `pbm` passed, `synthea` failed (0.8-24). Destroy
  130/130, audit clean, lease released. Estimate about USD 0.16. NOT SHOWN EQUIVALENT unchanged.

## 2026-12-22 — Claude Code (0.8-90, mutation runner)

- The red `mutations (2/2)` on `main` after #108 was the runner, not a safeguard: stale bytecode between two mutants of
  the same size in one reused copy. Fixed with a regression test.
- No AWS change.

## 2026-12-22 — Claude Code (0.8-24, preventive review of C1, new R-1)

- 0.8-24: locked inputs fetched and checked before the lease, uploaded after the apply, checked on S3 before the first task and
  again in the task; `PDR_INPUTS` in the task definitions. No IAM or workflow change.
- The [review](../evidence/v0.8.0/c1-contract-review.md) found a second blocker (0.8-91, provider keys over the secret size
  limit, fixed), a collector gap (0.8-92, fixed) and a question (0.8-93, `wal2json` on RDS 16.15 and later),
  answered by two authorized read-only RDS queries: the default version is 16.13, not affected.
- `tools/contract/`: the static requirements check and R-1 from the rendered contract; passed as a simulation, 11 tasks.
- [Validation evolution](../evidence/v0.8.0/c1-validation-evolution.md) for the articles. No AWS resource created or changed.

## 2026-12-22 — Claude Code (rc.6 execution 1, 0.8-95)

- Published rc.6 and ran C1 once (D-106): inputs and `prepare` passed; the boundary refused `states:ListExecutions`. Teardown and
  audits clean.
- Fixed the boundary and the check that missed it; the read-only plan and the AWS policy simulator agree. Not applied.

## 2026-12-22 — Claude Code (rc.7 execution 1)

- D-108: boundary applied (1 changed), every campaign role checked with its boundary by the AWS simulator, rc.7 tagged and published.
- C1-smoke run once: functional success, teardown and audits clean ([record](../evidence/v0.8.0/c1-rc7-execution-1.md)).

## 2026-12-23 — Claude Code (derived EEF reports, 0.8-57 to 0.8-61 and 0.8-96, offline)

- New generator `tools/eef_report`: seven real attempts and the fixture, SVG, CSV, HTML and derived contract documents. Originals verified
  against their checksums and not modified; the kit not changed (proposals in 0.8-97).
- Recovered for rc.7 from the preserved logs: generator settings, dbt version, FHIR resources by type, resources created and removed.
- Collector: release label from the verified tag; a separate, fail-open read of the workload's facts. Tested offline only.
- No AWS operation. USD 0.00.
- Owner's review the same day (direction approved, eight points): dbt tests apart from models and seeds; memory in MiB and as process RSS;
  elapsed time never as effort; sample sizes in the CI comparison; rc.4 as a workload that started and failed; Terraform resources, AWS
  objects and exercised components counted apart; API and dashboard shown as not provisioned; `verify` compares every format. Generator 1.1.0.
- Owner's second review: approved, no further editorial change (94, then 98 of 100; the owner verified the 57 checksums and the 34 manifest files).
  Decisions: generator 1.1.0 consolidated; served backlog items closed with their gaps explicit; package r2 kept as the editorial reference of rc.7;
  reference for the future standard of the three clouds, other repositories unchanged; merge by the owner. NOT SHOWN EQUIVALENT unchanged.

## 2026-12-23 — Claude Code (upstream v3.10.0 adoption, D-110, offline)

- Start 09:26 (Brasília); first push 09:35. Pin, patch 0001, steps, harness, regression, images; differences and results in
  [document 18](../18-upstream-v3.10.0-impact.md#7-implementation-log-and-differences-d-110).
- Rework, all recorded: matrices attempt 1 stopped on a DNS failure of the FHIR package registry; attempt 2 showed the adapted side refused by our
  own guard (0.8-98), so both matrices were cancelled, corrected and started again; one push was refused because it changed a workflow file.
- 0.8-09 triaged from the archived artifacts: a public terminology server could not be reached.
- Second round, after the owner's review: the exception for the emulator tightened (20 of 20 weakening changes caught by its tests); the paired C1 run keeps partial evidence;
  an exact rule for `rules_version` after a failed regression; C2 design revised in #122.
- Equivalence at `69320d8` failed in 2 of 6 cases ([record](../evidence/v0.8.0/equivalence-51335162343.md)). Artifacts, job logs, times and checksums preserved outside
  the repository. The snapshot now keeps sanitized validator, gateway and FHIR server logs (0.8-99).
- Two more matrices, at `d1363e8` and `89660c4`, each failed in one other case, with causes shown (generator input; order of equal messages). The export race was reproduced
  offline with upstream's own functions. Rework: the diagnostic sanitizer missed passwords and was corrected before any matrix used it.
- No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (targeted tests and the 0.8-100 study, D-111, offline)

- `tools/targeted`: the interrupted-export test, the CARIN repetitions and the canonical form of the study; the manual workflow is a patch for the owner. Nothing dispatched.
- The export driver was run against upstream's real gateway, authorization server and job store, with a stand-in FHIR server: 0, 2 and 0 files left at the three points.
- Study ([record](../evidence/v0.8.0/targeted-tests-d111.md)): one generator thread gave the same data in 11 of 11 runs; three proposals wait for the owner.
- Rework: the first generator runs filled the machine's temporary disk (one run discarded, one stopped and repeated), and used the local time zone, which changes the data; repeated
  in UTC. The CARIN test was first prepared without the running servers of the case that failed; corrected before delivery.
- No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (targeted tests run once, method 2 of the matrix, D-112)

- Runs 51371001007 (export) and 51371032093 (CARIN) at `c79b1cd`, one dispatch each, no retry. Leftover files reproduced on the real FHIR server, with and without our proxy;
  the CARIN failure did not come back in 27 repetitions.
- M1 to M3 implemented as method 2, versioned; the 18 recorded verdicts recalculated by the new program are unchanged. The workflow change is a patch for the owner.
- No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (consolidated validation at 776a493, D-112)

- One dispatch each, no retry: equivalence with method 2, run 51392927533, 6 of 6 EQUIVALENT; regression, run 51392932321, failed with 0 regressions and 1 pending item.
- `images` with `c1_contract=true` not dispatched: its condition is not met. No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (regression method 2, D-113)

- Parquet sizes: same content, another order of the rows; rewritten in one order, the same bytes. Limited to the exported gold relations.
- Five judging controls per side, rule and tests implemented; calibrated on 55 preserved runs. The four preserved reports are computed again without a difference, under method 1.
- Found: v3.10.0 needs about 20% more memory in `dbt build`, which method 1 had accepted (0.8-101).
- Complete tables of the D-111 tests added. The workflow change is a patch for the owner. Nothing dispatched. No AWS operation. USD 0.00.
- Effort: only the times of the assistant's steps are kept; hours worked were not measured.

## 2026-12-23 — Claude Code (D-114, and the review of regression method 2)

- The higher memory of dbt in v3.10.0 is registered as a limit per operation and side, with the operational limits of all 14 runs checked. Tested offline.
- Edge cases confirmed; one changed: a difference of one rounding unit is never more than inconclusive.
- Nothing dispatched. No AWS operation, no infrastructure change. USD 0.00.

## 2026-12-23 — Claude Code (regression with method 2, run once)

- Run 51410989139 at `947f6bf`: passed; the higher memory of dbt accepted under D-114 (largest ratio 1.418 of 1.5). 81 job minutes.
- `images` with `c1_contract=true` waits for the owner's go. No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (C1 twice in local containers, D-115)

- Run 51414317898 at `af30e64`, one dispatch: passed; 402 dbt nodes and 609,078 FHIR resources equal in both runs and to rc.7; 525 to 528 macros explained. 19 job minutes.
- Baseline proposed, not approved. Three tests that assumed no approved baseline fixed. Backlog 0.8-103 (sanitizer and escaped JSON).
- No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (C1 baseline approved, sanitizer corrected, D-116)

- `tools/contract/c1-expected.json`: 534 exact values, bound to upstream and inputs; negative tests for each value.
- 0.8-103 corrected: invalid JSON, and values that could stay unmasked after an escape. Derived evidence with `tools/contract/derive_evidence.py`; originals unchanged. Backlog 0.8-104.
- No matrix, regression or C1 run repeated. No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (publication barrier, D-117)

- Published records with AWS resource identifiers removed after their private copies were verified. Other artifacts, job logs, history, pull requests and releases reviewed, read only: no credential.
- `tools/security/publication.py`: private directory, sanitized copy, independent check, then publication; the controller and `sanitize.py` use it. No workflow change. ADR 0016.
- Backlog 0.8-105; it and 0.8-104 block rc.8. No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (AWS run against the approved baseline, 0.8-104)

- Found: the campaign kept no result per dbt node, no warnings and no coverage; they were lost with the logs. The smoke stage now records them, from an allowlist.
- `tools/contract/compare_aws.py`: equal, different or inconclusive; the approved file is never written. rc.7's evidence: 402 nodes read, refused only for upstream v3.9.0 and its 525 macros.
- D-117: review of the public material complete. No AWS operation. USD 0.00.

## 2026-12-23 — Claude Code (rc.8 authorization package, D-118, offline)

- Reference commit 17f49f6, seven checks green. The three validations of v3.10.0 still hold: nothing in the pin, patches, adapters, images, infrastructure or inputs changed after them.
- Found: `botocore` is not pinned in the pipeline image (0.8-106); the gate of execution 2 does not check the baseline comparison or the RDS version, so these are manual steps; two runs at the limits of their jobs would not fit the balance, so a 2 h limit on execution 1 is proposed.
- Tried on rc.7's records after the publication barrier: the gate of execution 2 accepts them, and refuses them without the audit.
- No AWS operation, tag, image publication or IAM change. USD 0.00.

## 2026-12-23 — Claude Code (review of the rc.8 package, D-119, offline)

- The 33 fixable High findings are 12 CVEs: none known to be exploited; the affected OpenSSL functions are used only by the `openssl` command, which C1 does not call.
- `botocore` 1.45.7 to 1.45.8: files, dependencies and 13 captured requests compared; 58 tests pass with each. A constraints file, tried on a local copy, gives the validated package list. Not applied: the owner decides.
- Package: 12 conditions for execution 2, one consolidated authorization, times, presence, safe stops. Backlog 0.8-106 updated, 0.8-107 and 0.8-108 added.
- One local image built, none published. No AWS query or operation, tag, IAM, Terraform or workflow change. USD 0.00.

## 2026-12-23 — Claude Code (rc.8 preparation closed, D-120, offline)

- `images/pipeline/constraints.txt`: 72 validated versions; the build refuses a missing, extra or different package (three failing builds as proof). New test in `tests/test_images.py`.
- `images` run 51446123978, dispatched once at 7f13745, both architectures: 191 packages equal to the validated ones, 54 checks, no Critical, no new High. amd64 image reproducible, also between GitHub and a local clean checkout.
- Formal, temporary acceptance of the 12 CVEs. Equivalence, regression and the double local run not repeated. No AWS query or operation, tag, publication, IAM, Terraform or workflow change. USD 0.00.

## 2026-12-23 — Claude Code (day closed)

- #125 merged by the owner. `main` d4efbfe: `ci` run 51450388076 and `images` run 51450388256 green; same content as the approved head. No open pull request, no run in progress.
- C1 booked USD 1.02 of 4.00, balance 2.98; rc.5 to rc.7 not reconciled. AWS cost of the day: USD 0.00.

## 2026-12-24 — Claude Code (preliminary bill of rc.5 to rc.7, offline)

- The owner's reading at 06:46 Brasília time, before the planned 48 hours: USD 0.15 more than on 21 December for the four services, against 0.50 booked. Not split between the candidates. C1 booked 1.02 and the rc.8 cap of 2.98 unchanged.
- Fargate (−3 %) and Step Functions (36 transitions) agree with the evidence. RDS hours, 1.552 against about 2.3 expected, stay an open divergence. S3 requests cannot be checked.
- Found: `cost/campaign-ledger.json` cannot change between X8 and the end of rc.8 (`tools/release/candidate.py`). The entry is prepared in the [record](../evidence/v0.8.0/billing-2026-12-24.md).
- Branch `rc8-close-2026-12-23`, for the authorization records pull request; none opened. No AWS operation, tag, publication or campaign. USD 0.00.

## 2026-12-24 — Claude Code (work brought forward for rc.8 and C2, offline)

- Lifecycle runs 51561641544, 51561646042, 51561650409 and 51561655263 on X8, once each: `verify` passed in all. `prepin.py`: may be pinned. Copies with checksums kept outside the repository.
- Authorization records rehearsed in a throwaway clone; refused only for the missing approval. Draft kept outside the repository.
- 0.8-101: upstream's public scale runs show that the 20 % memory increase does not carry over to 30x (10.2 to 10.5 GB), and that v3.10.0 is about 22 % slower there. The C2 budget is tighter than designed.
- 0.8-09: recording and replaying the terminology answers works on one synthetic resource; the validator's own cache and a local server do not.
- Only documents changed. No AWS operation, tag, publication, code, IAM, Terraform or workflow change. USD 0.00.

## 2026-12-24 — Claude Code (D-121: C2 planning and FHIR study, offline)

- 24 public upstream runs per factor read, none started. Memory at 10x and 30x unchanged by v3.10.0; 4 of 22 earlier runs already passed 10.5 GB, which corrects this morning's reading. Processor model explains most of the time variation (18 % against 2 %).
- The FHIR reference test (18 to 112 s at 30x): mostly more coverage, possibly less efficient, not a functional regression.
- C2 budget with two and three repetitions at 30x, 1x control in both; savings and three free measurements proposed.
- 0.8-09: study of record and replay; licences are the main open question.
- Only documents changed. No AWS operation, tag, publication, workload, code, IAM, Terraform or workflow change. USD 0.00.
- Owner's closing decisions recorded in section 6 of the C2 plan, as a complement to D-121; D-122 stays reserved for the operational authorization of rc.8. Day closed.

## 2026-12-24 — Claude Code (D-122 to D-124, offline; recorded in main on 2026-12-30)

- A preventive review compared the security findings of the other cloud's project with this one. Two gaps in what the checks cover were confirmed; the preparation of rc.8 was suspended and rc.8 retired without a tag.
- D-122 not granted. Policy approved (D-124). The correction moved to the original project. Only documents changed; no AWS or GCP operation, CI, tag or publication. USD 0.00.

## 2026-12-30 — Claude Code (analysis of the resumption, then D-125, pull request 1)

- Morning: read-only analysis of gaps, compatibility and recovery, kept outside the repository (11.2 minutes of assisted work, by the clock).
- Pull request 1, branch `rc8-retirement-records` from `d4efbfe`: `release-gates.json` (rc.8 `retired`), ledger (rc.8 at 0; rc.5 to rc.7 billed USD 0.15, provisional), D-121 to D-125, backlog 0.8-109 to 0.8-114, the records of 2026-12-24
  that were already on GitHub in `rc8-close-2026-12-23`, brought as files.
- New test: rc.8 is refused for a campaign and for publication, also with a forged approval row, tag and commit.
- No AWS, GCP or Azure operation, tag, publication or candidate. USD 0.00.

## 2026-12-30 — Claude Code (D-125, pull request 3: recovery and isolation, offline)

- Branch `s3-recovery-d125`, on top of pull request 1. [Document 30](../30-object-storage-recovery.md). A COMMIT whose answer is lost was reproduced on the object-storage path: `count(*)` still answers, and upstream's change capture goes on without the lost changes.
- Every writing step is checked against the catalog before and after; the change capture stops and asks for a new initial load; the dbt lock's connection is watched; no container keeps a Linux capability.
- Validator of the frozen Synthea dataset; two modes kept apart; not adopted. Comparison tools read whole results (DuckDB 2).
- All simulated: moto, local PostgreSQL and Docker. Not run: S3, Fargate, the image build, the C1 workload with the new isolation. No AWS, GCP or Azure operation. USD 0.00.

## 2026-12-30 — Claude Code (D-125, pull request 2: security gate, offline)

- Branch `security-gate-d125`, on top of pull request 1. [Document 29](../29-security-gate.md): inventory of what is inside the files, KEV over all of it, fail closed on Unknown and on empty answers, exceptions checked by a program, provenance verified before the release tag and before a campaign, x86-64 only in operation, the Synthea JAR disabled in campaigns.
- Planted defects: 33 tests of the gate, 5 of the provenance, 21 new mutations, all detected. Two suites had tests that never ran; corrected.
- The gate refuses the current baseline (PyArrow and DuckDB, CVE-2026-111497, in KEV). The active `publish.yml` was removed: its template changed.
- Not run here: the image build (no `buildx` on this machine) and a real attestation. No AWS, GCP or Azure operation, tag or publication. USD 0.00.

## 2026-12-30 — Claude Code (D-126, in pull request 2: merging and operating are two decisions)

- [ADR 0017](../adr/0017-integration-and-operation-gates.md), document 29 sections 9 and 10. `security` compares a pull request with `main`, by occurrence; `operational-security` is the full gate, required by `gate.py` and `candidate.py` on the exact commit, whatever they list.
- Gaps found and closed: a green `security` would have counted for candidates and releases; `publish.yml` asked a final version only for its tag; `images/pipeline/constraints.txt` and one other file were never scanned; the list of scanned files was chosen by the pull request.
- Run for real: `images` on the branch (both architectures build and pass the smoke test; the gate refuses them, as expected); the attestation of rc.7, verified with another program. Our own verifier on a real image: **still pending, and required before the next publication**.
- 28 tests of the comparison, 5 of the release gate, 26 mutations. No AWS, GCP or Azure operation, tag, publication, ruleset change or administrative merge. USD 0.00.

## 2026-12-30 — Claude Code (D-127: validation before the owner's review)

- First run of the new `security` in CI, on `d03b240`: REVIEW REQUIRED, for the five expected reasons. `checks` failed: an old test looked for a file name in `ci.yml`, where the list no longer exists. The whole suite had not been run locally; now it was.
- Two ways around the gate, found by trying them, and closed: a scanner configuration brought by the change hid every finding (with the real scanners: 1 to 0 and 28 to 0), and a script of the change ran before the judge. No rule was relaxed.
- Consolidated baseline for the review, with the comparison of the branch's images and `main`'s.
- No AWS, GCP or Azure operation, tag, publication or ruleset change. USD 0.00.
- A third way around, found while checking the origin of the judge's tools for the owner: `python3 -m venv` in the trusted `install.sh` imports from the current folder, the pull request's checkout. Reproduced (the planted code ran), corrected with `-I` and by leaving that folder.
- Two regressions of this same change, hidden behind the red of `k6` that was already known: Grype refused the empty configuration (its name had no extension), and Python 3.12 refused the paths after the options. Both failed closed. Corrected and run with the real scanners.
- `mutations` failed in CI: the manifest's comparison (0.8-110) also refuses a tag, so the older mutation `digests-tag-accepted` was no longer told apart. The test now asks for the message of its own rule; the control and the mutation are unchanged.
