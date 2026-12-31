# 26. Persistent image registry and publication (A-81)

Status: **implemented offline, 2026-12-11.** The owner approved A-81 in concept and authorized the
offline implementation, its policies, tests and publication template.

Not authorized:
- creating the registry on AWS;
- publishing images;
- creating the `aws-publish` environment or its secret;
- moving the template to `.github/workflows/`.

Base commit: `52005fc`. Backlog: 0.8-07. The earlier proposal is in pull request #18
(`docs/evidence/v0.8.0/image-registry-proposal.md`).

## 1. What changes

| Part | Change |
|---|---|
| `modules/image-registry` (new) | `pdr-images/pipeline`, from the guardrails root: immutable tags, scan on push, AES-256, `force_delete = false`, `prevent_destroy`, tag `pdr:lifecycle = permanent`, lifecycle retention (section 4) |
| `roots/guardrails` | the module; outputs `image_repository_arns` and `image_repository_urls` (sensitive: they name the account) |
| `modules/iam-guardrails` | shared denies `DenyImageRegistryChanges` and `DenyImagePushExceptPublish` (every GitHub role); the publish role pushes only to `pdr-images/*` and reads its scan findings |
| `roots/campaign` | with `image_repository_arns`, no per-campaign repository and the execution role pulls only from `pdr-images`; with `require_persistent_images`, a precondition refuses any image that is not a `pdr-images/<image>@sha256:` digest of a listed repository |
| `lifecycle/pdr_lifecycle/cleanup.py` | `pdr-images/` joins the protected names (with the tag and IAM, three independent protections) |
| `tools/lifecycle/image_digests.py` (new) and `campaign.py` | the digest record is validated before any deploy and resolved with the caller's own account |
| `infra/github/templates/publish.yml` (new) | the publication template (section 3) |
| `cost/cost-model.json` | registry storage in the guardrails stack (section 6) |

The campaign keeps the earlier per-campaign repositories when `image_repository_arns` is empty. Those
repositories are used by offline tests and the earlier profiles. The C1 controller passes the
record, so Terraform requires the persistent registry.

## 2. Separation of publication and consumption

| Principal | Pull | Push | Change or delete the registry |
|---|---|---|---|
| `pdr-github-publish` (environment `aws-publish`, `publish.yml` on main) | yes | `pdr-images/*` only | no (shared deny) |
| `pdr-github-deploy`, `-run`, `-cleanup`, `-audit` | no grant, except reads | no (shared deny `DenyImagePushExceptPublish`) | no (shared deny) |
| campaign task execution role | `pdr-images/<image>` only (repository ARNs) | no grant | no grant |
| watchdog | no ECR permission at all (terraform test) | no | no |
| owner (outside GitHub) | the retirement procedure only (section 7) | | |

Where the separation is enforced:
- the deploy and run roles cannot push, because a Deny on the push actions names every principal
  except the publish role (`aws:PrincipalArn`);
- the publish role cannot empty the registry, change its retention or delete it.

A publish role is needed: none of the existing roles should hold a push grant, and the trust of
`pdr-github-publish` (D-73) admits only its own environment and workflow file.

## 3. The publication template

`publish.yml` (template, not runnable) has two jobs:

**build.** It holds no credentials and no OIDC token.
1. Input guard:
   - the release tag must point at the checked-out commit of main;
   - the image must be `pipeline` or `api`, never k6.
2. Build: bases pinned by digest; the upstream pin.
3. Offline smoke test.
4. **Reproducibility:** rebuild without cache; the image ID must not change.
5. SBOM (syft pinned by digest).
6. Grype gate: no unwaived Critical.
7. Archive with its SHA-256.

**publish.** Environment `aws-publish`; its required reviewer (the owner) is the manual approval.
1. Integrity before any credential: archive hash and image ID.
2. OIDC role `pdr-github-publish`: account masked, 30-minute session.
3. **Idempotent push:** an existing release tag is never pushed again, and its image must be the
   verified build.
4. **Immutable push:** the push uses a candidate tag (`c-<commit>-<run>`). The registry's scan on
   push must complete without Critical findings, and the provenance (6) must be verified, before
   the release tag is added to the same digest. A rejected candidate is never tagged as a release and expires after 14 days.
5. The registry's configuration digest must equal the verified image ID.
6. **Provenance:** a GitHub build provenance attestation of the digest. The subject is named
   `pdr-images/<image>` without the registry host, and nothing is stored in the registry. Since
   D-125 its signature and certificate are verified ([document 29](29-security-gate.md#5-provenance)).
7. **Evidence:** `digests.json` (schema `pdr-image-digests/2`; `/1` until rc.7):
   - repository, digest, tag, scan counts, SBOM and archive hashes, provenance;
   - **no account or host**;
   - the SBOM and the scans;
   - all sanitized, then validated by the same code the deploy uses.

**Digest validation before deploy.** The digests reach a campaign only through a reviewed pull
request that copies `digests.json` to `images/digests.json`. `campaign.py deploy` refuses:
- a record that fails `image_digests.validate`;
- a record for another release.

It then builds the references with the caller's account, after its identity check. Terraform
refuses any reference that is not a digest of a listed `pdr-images` repository. `latest` or any
other tag is never an operational reference.

**C1 images.** C1 and C2 need only `pipeline` (A-79). `api` is added for C3. k6 is never in this
registry: its own gate (D-65) stays for C3.

## 4. Retention

| Rule | Selection | Action |
|---|---|---|
| 1 | untagged | expire after 1 day (interrupted pushes) |
| 2 | tags starting with `v` | keep the 2 newest releases |
| 3 | any other tag (candidates) | expire after 14 days |

ECR's documentation (read 2026-12-11):
- "An image that matches the tagging requirements of a rule cannot be expired or archived by a
  rule with a lower priority." Rule 3 therefore never removes a release kept by rule 2.
- A rule with tag status `any` must have the highest priority number (rule 3 has).
- Expiry happens "within 24 hours" of eligibility, so storage can exceed the retained set for up to
  a day.

A campaign's task definitions pin a digest. If a release that a running deployment uses were
expired, new tasks could not start. With 2 releases kept, that needs two newer releases published
during one campaign window, which the publish process makes unlikely. The deploy preflight should
also check that each digest exists (`ecr:DescribeImages`, a read the deploy role holds). That
check is not implemented yet: it needs the live registry.

## 5. Protections against the cleanup and the watchdog

1. **Name.** `cleanup.protected_reason` treats `pdr-images/` as protected even if its tag is lost
   (unit test, mutation `cleanup-image-registry-unprotected`). The watchdog uses the same rule.
2. **Tag.** `pdr:lifecycle = permanent`: the shared `DenyPermanentRemoval` covers
   `ecr:DeleteRepository`, `ecr:DeleteLifecyclePolicy` and `ecr:BatchDeleteImage`.
3. **IAM by name.** `DenyImageRegistryChanges` applies to every GitHub role, publish included.
4. **Terraform.** `prevent_destroy` and `force_delete = false`.

The registry has no `pdr:deployment-id` tag, so the campaign tag conditions (G1) never match it.

## 6. Cost

Gross list price, us-east-1, snapshot of the cost model ($0.10 per GB-month of ECR storage).

| Case | GB stored | USD a month (gross) |
|---|---:|---:|
| Measured basis: pipeline image 1,006 MB uncompressed (images workflow, amd64, commit `11c345a`) | | |
| 2 releases retained (model) | 2.0 | 0.20 |
| 2 releases + 2 rejected candidates within 14 days | 4.0 | 0.40 |
| Plus `api` for C3 (160 MB each, 2 releases) | +0.3 | +0.03 |
| **Growth without retention:** one release a month for 12 months | 12.0 at month 12 | 1.20 at month 12; about 7.80 in the year |

These are upper bounds:
- ECR stores compressed layers, usually smaller than the uncompressed size (a hypothesis until
  the first push is measured);
- layers shared by two releases in the same repository may be stored once (to be confirmed in the
  bill).

Not charged here:
- basic scanning (included);
- same-region pulls by Fargate (no data transfer line assumed; to be confirmed by the
  reconciliation);
- GitHub attestations (no AWS cost).

Persistent guardrail stack with the registry: **USD 0.31 a month with contingency** (0.05
without it).

**Gross, credits, billed.** These figures are gross list prices. The project assumes no free tier
and no credits. The bill may apply credits or free-tier usage. The reconciliation (D-41) records
three amounts separately:
- the gross usage cost;
- any credit;
- the billed amount.

It compares the estimate with the gross amount, never with the billed amount.

## 7. Retirement after the experimental project

Owner-only; needs a separate authorization.

1. Record the final digests and any image a published result depends on (evidence).
2. Confirm that no deployment is registered or active and that no campaign is planned.
3. A reviewed change removes `prevent_destroy` and sets `force_delete = true` in
   `modules/image-registry`. This is a guardrails plan reviewed like any other.
4. Owner session, outside GitHub. No GitHub role can delete it (shared deny).
5. Apply the reviewed plan, or delete the repository and then remove it from state.
6. Audit: no `pdr-images/*` repository remains; ECR storage drops to zero in the next bill.
7. Remove the publish role and the `aws-publish` environment with the rest of the OIDC
   lifecycle.

## 8. Tests (offline)

| Area | Tests | Mutations |
|---|---|---|
| `modules/image-registry` | 3 runs | 6 (mutable tags, force delete, no scan, not permanent, unbounded retention, k6) |
| `modules/iam-guardrails` | run `a81_image_registry` (7 assertions) | 4 (another role may push, changes not denied, emptying allowed, publish to campaign repositories) |
| `roots/guardrails` | run `a81_registry_in_the_guardrails_stack` | |
| `roots/campaign` | 5 runs | 3 (tag accepted, repository outside the registry, campaign repositories kept) |
| cleanup | `test_persistent_image_registry_is_protected` | 1 |
| digest record and controller | `tests/test_image_digests.py`, 2 controller stage tests | 8 |
| template | `tests/test_publish_template.py` (15) | |

The shared managed policy measures 5,194 characters, against the IAM limit of 6,144 (terraform
test).

## 9. Limits and hypotheses

Offline tests do not show the following:
- **Reproducibility** of `images/build.sh` across two builds: **measured on 2026-12-11, not
  reproducible** (pipeline and api). The template's gate fails closed, so the template cannot be
  activated as it stands. A candidate fix made both images reproducible run to run. It uses
  `SOURCE_DATE_EPOCH`, timestamp rewriting, `PIP_NO_CACHE_DIR` and the removal of the apt and dpkg
  logs. It is a proposal awaiting a decision: [build reproducibility](evidence/v0.8.0/build-reproducibility.md).
- **Which digest is the image ID** depends on Docker's image store:
  - with the classic store, the image ID equals the configuration digest;
  - with the containerd store, it is the manifest digest.

  The check accepts either. The first run must confirm it.
- **ECR conditions:**
  - whether ECR populates `aws:PrincipalArn` as expected for the push deny: a level-M simulation
    and an A1 check;
  - whether scan-on-push completes within the CLI waiter's limit (about 5 minutes).
- **Attestation verification:** whether `gh attestation verify` matches a subject named without
  the registry host. To be checked on the first publication.
- **The guardrails plan changes:**
  - 2 adds for the registry;
  - the shared policy changes;
  - the publish role policy changes.

  A new plan is needed after this is merged (D-80 section 7).
