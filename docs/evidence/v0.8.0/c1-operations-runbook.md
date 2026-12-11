# C1 operations runbook: the exact authorization sequence (D-81, item 13)

Status: **instructions for the owner, 2026-12-11. Nothing here was executed:**
- no environment, secret or workflow was created or activated;
- no AWS call was made;
- no value of an account ID, ARN, bucket name or credential appears here.

Every step names its authorization. A step never implies the next one. Documents still in an
open pull request are named by path and PR number, without links, until merged.

## 0. Rules for every step

- **Values.** Secrets go into the GitHub form or through `gh secret set` from standard input,
  never into a chat, an issue, a pull request, a commit or a log.
- **Moving a template.** A move from `infra/github/templates/` into `.github/workflows/` is an
  activation. It is its own pull request, its own owner decision, and is merged by the owner.
- **Stop conditions:** any unexpected deletion or replacement in a plan; any check failing; any
  estimate above its allocation. Report and stop.
- **Never blocked:** charge-stopping and recovery operations (destroy, `cleanup.yml`, emergency
  disable, break-glass). No budget or gate check may stand in their way.
- **Figures** are estimates at gross list prices until reconciled with billing (0.8-05).

## 1. The sequence to C1

| # | Step | Prerequisites | Authorization | Reference |
|---|---|---|---|---|
| 1 | Merge the offline pull requests in order: #21 (A-81 registry), #22, #20, #18, #24 (W4, after retargeting to `main`), #25, the A-77/A-78 implementation, #26 | each PR's CI green; integrity check passing | **owner merges** (Claude never merges) | — |
| 2 | Consolidated run of every suite on the merged `main` | 1 | given (D-81 item 10) | — |
| 3 | A-81 review and the offline build reproducibility result | 1 (#21) | given (D-81 item 8) | `docs/evidence/v0.8.0/image-registry-proposal.md` (#18) |
| 4 | New guardrails Terraform plan, **no apply** | 1, 2, 3; A-80 not anticipated; Lambda package stable | given (D-81 item 11), plan only | section 2 |
| 5 | M-pre: policy simulation on that plan | 4 | given (D-81 item 12) | section 3 |
| 6 | **Guardrails apply** of the plan of step 4 | 5 reviewed | **new, explicit** | section 4 |
| 7 | M post-apply (simulation against the applied policies) | 6 | **new** | document 20 |
| 8 | A1: conditional writes and W4 on the real state bucket | 6 | **new** | section 5 |
| 9 | Environment `aws-preflight` and secret `PDR_STATE_BUCKET` | 6 (the bucket name comes from the guardrails state) | **owner creates them** | `docs/evidence/v0.8.0/aws-preflight-setup.md` (#18), sections 1 and 2 |
| 10 | Environment `aws-publish` and its role secret; move `publish.yml`; publish the C1 images | 6 (the registry exists after the apply), 3 | **new** (registry publication, A-81) | section 6 |
| 11 | Move `cleanup.yml`; A2: one `plan` run with no deployment | 6, 7 | **new** (workflow activation) | section 7 |
| 12 | Watchdog dry-run rehearsal, schedule still disabled | 6, 7 | **new** | section 8 |
| 13 | Move `campaign.yml` | 9 to 12 | **new** (workflow activation) | section 9 |
| 14 | **C1 execution 1** | 1 to 13; explicit C1 authorization with amount, window and account (L-02) | **new, explicit** | section 9 |
| 15 | C1 execution 2, if wanted | the second-execution gate (section 10) | covered by the C1 authorization only if all its conditions hold; otherwise **new** | section 10 |

Steps 7 to 12 can run in parallel once 6 is done; 13 waits for all of them.

## 2. The guardrails plan (step 4)

- **Configuration:** the previously authorized profile, backend, directory (`infra/terraform/roots/guardrails`) and region (us-east-1).
- **Record:**
  - commit and tool versions (`tools/terraform/install.sh` pins);
  - plan checksums and state integrity (serial, lineage);
  - the Lambda package's content hash;
  - IAM changes (W1, W2, W4, A-81, the break-glass holder) and dependencies;
  - cost changes;
  - adds, changes and destroys.
- **Expect:**
  - the OIDC provider and every permanent resource unchanged;
  - the watchdog schedule disabled, its mode dry-run;
  - no deletion or replacement outside the documented ones.
- **Storage:** the binary plan and its JSON stay outside the repository; only a sanitized
  summary (`tools/security/sanitize.py`) becomes evidence.
- The `6334336` plan is obsolete and historical.

## 3. M-pre (step 5)

- **Scope:**
  - simulate every scenario of document 20 plus the four earlier divergences;
  - W1, W2, W4 (conditional writes, object and version deletes), the registry, publish and
    consume, permanent resources, tags, the lease, regions;
  - session policies where the simulator can represent them;
  - the **absence** of the A-80 permissions.
- **Report:** expected, observed, divergences and simulator limits, separately.
- M-pre is not proof; levels M post-apply, A1, A2 and C follow.

## 4. Apply (step 6)

- **Not authorized.** It needs the owner's explicit authorization naming the plan's checksum.
- Apply exactly that saved plan, then run a drift-free plan.

## 5. A1 (step 8)

The procedure is `docs/evidence/v0.8.0/w4-lease-write-protection.md` (#24), section "A1", steps 1 to
11, with the permanent probe key `leases/a1-w4-probe.json`.

It runs with the cleanup role's session from a protected job, or the owner's break-glass
session. Each denial is expected; an unexpected success stops the test and goes to the owner.

## 6. Image publication (step 10)

1. Create `aws-publish` as in `docs/evidence/v0.8.0/aws-preflight-setup.md` (#18), section 3:
   - branch `main` only;
   - admin bypass off;
   - secret `PDR_PUBLISH_ROLE_ARN` from standard input.
2. Move `publish.yml` in its own pull request.
3. Run it once for the release candidate. It records digests, the scan, the SBOM and provenance.
4. Consumption is by digest only (`images/digests.json`). Deploy refuses without it.

## 7. Cleanup activation and A2 (step 11)

1. Move `cleanup.yml` in its own pull request.
2. A2 is one run with `mode: plan` for a deployment ID absent from the registry. Expect:
   - a refusal: no registry entry for that ID, or no registry yet (`registry_entry`, `load`);
   - no lease written;
   - no AWS write.

## 8. Watchdog dry-run rehearsal (step 12)

Document 21, section 9, criterion 4:
- one manually triggered dry-run invocation against a registry with no active deployment;
- the report must be clean, with no lease written and a cost of about USD 0.00;
- the schedule stays disabled;
- act mode is not part of C1.

Criterion 5 (a dry run during the C1 window) needs the C1 authorization.

## 9. C1 execution (steps 13 and 14)

1. Move `campaign.yml` in its own pull request.
2. Dispatch with:
   - `release` set to the candidate;
   - `campaign: C1-smoke`;
   - `execution: 1`.
3. The deploy job waits for the `aws-campaign` reviewer: the owner approves it.
4. Watch: the deploy lease window (`lease_valid_until`), smoke, export, destroy and the
   independent audit.

   `reconcile` runs only when the audit did not succeed: the registry entry becomes
   `audit-failed`, and the emergency cleanup applies (section 11).
5. The report is clean only when destroy and audit agree and nothing was demoted.

C1 validates the pipeline and the SMART key writer. It does not validate HAPI (A-79; the HAPI
checks are in C3).

## 10. Second C1 execution (step 15)

Dispatch with `execution: 2` and `previous_run_id` set to execution 1's run. Fill
`previous_billed_usd` only if the bill is known; it never lowers the estimate.

Preflight refuses unless every condition holds (document 22, section 8):
- execution 1 passed;
- the audit completed, agrees and found no residual;
- at most 5 infrastructure hours;
- `E1 + max(1.08, E1) + 0.30 ≤ 3.00`.

A third run is a retry and needs a new authorization.

## 11. Emergency shutdown (any time, never gated)

| Situation | Action | Reference |
|---|---|---|
| A campaign run is stuck | Cancel it in GitHub. Export, destroy and audit run under `always()` | [document 19, section 10](../../19-cleanup-workflow-design.md) |
| Resources remain after a run | `cleanup.yml`: `plan`, read the report, then `execute` with `confirm` set to the deployment ID | document 19, section 5 |
| `inconsistent`, `locked` or `incomplete` | Do not force. The owner decides, with break-glass (`tools/lifecycle/breakglass.py`) | document 19, section 10; document 24 |
| The watchdog misbehaves | Schedule off, then mode off, then reserved concurrency 0 (break-glass) | [document 21, section 12](../../21-watchdog-lease-integration.md) |
| GitHub is unavailable | Break-glass from the owner's local profile, same stage code | document 19, section 10 |

After any emergency:
- read the lease and registry entry of each deployment;
- record the event in the work log;
- no new execution until the entry is `audited-clean` (A-78).

## 12. Recurring costs, separate from the campaign allocation

USD 0.31/month, of which USD 0.20/month is the persistent image registry (A-81). These are
estimates, and they count toward the USD 50 total, not toward the USD 3 C1 allocation.
