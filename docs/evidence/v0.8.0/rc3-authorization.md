# v0.8.0-rc.3: guardrails apply and candidate authorization at X3 (D-98)

Recorded 2026-12-14. Sanitized facts only. The plan, its JSON, the apply and post-apply logs and the
simulation output stay outside the repository in an owner-only folder. No account ID, ARN, endpoint,
bucket name or credential appears below.

## 1. Identity of X3

- **X3** = `d701c9dd0b3e`, the merge commit of #72, after #70 (ADR 0015) and #71 (C1 evidence records).
- `ci.yml` run 49416113936 on X3: all six jobs succeeded (adapters, checks, lint, mutations, security, terraform).
- rc.1 and rc.2 stay `retired`. Their commits, tags, digests, attestations and evidence are unchanged.

## 2. Guardrails plan and apply (D-98 steps 1 to 3, measured)

| Step | Result |
|---|---|
| Working directory | the owner-only guardrails folder, synchronized to `git archive` of X3 (`infra/terraform`, `lifecycle`), compared file by file. Before the sync it equalled `5dd0b22`, the previous apply. Same backend (S3, key `guardrails/terraform.tfstate`, lock file), Terraform 1.17.3, same variable values as the `5dd0b22` plan |
| Plan `pd701c9d.tfplan` | **2 to add, 2 to change, 0 to destroy**. SHA-256 `41ea0247cfb85edff7fe024bac4663e3506b9b0366f442c3d5b5af3840a24d74` |
| Stop at the first plan | the plan had a fourth change beyond the three authorized: the watchdog Lambda. The package stopped and the owner decided (alternative A, D-98 extension) |
| Before the apply | plan SHA-256 checked. `main` still X3, and nothing changed in `infra/terraform` or `lifecycle` since it. The working directory equalled X3. The Lambda archive's base64 SHA-256 equalled the planned `source_code_hash`. Schedule `DISABLED`; environment only `PDR_REGISTRY_URI` |
| Apply (23:34:30 to 23:34:46 UTC, 16 s) | **`Apply complete! Resources: 2 added, 2 changed, 0 destroyed.`** No `-target` |
| Post-apply plan | **`No changes`** (`-detailed-exitcode` 0) |

**What changed**

| Resource | Change |
|---|---|
| `pdr-github-deploy-tag-control` | created: 4 statements `DenyControlTagRewrite{Project,DeploymentId,ExpiresAt,Lifecycle}`, 2,531 characters |
| Its attachment | created, to `pdr-github-deploy` only. The audit, run, cleanup and publish roles keep only the shared and network guardrails |
| `pdr-github-guardrails` | updated in place: **only** `DenyControlTagRewrite` removed; every other statement is identical |
| Watchdog Lambda | **code only** (`source_code_hash`). The role, handler, runtime, memory, timeout, architecture and environment are unchanged |

**Order (read from the plan's configuration, observed in the apply log):** the new policy is created, then attached. Only then does the shared policy lose the old statement. The deploy role's inline policy also depends on the new attachment. At no point is the deploy role without a control-tag deny.

**Why the Lambda update.** The watchdog packages the whole `lifecycle/` directory. `inventory.py` (after `5dd0b22`) and `cleanup.py` (#72) changed, so the deployed code would otherwise differ from X3. The rc.2 apply did the same. The alternative, a `-target` apply, would have left a post-apply difference and older code. After the apply:
- schedule `DISABLED`;
- environment only `PDR_REGISTRY_URI` (dry run, no `PDR_WATCHDOG_MODE`);
- code SHA-256 equal to the X3 archive.

The watchdog is not activated.

**Permanent resources and trust:**
- one OIDC provider;
- trust policies are not in the plan;
- no destroy and no replacement.

## 3. Authenticated IAM simulation (read only, X3 code, applied policies)

`tools/checks/iam_simulate.py`, owner's profile: **442 rows, 0 mismatches**. 361 rows expected allow and 81 expected deny, across the five GitHub roles (cleanup 193, deploy 148, audit 65, run 24, publish 12).

Of these, 47 are tag-write rows:

| Group | Rows | Result |
|---|---|---|
| Tagging at creation, deploy (IAM, Logs, ECS and others; idempotent rewrite; non-control key) | 27 | allowed |
| Deploy re-attribution, `pdr:expires-at`/`pdr:lifecycle` changes, control key without its request tag | 12 | explicit deny |
| Deploy, a modelled service without permission | 1 | implicit deny |
| Cleanup, audit, run and publish writing any tag | 7 | explicit deny |

The first run of the tool wrote no output (`--out` named a directory). It was repeated with a file; it is read only, so this is rework, not a risk.

**Limit (D-97):** the simulator evaluates the given context only. It cannot show which tag keys a service sends in `aws:ResourceTag` at creation. That was measured indirectly in C1 rc.2 cycle 1. The simulation does not replace the real tag-on-create behaviour in the next C1 deploy.

## 4. Pending item 0.8-65 (before go/no-go)

`iam:CreateRole` without control tags, offline evaluation of the deploy role at `5dd0b22` (before rc.3) and at X3:

| Case | 5dd0b22 | X3 |
|---|---|---|
| Campaign path and prefix, boundary, no tags | allow | allow |
| Campaign path and prefix, no permissions boundary | implicit deny | implicit deny |
| Outside `role/pdr/<campaign prefix>*` | explicit deny (`DenyIdentityOutsideCampaignRoles`) | same |
| Campaign path, another deployment's tag | allow | allow |

**Not a regression.** The decisions are identical. Creation stays bounded by:
- the path and prefix;
- the mandatory permissions boundary;
- `DenyIdentityEscalation`.

Removal goes by name prefix and state, as in cycle 1 (45 of 45 destroyed). **No material security or removal impact.** It stays registered for after C1.

## 5. Lifecycle and pre-pin (D-98 step 4)

| Check | Result |
|---|---|
| `lifecycle.yml` on X3, simulator only (no AWS credential) | runs 49422523501 (success), 49422527588 (failure), 49422531968 (cancel), 49422536271 (timeout). `success` ends `success`; the other three end failed or cancelled by design, all with `verify` success |
| `prepin.py --version v0.8.0-rc.3 --commit X3` | **may be pinned**, 18 of 18. The images job comes from `00799e5`, an ancestor within the window, as for rc.2 |

## 6. Delta between X3 and this pull request (ADR 0011, records only)

| Path | Change |
|---|---|
| `release-gates.json` | v0.8.0-rc.3 `proposed` → `authorized`, `commit` null → X3, decision text |
| `docs/05-approvals.md` | D-98 appended |
| `infra/github/templates/approved-campaign.json`, `approved-publish.json` | candidate rc.2 → rc.3 at X3. Templates unchanged (same SHA-256), so the active copies are unchanged. rc.2 in `history` |
| this record, status, handoff, work log | narrative |

## 7. Finance (D-98)

| Item | USD | Class |
|---|---|---|
| Global budget / protected reserve | 50 / 15 | limits |
| C1 cumulative allocation | 3 | limit |
| rc.1 attempt | 0.01 | estimate (recorded) |
| rc.2 attempt (0.052 infrastructure hours, measured) | 0.01 | **provisional estimate**, subject to billing reconciliation |
| Controller execution floor of rc.2 cycle 1 | 1.08 | model floor, **not spend** |
| Billed amount | pending | — |
| rc.3 cap | 2.98 | provisional, re-evaluated when billing arrives |

The guardrails apply has no list-price charge (estimate: IAM and a Lambda code update).

## 8. EEF 1.0.0 (rc.3 preparation; a new experimental attempt)

rc.1 and rc.2 records are unchanged. **Equivalence stays NOT SHOWN EQUIVALENT.**

| Item | Value | Class |
|---|---|---|
| Corrections | D-1 (ADR 0015 alternative A), S-1 (effective retention) | measured (merged #72) |
| Further defects found by the targeted review | 2: `cleanup.yml` deleted a kept bucket; `assess` refused a retained bucket. 0.8-65 recorded | measured |
| Offline IAM simulation (D-97) | 34 / 34 | measured |
| Authenticated simulation (X3) | 442 rows, 0 mismatches | measured |
| Changes applied | 2 added, 2 changed, 0 destroyed; post-apply no changes | measured |
| Apply duration | 16 s | measured |
| Human interventions | 3 merges, D-98 and its Lambda extension | measured |
| Rework | 1 stop at the plan (Lambda scope); 1 simulation re-run (output path); 1 stale mutation re-anchored | measured |
| Campaign results, required indicators, cleanup and audit | after C1 cycle 1 of rc.3 | not yet available |
