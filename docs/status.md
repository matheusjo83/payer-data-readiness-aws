# Project status

Last updated: 2026-12-30.

## Now

- **Released:** v0.1.0 to v0.7.0. v0.8.0 is not released.
- **C1-smoke passed in AWS on 2026-12-22**, on the seventh candidate, v0.8.0-rc.7: 11 tasks, dbt 319 of 325 tests passed, 6 warned, 0 failed, 58 of
  58 required indicators, everything removed ([record](evidence/v0.8.0/c1-rc7-execution-1.md), D-109). The first six stopped, each with a
  recorded cause ([seven attempts](evidence/v0.8.0/c1-seven-attempts.md)).
- **Cost:** C1 booked USD 1.02 of USD 4.00 (estimates). Billed so far: USD 0.41 for rc.3 and rc.4, provisional; rc.5 to rc.7 together
  USD 0.15, [preliminary](evidence/v0.8.0/billing-2026-12-24.md). The booked figure and the USD 2.98 balance stay.
- **AWS:** nothing deployed by a campaign, no work in progress. rc.7 is consumed: another run needs a new candidate.
- **Reports:** the [derived EEF reports](evidence/v0.8.0/eef-editorial/README.md) of the seven attempts, approved by the owner on 2026-12-23.
- **Limitation (0.8-09, D-121):** the FHIR validation depends on a public terminology server. When it is unavailable the result is inconclusive, never an approval; no claim of equivalence that
  depends on it can be made. C2 does not run it.
- **Not shown:** equivalence on AWS (NOT SHOWN EQUIVALENT), repetition, scale, incremental CDC, the API, the dashboard, the SMART flows.
- **Upstream v3.10.0** adopted offline, merged in #121: matrix 6 of 6, regression passed with one accepted change, C1 twice in local containers, C1 baseline approved (D-116) ([results](18-upstream-v3.10.0-impact.md#7-implementation-log-and-differences-d-110), D-110). v3.9.0 and
  rc.7 stay as the historical baseline.
- **rc.8 retired without a tag** (D-124, [record](evidence/v0.8.0/rc8-retirement.md)): a later review of what the security checks cover, not a functional failure. Never authorized, published or executed.
  Its functional validation of v3.10.0 stays valid.
- **Security limitation:** up to rc.8, "no Critical finding" meant only what the package scanner sees. Libraries compiled into other packages and programs used as inputs were not examined. This applies to rc.7 too;
  its functional evidence is not affected.
- **Next (D-125):** three pull requests that do not depend on the original project's next release: these records; the security gate and CI; recovery on object storage and isolation. No new candidate before that
  release is final. No AWS operation; watchdog and schedules disabled.
- **Needs a separate approval:** the C1 repetition, C2, C3, C4, release v0.8.0.

The history below is kept as written at each date.

## Where the project stands

- **AWS v0.1.0 (architecture and FinOps foundation): released 2026-12-07.** Nothing deployed;
  no AWS account call made; upstream not modified. Authorized AWS spend through v0.7.0: USD 0.00.
- **Approved:** architecture **B**, the serverless hybrid (ECS Fargate, RDS PostgreSQL 16, S3,
  Step Functions), ADR 0001 accepted (D-08 in [05-approvals.md](05-approvals.md)).
- **Approved 2026-12-07 as recommended (D-09 to D-19):** ADRs 0002–0008 accepted; dedicated AWS
  account; db.m7g.large for the benchmark; S3 data path; networking without NAT; SSE-S3;
  gross-USD authorization amounts (billing currency and taxes confirmed before v0.8.0); quality
  history stays in GitHub; public repository under MIT, subject to the evidence publication policy;
  GitHub repository under the upstream owner with GitHub-hosted runners. The public repository
  was created on 2026-12-07 on the owner's instruction: https://github.com/matheusjo83/payer-data-readiness-aws.
- **No open decisions for v0.1.0.** Later decisions L-01 to L-05 are needed from v0.7.0.
- **Done:** 0.1-05, what-if overrides in the cost simulator (`--set`), with unit tests in `tests/`;
  0.1-11, repository checks and CI (`tools/checks/check_repo.py`, `.github/workflows/ci.yml`),
  green on `main` ([first run](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/47940378708)); MIT `LICENSE` (D-17).
- **v0.1.0 released 2026-12-07** ([release notes](releases/v0.1.0.md), tag `v0.1.0`).
- **AWS v0.2.0 (Infrastructure as Code) released 2026-12-07** ([release notes](releases/v0.2.0.md),
  tag `v0.2.0`): two roots, 14 modules, five deployment profiles mapped to the cost model, all
  validated offline only (mocked providers). Design in [10-iac-design.md](10-iac-design.md),
  D-20 to D-25, ADR 0009. Open follow-ups: narrow the deploy role from CloudTrail after the smoke
  test; check whether AWS Budgets and SNS add cost before deploying the guardrails.
- **AWS v0.6.0 (upstream v3.7.0 integration) released 2026-12-09** ([release notes](releases/v0.6.0.md),
  tag `v0.6.0`, D-67), local and free CI only, AWS spend USD 0.00; C3 blocked. Pin v3.7.0
  `d2769990` (D-64); A-47 to A-53 decided (D-64, D-65); the A-52 outage proxy in the test profile
  only (D-66). Equivalence run 48182766686: **EQUIVALENT** on all four (ci and scale, x86_64 and
  arm64); regression v3.6.0 to v3.7.0 on the final commit (run 48193710766): **no regression**.
  Findings in [§9 of the assessment](14-upstream-v3.7.0-impact.md#9-implementation-log-v060-d-64).
  Still open: the RDS IAM permissions for the smoke test (protected scope); the k6 C3 gate until a
  validated digest with the fixed zlib.
- **AWS v0.7.0 (upstream v3.9.0) released 2026-12-10** (D-71), local and free CI
  only, AWS spend USD 0.00. Pin v3.9.0 `7920c4d`, v0.6.0 on v3.7.0 the comparison
  reference; patch 0002 rebuilt with upstream's 100 retries; HAPI's databases on the catalog
  stand-in over verified TLS (persistence across a restart shown locally); the shim maps the API
  checks' calls; `smart_auth` and `access_audit` checked functionally; the SMART client keys on
  AWS implemented as decided (Secrets Manager, an init container per key family, one execution
  role per key set: [15 §10](15-upstream-v3.9.0-impact.md#10-the-smart-client-keys-on-aws-a-58-d-68-d-69)).
  Log and CI results in [15 §9](15-upstream-v3.9.0-impact.md#9-implementation-log-v070-local-d-68).
  Under D-70, [equivalence at `5faaa85`](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48669477693)
  passed both matched CDC and both scale cases, with both unseeded functional cases passing.
  [Regression](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48676530821)
  and [security CI](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48676537066)
  also passed at `5faaa85`. A-49 and local A-62 validation are complete. The
  [release gate](evidence/v0.7.0/release-gate-v0.7.0.txt) passed with D-71 approval.
  See the [release notes](releases/v0.7.0.md) and [execution plan](16-execution-plan.md).
  C1 now has separate owner authorization (D-72). Its
  [preflight](evidence/v0.8.0/c1-preflight.md) verified AWS authentication and
  the local inputs and estimate. Deployment is blocked on the live lifecycle
  controller and protected OIDC prerequisites.
- **Upstream v3.10.0 (Phase 12, FHIR referential integrity) assessed (2026-12-11), read-only.**
  D-74 approved (2026-12-11): C1 stays on v3.9.0, and v3.10.0 is adopted after C1 and before C2. Patch `0001` must be
  rebuilt; v3.10.0 does not address 0.8-09 ([18-upstream-v3.10.0-impact.md](18-upstream-v3.10.0-impact.md)).
- **D-73 accepted (2026-12-11).** GitHub OIDC trust per environment and workflow. One IAM role per
  responsibility (deploy, remove-only cleanup, run, audit, publish) with shared guardrail Deny
  statements. A campaign boundary confined to campaign resources. An isolated authentication
  check (`aws-oidc-check.yml`, the only D-25 exception, retired after V-1 under 0.8-03). The import plan for the hand-made OIDC
  provider. Capped Cost Explorer access. Details: [17-oidc-iam-roles.md](17-oidc-iam-roles.md).
  - On `main` since PR #1 (`dbfc777`). `main` is protected by ruleset `protect-main`.
  - V-1 passed in the authorized check, run 48700735970: IAM evaluates `job_workflow_ref`
    ([evidence](evidence/v0.8.0/v1-oidc-check.md)).
  - Guardrails root applied (2026-12-11, 0.8-02) at `46197cc` under D-75: 1 imported (the OIDC
    provider), 29 added, 1 changed (provider tags), 0 destroyed. The watchdog has no reserved
    concurrency (account Lambda quota 10; restore under 0.8-11). State migrated to the created
    bucket ([evidence](evidence/v0.8.0/guardrails-apply.md)). The guardrail stack runs at about
    USD 0.05 a month (estimate).
  - 0.8-03 done (2026-12-11): secret removed by the owner; `aws-oidc-check.yml` and its exception
    removed (PR #6, `50d3166`); role deleted by the owner. CloudTrail shows one assumption, by
    run 48700735970, and none after it; the OIDC provider is unchanged ([evidence](evidence/v0.8.0/temporary-role-retirement.md)).
  - Environments and role secrets (2026-12-11): the owner created `aws-campaign-cleanup`,
    `aws-campaign-run` and `aws-audit` and added the four role secrets; validated read-only
    through the GitHub API, no divergence ([evidence](evidence/v0.8.0/github-environments.md)).
    The secrets are dormant: no workflow on `main` uses them yet.
  - `cleanup.yml` (0.8-04): **implemented offline (PR #11 merged at `11c345a`; the review
    fixes and the mutation runner in PR #12, 2026-12-11)**: the lease (A-71), the
    plan, execute and verify stages, the not-runnable template, 28 lease and cleanup mutations
    all detected, and the `interrupted` lifecycle scenario. Proven by unit tests, moto and
    static checks only; nothing run on AWS ([document 19, section 12](19-cleanup-workflow-design.md)).
    Gap G-c confirmed: S3 bucket tag conditions are not evaluated without bucket ABAC, so bucket
    protection is by name and by the code's cross-check. Design history: approved with
    refinements (D-76); A-70 and A-71 approved with conditions (D-77). Two findings on the applied roles:
    - G1: the cleanup role's EC2 removals are not scoped by tag;
    - G2: tag removal and post-creation EC2 tagging.

    Both are to be corrected offline, then applied under separate authorization. The watchdog is
    still disabled and in dry-run, and takes no lease yet. Its lease integration and act-mode
    criteria are proposed in [document 21](21-watchdog-lease-integration.md) (A-72 to A-76,
    backlog 0.8-13), with two IAM changes for approval (W1 narrowing, W2 Step Functions reads).
  - G1, G2, A-70 and A-71 (D-77): the IAM change is implemented offline on its own branch
    (backlog 0.8-12, [evidence](evidence/v0.8.0/iam-g1-g2-offline.md)). Results:
    - 20 IAM tests;
    - 16 of 16 mutations detected;
    - `check.sh` clean, with no Checkov waiver.

    Not applied. Finding F1: `ecs:DeregisterTaskDefinition` has no resource type, so the former
    scope could never authorize a destroy.
  - Guardrails plan (D-78, 2026-12-11, [evidence](evidence/v0.8.0/guardrails-plan-g1g2.md)):
    - `6 to add, 6 to change, 0 to destroy`; no replacement; the OIDC provider and the
      permanent resources unchanged; the eight shared denies moved unchanged.
    - The review found that the cleanup role lost three reads a destroy refresh needs. Fixed
      with a guard and mutation 17; the apply must include the fix.
    - Apply not authorized. PR #10 (the fix) merged at `1b8d7c1`.
    - Validation levels for each permission: [document 20](20-iam-validation-matrix.md).
  - D-79 (2026-12-11): A-72 to A-76 approved with conditions (document 21, section 16).
    D-80: offline work in parallel (`campaign.py`, the watchdog integration with W1 and W2, a
    break-glass wrapper), one new guardrails plan and IAM simulation M-pre. Nothing applied.
  - Review of 2026-12-11 after PR #12 ([record](evidence/v0.8.0/next-steps-review.md)):
    - the D-78 guardrails plan was stale for the watchdog package. The new plan from `6334336`
      (D-80) gives 6 to add, 7 to change, 0 to destroy, and M-pre ran 74 scenarios
      ([evidence](evidence/v0.8.0/guardrails-plan-main-6334336.md)). No apply;
    - level M, A and C protocols are prepared, none run;
    - the critical path to C1 is listed. The largest open item is `campaign.py` with the
      campaign side of the lease, now a mandatory C1 gate (document 19, section 8, gate 7);
    - the environment `aws-preflight` used by `campaign.yml` does not exist yet.
  - Offline work of D-80 (2026-12-11), all without AWS calls:
    - merged: the review (#13), the Docker-absent shim test (#14), the campaign controller
      `campaign.py` with the campaign side of the lease (#15, [document 22](22-campaign-controller.md));
    - open: the watchdog lease integration with W1 and W2 in Terraform source (#16); the
      break-glass wrapper (#17). Both change the watchdog package, so they make the
      `6334336` plan stale;
    - proposals: image delivery A-81 ([proposal](evidence/v0.8.0/image-registry-proposal.md)),
      `aws-preflight` setup ([instructions](evidence/v0.8.0/aws-preflight-setup.md)), C1 cost
      reassessment ([estimate](evidence/v0.8.0/c1-cost-reassessment.md): two lifecycles fit
      USD 3; a retry does not), updated critical path
      ([section 5](evidence/v0.8.0/next-steps-review.md));
    - open decisions A-77 to A-81 ([05-approvals.md](05-approvals.md)).
  - New guardrails plan from `0b7ca07` (2026-12-12, after the consolidation merges;
    [evidence](evidence/v0.8.0/guardrails-plan-main-0b7ca07.md)): 8 to add, 8 to change,
    0 to destroy; M-pre 95 scenarios, 94 as expected, finding F-12 (the default-VPC deny and
    `DeleteNatGateway`/`DeleteVpcEndpoints`) for the owner. The `6334336` plan is obsolete. No apply.
  - F-12 decided (D-82, 2026-12-12): option 2, implemented offline (six tag denies in
    `pdr-github-network-guardrails` and the watchdog's policy; fail-closed code checks of the VPC
    and name; [record](evidence/v0.8.0/f12-nat-endpoint-protection.md)). Next, after the owner's
    merge: a new plan and M-pre, then the apply proposal. The `0b7ca07` plan becomes obsolete.
  - Plan from `e5183ae` (F-12 merged, 2026-12-12): 14 to add, 8 to change, 0 to destroy; M-pre
    170 scenarios: the 95 earlier ones as expected, 71 of 75 F-12 ones; the four others are the
    known default-VPC limitation (V72 to V75), kept apart. The `0b7ca07` plan is obsolete. Apply
    proposal for the owner ([record](evidence/v0.8.0/guardrails-plan-main-e5183ae.md)).
  - **Applied 2026-12-12 (D-83):** 14 added, 8 changed, 0 destroyed, in 15 s (a first attempt
    failed before any change on an expired SSO token). The registry `pdr-images/pipeline` exists,
    empty; the watchdog stays disabled and in dry-run. V72 to V75 accepted for this apply only;
    the real F-12 validation is required before C1
    ([record](evidence/v0.8.0/guardrails-apply-e5183ae.md)). Next validations each need the
    owner's authorization.
  - After the apply (2026-12-12): plan without changes (exit code 0, 12 s); level M on the
    deployed roles: the 170 scenarios identical to the M-pre, V72 to V75 unchanged; A1 and F-12
    protocols prepared, not run
    ([record](evidence/v0.8.0/guardrails-post-apply-validation.md)).
  - A1a (2026-12-12): **complete with limitations**
    ([first run](evidence/v0.8.0/a1a-lease-validation.md),
    [resumption](evidence/v0.8.0/a1a-resumption.md)).
    - The first run stopped at step 6: S3 answered `If-Match: *` with 501.
    - Under D-84 the run resumed from step 7. Step 7 was also refused by S3 (501).
    - Ten contests had one winner each. Both deletions were refused by W4 (403).
    - Both test leases are `released`.
    - W4's two wildcard statements and plain HTTP are shown only in the simulator. Plain HTTP is
      to be reviewed before C1.
    - The GitHub roles are not covered (A1b, A2).
  - GitHub environments reconciled (2026-12-12): five environments, six secrets, six rules.
    `PDR_STATE_BUCKET` was checked against the Terraform output without showing it
    ([record](evidence/v0.8.0/github-environments.md)).
  - A1b, option B (D-85): prepared offline as a **validation-only** `campaign.yml`
    (`infra/github/validation/`, structural lock, 31 mutations caught); not activated and not run
    ([design](evidence/v0.8.0/a1b-option-b.md)).
    - The operational template stays inactive and has no A1b mode.
    - **A1b complete (D-88).** Run 49024253617 passed 29/29 in the four roles. The workflow
      was disabled after the run, and the operator's read-back agrees
      ([results](evidence/v0.8.0/a1b-results.md)).
    - **C1 readiness (D-88).** Five blockers were found:
      - B1 (ECS workload settings) and B5 (the cleanup SDK) are fixed offline;
      - B2 (data between tasks) and B3 (C1's release identity) wait for the owner's decisions;
      - B4 (activating the operational workflows) is prepared with each activation.
      - Details: [C1 readiness](evidence/v0.8.0/c1-readiness.md).
    - **D-89 (owner, 2026-12-12):** B2 option (b), B3 option (a), B1 and B5, the TLS approach.
      - O-1 prepared offline (#44): B4 activation table, F-12 DryRun script, custom endpoints
        refused ([O-1 preparation](evidence/v0.8.0/o1-preparation.md)); #45 activates
        `cleanup.yml`, merged only under the O-1 authorization.
      - B2 and B3 done offline, with O-2 and O-3 prepared ([C1 path](evidence/v0.8.0/c1-path.md)):
        C1 runs `prepare`, `lakehouse-full-refresh` and `smart-key-writer`; candidate
        `v0.8.0-rc.1` is `proposed` (never a release). C1 estimate USD 2.48 of USD 3.
      - **2026-12-13 C1 attempt 1 failed before apply** (run 49138425217): the Terraform release pattern refused
        `v0.8.0-rc.1`, and the GitHub roles could not list four services. No resource was created; the registry entry
        and lease await recovery. Corrections for rc.2 are proposed in [ADR 0014](adr/0014-rc2-c1-corrections.md)
        ([record](evidence/v0.8.0/c1-attempt-1.md)).
      - **2026-12-13 ADR 0014 accepted (D-95); rc.2 implemented offline** (0.8-47): one version contract, the
        inventory and IAM aligned with fail-closed kept, the bounded scan wait, the pre-pin check, the early-failure
        states; an IAM matrix of 420 rows (0 mismatches; 24 on `main`'s policies) also found missing service-linked
        roles and destroy permissions before X2 ([record](evidence/v0.8.0/rc2-implementation.md)). Nothing applied;
        the guardrails apply, the recovery steps, the rc.2 tag and C1 each need the owner's authorization.
      - **2026-12-13 #62 merged; guardrails applied from `5dd0b22`** (2 added, 5 changed, 0 destroyed; post-apply plan
        clean; watchdog disabled, dry run); `campaign.yml` disabled. The authenticated cleanup plan for
        `smoke-12131709-1158` now reads KMS but stays `inconsistent` on `messaging`: the guardrails topic's deny refuses its
        tag read. The inventory now identifies that topic by exact name (0.8-51, ADR 0014 amendment), deny kept, no IAM
        change ([record](evidence/v0.8.0/rc2-authenticated-validation.md)).
      - **2026-12-13 #63 merged; cleanup plan `clean`** (13 services, 0 eligible). The first recovery execute was refused
        before any action by a defect in the keyed plan handoff (empty plan read as unsalted; non-empty plans would
        raise), both since A-71; verify released the lease (outcome `inconsistent`), registry still `active`. Corrected
        with the first tests of the `cleanup.yml` path (0.8-52); the keyed hashes no longer carry the account ID, so the
        salt printed in the public step logs reveals nothing (0.8-53).
      - **2026-12-13 recovery of `smoke-12131709-1158` complete** (0.8-50): after #64, cleanup plan and execute `clean`
        (0 actions), registry `audited-clean`, lease released; independent inventory: 0 resources. Next: rc.2 records
        and the pre-pin check at X2, each under the owner's authorization.
      - **2026-12-13 rc.2 authorized at X2 `c331c78` (D-96, records only):** CI green, four lifecycle scenarios verified,
        `prepin.py` "may be pinned", authenticated IAM replay 421 rows / 0 mismatches. `publish.yml` activated; the campaign
        manifest names rc.2. Tag, publication, digest record, O-3 enablement, go/no-go and C1 await the owner's operational
        authorization ([record](evidence/v0.8.0/rc2-authorization.md)).
      - **2026-12-14 rc.2 tagged and published (D-96 package, steps 1 to 3):** tag at `c331c78`; `candidate.py --from-tag`
        admitted; `publish.yml` run 49187482014 pushed digest `sha256:5d60baeb…8f82b` (scan Critical 0); full `gh attestation verify`
        passed (chain, Rekor, four negative controls). Digest record pull request open. See
        [rc.2 publication](evidence/v0.8.0/rc2-publication.md). Next: O-3, go/no-go, C1 cycle 1.
      - **2026-12-15 rc.3 tagged and published (D-98 step 6):** tag at `d701c9d`; publish run 49428521400 pushed digest
        `sha256:826aa04d…13e70` (Critical 0, provenance attested); digest recorded; `candidate.py --images` admitted. See
        [rc.3 publication](evidence/v0.8.0/rc3-publication.md). Next: O-3, go/no-go, C1 cycle 1.
      - **2026-12-15 C1 rc.3 cycle 1 failed; recovery complete:** run 49437070391 created 125 of 130 resources with no tag
        error (D-1 proven in AWS); the five state machines failed on `states:ValidateStateMachineDefinition` (implicit deny,
        0.8-66); destroy refused on the RDS-managed secrets (fixed #75). Recovery under the owner's authorization: fixes #75
        and #76, five cleanup runs, final execute 49514855560 clean, registry `audited-clean`, lease released, watchdog
        `DISABLED`, 0 campaign resources. Estimate about USD 0.25 (billing pending); C1 balance about USD 2.73. Not a
        functional success; NOT SHOWN EQUIVALENT unchanged. See [rc.3 cycle 1](evidence/v0.8.0/c1-rc3-cycle-1.md).
        Next: the rc.4 package (0.8-66 to 0.8-69, CloudTrail and contract review), not started.
      - **2026-12-15 rc.4 prepared offline:** preventive review (CloudTrail of the campaign and both cleanup executes,
        provider 6.75.0 source, AWS references). Fixed: 0.8-66 the state machine definition check for deploy **and**
        cleanup (the cleanup's destroy plan stopped on it), 0.8-70 campaign roles left in the state are residual.
        Backlog: 0.8-69, 0.8-71 (observed, not blocking), 0.8-72 (hypothesis). rc.3 retired (USD 0.25 recorded), rc.4
        proposed, cap USD 2.73. See [rc.4 implementation](evidence/v0.8.0/rc4-implementation.md). Next: the owner's
        merge, then one operational package (guardrails apply from X4, rc.4 records, tag, publication, O-3, C1).
      - **2026-12-21 0.8-75 accepted; rc.5 design proposed:** full CI 7.4 to 8.0 min against 20.2 (measured), seven required
        checks ([acceptance](evidence/v0.8.0/ci-075-acceptance.md)). Scheduled pipeline runs removed (0.8-80). New blockers
        for rc.5: 0.8-81 (Critical findings in perl) and 0.8-83 (upstream's working tree on the read-only root).
        Next: the owner's decisions on the [rc.5 design](evidence/v0.8.0/rc5-design.md).
      - **2026-12-16 C1 rc.4 cycle 1 failed; recovery complete (D-99):** go/no-go GO; run 49917263176 created **130 of
        130** (D-1 and 0.8-66 proven in AWS) and exported the evidence for the first time; smoke failed on 0.8-76
        (results directory on the read-only root filesystem) and the destroy was refused on 0.8-77 (no
        `s3:GetObjectVersion` for the cleanup role). EEF 51 of 58. Recovery under the owner's authorization: cleanup
        execute 49946278042 (`evidence=keep`) after the lease expired and the holder was proven completed; lease
        released; registry `destroyed`, **not audited-clean** (evidence bucket retained, 0.8-79); independent audit: no
        compute, network or temporary IAM role, watchdog `DISABLED`. Estimate USD 0.25 (billing pending); C1 balance
        about USD 2.48. **No new candidate until 0.8-76 and 0.8-77 are fixed.** NOT SHOWN EQUIVALENT unchanged. See
        [rc.4 go/no-go](evidence/v0.8.0/c1-rc4-go-no-go.md), [rc.4 cycle 1](evidence/v0.8.0/c1-rc4-cycle-1.md).
        Next: 0.8-75 (package prepared offline, eight patches, applied by the owner), then the rc.5 fixes design.
      - **2026-12-16 rc.4 tagged and published (D-99):** tag at `505032b`; publish run 49695437989 pushed digest
        `sha256:692a35f9…2c366` (Critical 0, provenance attested); digest recorded; `candidate.py --images` admitted. See
        [rc.4 publication](evidence/v0.8.0/rc4-publication.md). Next: O-3, go/no-go, C1 cycle 1.
      - **2026-12-16 D-99 under way:** guardrails applied from X4 (0/3/0, post-apply no changes); 0.8-73 found and fixed
        (#81); rc.4 authorized at **X4' `505032b`**, cap USD 2.73. Lifecycle on X4' 4/4, guardrails plan at X4' no changes.
        Next: the owner's tag `v0.8.0-rc.4`, publication, provenance, digest record, O-3, go/no-go, C1 cycle 1. After the
        next C1 attempt and its cleanup: CI/CD optimization first (0.8-75). Cycle 2 blocked by 0.8-74.
        See [rc.4 authorization](evidence/v0.8.0/rc4-authorization.md).
      - **2026-12-14 rc.3 implemented, guardrails applied, rc.3 authorized at X3 `d701c9d` (D-98):** #70, #71 and #72
        merged; apply 2 added, 2 changed, 0 destroyed (with a code-only watchdog Lambda update); post-apply no changes;
        IAM simulation 442 of 442; lifecycle verified; prepin 18 of 18. Next: tag, publication, O-3, go/no-go, C1 cycle 1.
        See [rc.3 authorization](evidence/v0.8.0/rc3-authorization.md).
      - **2026-12-14 C1 rc.2 cycle 1 failed in deploy (run 49388094230):** the guardrail `DenyControlTagRewrite` denied
        tagging at creation (47 errors, six services); destroy 45 of 45, audit clean, recovery cleanup 49390468831 to
        `audited-clean`. EEF 40 of 58. ADR 0015 alternative A approved (D-97, #70); read-only simulation 34 of 34. Next:
        the rc.3 implementation package (D-1, S-1), then one operational approval package. See
        [cycle 1 record](evidence/v0.8.0/c1-rc2-cycle-1.md).
      - **2026-12-14 O-3 done and C1 go/no-go GO (17 of 17):** `campaign.yml` active; nothing dispatched; registry
        `audited-clean`, leases released, watchdog disabled, no campaign resources. Next: C1 cycle 1 (owner dispatch).
      - **2026-12-13 O-2 complete; O-3 (D-94):** #59 merged (`1611508`); rc.1 admitted for C1-smoke with its digest. The O-3
        records pull request (the `campaign.yml` copy and its manifest) replaces #49, which is closed
        ([O-3 record](evidence/v0.8.0/o3-activation.md)). The C1 dispatch is not authorized yet.
      - **2026-12-13 O-2 published:** #58 merged (`9274e46`). The tag `v0.8.0-rc.1` is on X. Publish run 49132773691
        published `pdr-images/pipeline` at `sha256:15c1a61b…5385b32f`: reproducible, Critical 0, provenance attested.
        The first run, 49128327489, stopped at an ECR scan-wait race (0.8-45). The digest record is in the digest pull
        request; O-2 completes on its merge ([O-2 record](evidence/v0.8.0/o2-publication.md)).
      - **2026-12-13 close (D-93):** X = `da0b69f58f15cb726181a02082862d65e997e622` (merge of #57); the
        candidate authorization pull request (records only) awaits the owner's merge; O-2 execution suspended by
        the owner; no temporary AWS resource ([session close](evidence/v0.8.0/session-close-2026-12-13.md)).
      - **2026-12-13 (D-91):** #53 and #54 merged. EEF formalized ([ADR 0012](adr/0012-eef-adoption.md)):
        kit 1.0.0 vendored from GCP `3db0f9a`, AWS adapter, conformance K1–K8 offline; the EEF pull
        request merges before X. O-2 authorized on conditions (owner settings, X, CI).
      - **2026-12-13 (D-92):** GCP published EEF kit 1.0.0 (tag `eef-kit-v1.0.0`). It differs from
        the `3db0f9a` snapshot and replaces it unchanged ([ADR 0013](adr/0013-eef-kit-1.0.0-published.md),
        [record](evidence/v0.8.0/eef-kit-1.0.0-reconciliation.md)); conformance K1–K9; two kit
        conflicts proposed to the source (0.8-42). X becomes that pull request's merge commit.
      - **2026-12-13:** O-1 closed. ADR 0011 (candidate identity) and reproducible builds in #53;
        Evidence Collector ready for review; O-2 blocked only by owner settings (`aws-publish`
        reviewer, tag ruleset) and the merges ([C1 go/no-go](evidence/v0.8.0/c1-go-no-go.md)).
      - **O-1 executed (2026-12-12):**
        - `cleanup.yml` active; A2 and the watchdog dry-run passed;
        - F-12 concluded, 15/15 (run 2: NAT gateway 7/7 and endpoints 5/7; run 3,
          endpoints only, 8/8);
        - audits clean; about USD 0.057 of USD 0.10
          ([O-1 results](evidence/v0.8.0/o1-results.md)).
    - F-13 (the campaign jobs never installed boto3) is corrected offline in the template (0.8-20).
  - Gates before C1 (D-76):
    - G1 and G2 applied and validated;
    - cleanup passing offline;
    - the watchdog validated in act mode;
    - the recovery procedure documented;
    - cost limits verified;
    - explicit C1 authorization;
    - the campaign side of the lease in `campaign.py` (owner, 2026-12-11).
  - Benchmark credential refresh is mandatory before C2 (backlog 0.8-06).
  - C1 estimate: USD 2.48 of USD 3 since B2 (D-89; 2.16 before, 2.26 with the Cost Explorer cap). The global budget stays USD 50.
  - Open finding: the equivalence run on tag `v0.7.0` failed matched x86_64 on FHIR validation
    steps on both sides. It is recorded as NOT SHOWN EQUIVALENT
    ([record](evidence/v0.7.0/tag-run-48678520244/README.md), backlog 0.8-09); full x86_64
    equivalence is not claimed.
- **Assessment (owner, 2026-12-09, D-67):** upstream v3.8.0 (Phase 10, security and conformance) and
  v3.9.0 (Phase 11, findings, no new scope; upstream work finished) are released. Instead of one
  assessment per release, one impact assessment covers v3.7.0 to v3.9.0 (v3.8.0's changes
  included), then one pin, one cross-version regression and one 1x equivalence; a v3.8.0 run only
  to isolate an unexplained difference. Read-only first; the pin stays at v3.7.0 until approved.
  **Assessment written:** [15-upstream-v3.9.0-impact.md](15-upstream-v3.9.0-impact.md), decisions
  A-54 to A-62 approved (D-68). Main findings: the data pipeline is unchanged; patch 0002 no
  longer applies (DuckLake retry setting); HAPI needs a PostgreSQL database on AWS; the security
  check's `docker ps`/`logs` are refused by the shim; gateway keys need a secrets store.
- **AWS v0.5.0 (upstream v3.6.0 integration) released 2026-12-08** ([release notes](releases/v0.5.0.md),
  tag `v0.5.0`, D-60), local and free CI only, AWS spend USD 0.00. Pin at v3.6.0 `0f8e3d0`
  (D-46 to D-51). Equivalence to upstream on x86_64 and arm64 (run 48151684690, four of four);
  cross-version regression, classes E, T, Q, R, no regression on either side (run 48157774099).
  Found and fixed: the PAS Subscription validation failure, an incomplete index in a published
  FHIR package (D-57); the CDC slot backlog, now a diagnostic under a gate on what the slot
  confirmed (D-53 to D-55, D-58). Not explained, documented: a 22.6 KB write and earlier 2.92 and
  3.09 MB slot readings. Findings in
  [§11 of the assessment](13-upstream-v3.6.0-impact.md#11-as-built-integration-local-and-free-ci-only).
  USD 29.32 remains a revised estimate, not a measured cost.
- **AWS v0.4.0 (DevSecOps, FinOps and lifecycle controls) released 2026-12-08**
  ([release notes](releases/v0.4.0.md), tag `v0.4.0`, D-45). Design
  [12-devsecops-lifecycle-design.md](12-devsecops-lifecycle-design.md), D-36 to D-44 (as built in §7).
  Open: A-37 to A-39 ([05-approvals.md](05-approvals.md)).
- **AWS v0.3.0 (Runtime and data platform adapters) released 2026-12-08.** Design approved 2026-12-07 ([11-runtime-adapters-design.md](11-runtime-adapters-design.md),
  D-26 to D-32). Upstream v3.5.0 cannot use an S3 lakehouse
  path unmodified (§5a of the design): a listed build-time patch keeps S3 (D-33), and a proposal
  for upstream is drafted in [upstream-proposals/](upstream-proposals/object-storage-data-path.md)
  (not filed). Done so far: `tools/upstream/fetch.sh` and `prepare.sh`, patches 0001
  and 0002 ([patches/upstream](../patches/upstream/README.md)) with integration tests in CI (job `adapters`); `pdr-step` and the
  `docker` shim ([adapters/](../adapters/README.md)), with upstream's own reset and measurement
  functions verified through it as non-superuser roles. Findings in §5b of the design: `pg_monitor`
  needed (R-02), RDS database names fixed to upstream's, service control on ECS deferred to the
  smoke test (R-18). Slot drill adapter (0.3-05, D-28): same alert, loss and recovery as upstream's
  drill with a REPLICATION-only role, compared in CI (§5c). Lakehouse size on S3 measured at the
  moment upstream measures it, recorded as a platform fact per scale factor (§5b'). State machines (0.3-07): four definitions run
  unchanged by a local harness, wired into the campaign root with plan tests; slot check Lambda
  runs upstream's check (§5d). 1x equivalence (0.3-09 to
  0.3-11): shown on x86_64 and arm64 for upstream's CI sequence and scale benchmark, against
  upstream's own run-to-run variation (§5e, [evidence](evidence/v0.3.0/equivalence-ci-x86_64.md)).
  **Released 2026-12-08** ([release notes](releases/v0.3.0.md), tag `v0.3.0`) after the owner's
  review; D-34 (slot check Lambda by RDS IAM authentication) and D-35 (equivalence criterion). Key finding: upstream v3.5.0 reaches Docker only through `subprocess` calls to
  `docker` on PATH (compose, exec, stats, volume rm, stop/start/restart), so a shim can adapt it
  without modifying it; the slot drill's `pg_switch_wal()`/`CHECKPOINT` need their own adapter.

## Results of the review package (summary given to the reviewer)

- Upstream baseline v3.5.0 (`fb4d005`), verified against the official releases on 2026-12-07;
  v3.6.0–v3.8.0 exist only as upstream backlog plans. The 43 commits on upstream `main` after
  v3.5.0 were read but are not consumed.
- Alternative A (one EC2 host with the Compose stack) is cheaper for the benchmark (USD 3.65
  against 10.48) and more faithful; B was chosen for ephemerality, the managed private database
  and the cloud-native demonstration. A's topology survives as a 1x sidecar control.
- Campaign estimates (us-east-1 list prices of 2026-12-07, 30% contingency included): smoke 2.12
  (allocation 3), benchmark 9.77 (12), reliability and load 8.64 (10), ARM64 and Spot 8.79 (10);
  total 29.32 against 35 allocated, USD 15 reserve untouched (benchmark and ARM64 re-priced
  2026-12-08 from upstream v3.6.0's run times; RDS window unchanged).
- Budget risk, reduced: the speedup the benchmark depended on (upstream item 8.2) is released in
  v3.6.0; with v3.5.0's run times it would cost 14.21 (sensitivity line only). Re-price in v0.7.0.
  New: the 30x peak memory (9.7 GB) is close to DuckDB's limit on 16 GB (R-22).
- RDS is 34–53% of every campaign; the infrastructure window is the main cost lever.
- Verifiable only on AWS: wal2json on RDS PostgreSQL 16 (R-01), the slot drill without a superuser
  (R-02), DuckDB reading the Fargate task role (R-03).
- Monthly projections: daily batch at 10x about USD 94; continuous API about 366; high
  availability about 1,582.
