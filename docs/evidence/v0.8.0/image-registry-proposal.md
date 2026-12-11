# Image and registry proposal for C1 and C2 (D-80, item 10)

Status: **proposal, 2026-12-11.** Nothing was published. The environment `aws-publish` was not
created, and no registry, role or secret changed. Decision requested: **A-81** (section 6).

Figures are labelled measured, estimate or hypothesis.

## 1. Images

| Image | Origin | Base, pinned by digest (`upstream.lock`) | Built by | Used in |
|---|---|---|---|---|
| `pdr-pipeline` | this repository, `images/pipeline/Dockerfile`; upstream v3.9.0 code (patched copy, `patches/upstream/`) | `python:3.12-slim`, `eclipse-temurin:17-jre` | `images/build.sh`, workflow `images` | C1 (the smoke workload), C2, C3 |
| `pdr-api` | this repository, `images/api/Dockerfile` | `python:3.12-slim` | same | C3 (FHIR APIs); not C1 |
| `pdr-dashboard` | upstream's Dockerfile, unchanged | `python:3.12-slim` (named context) | same | not in C1 or C2 |
| `pdr-legacy-db` | upstream's `legacy_db` Dockerfile, unchanged | `postgres:16` (named context; upstream pins the same digest) | same | not on AWS: the legacy source is RDS PostgreSQL |
| k6 (`images/k6`) | `grafana/k6:2.4.0` digest with only zlib upgraded | `grafana/k6:2.4.0` | workflow `k6` | **C3 only** |

**C1 needs one image: `pdr-pipeline`.** The controller refuses a campaign without it, and refuses
any image not pinned by digest (`campaign.py check_images`). C2 needs the same image. `pdr-api` is
a C3 item.

**k6 stays separate.**
- Its Grype scan fails on zlib 1.3.2-r0 (CVE-2026-4738, Critical) in the upstream image.
- The failure stays visible in the k6 workflow, outside the images gate (D-65).
- C3 stays blocked until a k6 digest with the fixed zlib is validated. This proposal does not
  change that.

## 2. What exists

**Builds and scans**
- Workflow `images` builds the four images on amd64 and arm64, on main, weekly and on demand.
- Each build produces:
  - an SPDX SBOM per image (syft, pinned by digest);
  - a Grype scan of each SBOM;
  - the image IDs.
- These are artifacts only: **no registry push, no AWS credentials**.
- Builds are not bit-for-bit reproducible. Digests are recorded per build, not in the repository.

**Campaign registry**
- The campaign root creates **per-campaign ECR repositories**, `<name_prefix>/<image>`
  (`modules/ecr`), with:
  - immutable tags;
  - scan on push;
  - AES-256 encryption;
  - lifecycle rules (untagged images expire after one day; keep the newest N);
  - `force_delete` set to true, so `terraform destroy` removes the images with the repository.

**Publish role**
- The planned `pdr-github-publish` role, trusted only from the environment `aws-publish`, may:
  - push to `repository/pdr-*`;
  - log in to the registry.
- It may not create, delete, or change scanning, mutability, lifecycle or policy (`DenyRegistrySettings`).
- `publish.yml` (0.8-07) is not written.

**Gap.** Task definitions take `task_images` (digest-pinned URIs) at plan time. But the per-campaign
repositories exist only after the apply. Today nothing pushes an image between deploy and smoke,
so a C1 run could not start its task. This is critical-path item 9.

## 3. Alternatives

| | A. Push into the campaign's repositories, inside the campaign | B. One persistent repository, published per release | C. A public registry (GHCR) |
|---|---|---|---|
| Where | A `publish` job after `deploy`, before `smoke`, in `aws-publish`, using the publish role | `pdr-images/pipeline` (permanent, `pdr:lifecycle = permanent`) in the guardrails stack; `publish.yml` once per release | `ghcr.io/<owner>/pdr-pipeline`, public |
| Digest known at plan time | **no**. The task definition needs a URI@digest before the push. It needs a two-step deploy (plan with the build's digest, push, then verify the pushed digest is identical) | **yes**: published and scanned before the campaign | yes |
| Scan of the exact artifact | ECR scan on push, during the campaign | ECR scan on push, before the campaign (the gate can wait for the findings) | GitHub-side only; no ECR scan |
| Cleanup | destroyed with the campaign (`force_delete`) | lifecycle policy (keep N per repository); permanent, so the cleanup and the watchdog never touch it (D2) | none in AWS |
| IAM change | none (the publish role exists in source) | a new permanent repository in the guardrails stack. The deploy and run roles need nothing new: the task execution role pulls | the tasks need an egress path and, if private, a pull secret |
| Cost (estimate, gross list) | storage prorated: 5 GB × 6 h ≈ USD 0.004 per C1. Push from GitHub is inbound transfer (no charge) | 5 GB × USD 0.10 per GB-month ≈ **USD 0.50 a month** per kept image set; keep 2 sets: about USD 1.00 a month, on top of the guardrails' USD 0.05 | none in AWS; NAT data processing for the pull (about 2 GB × USD 0.045 per C1) |
| Risk | upload time inside the cost window, about 2–5 min for 1–2 GB compressed (hypothesis); a third approval gate inside the run | a standing monthly cost and one more permanent resource | an external dependency for a campaign; image visibility |
| Fits the controller | needs a stage between deploy and smoke, and a digest check | as built: `--images` names URI@digest | as built |

## 4. Recommendation

**B for C1 and C2,** with these settings:

- **Repository.** `pdr-images/pipeline` in the guardrails stack:
  - immutable tags, scan on push, AES-256;
  - tagged `pdr:project`, `pdr:lifecycle = permanent`, no `pdr:deployment-id`, so no campaign
    role, the cleanup or the watchdog may delete it (G1, D2);
  - lifecycle: untagged images expire after 1 day; keep the newest 2 release tags.
- **Publication.** `publish.yml` (0.8-07) runs on a release tag or manually, in `aws-publish`
  (reviewer required). It:
  1. builds amd64 (the C1 and C2 architecture, x86 On-Demand);
  2. pushes by digest;
  3. waits for the ECR scan;
  4. applies the images gate (`tools/security/scan.py images`, waivers only in
     `tools/security/waivers.json`);
  5. writes `images/digests.json` as an artifact. The digest is a hash, not an account
     identifier, but the URI names the account, so the file is never committed. The campaign
     workflow downloads it.
- **SBOM.** The SPDX SBOM of the pushed digest is attached to the release and kept as campaign
  evidence (as the `images` workflow does today).
- **Permissions.**
  - The publish role is unchanged.
  - The repository and its lifecycle are created by the guardrails root, under the owner's apply.
  - The task execution role pulls only from `var.repository_arns` (`modules/iam-campaign`, today
    the per-campaign repositories). It must receive the persistent repository's ARN instead:
    one campaign-root change, tested offline.
  - The boundary already allows `ecr:BatchGetImage`.
- **The campaign repositories of `modules/ecr`** are not used for C1 and C2:
  - option 1: keep them for C3/C4 experiments;
  - option 2: remove the module call from the campaign root (preferred: fewer resources per
    campaign, and the apply and destroy run faster).

  That choice is part of A-81.

**Why not A:**
- the digest is not known at plan time;
- the publish job would sit inside the cost window;
- it adds an approval gate in the middle of a running campaign.

**Why not C:**
- an external dependency at run time;
- NAT data processing;
- no ECR scan of the exact artifact.

**Cost:** about USD 1.00 a month while two releases are kept (estimate). It is outside the
campaign allocations, inside the project's USD 50, and must be added to the cost model
(`G0-guardrails`) with A-81.

## 5. Dependencies and order

1. A-81 decided.
2. Guardrails change (repository plus lifecycle; tests offline). A new guardrails plan: this is
   the same plan as documents 23 and 24, so **one plan for all**.
3. `publish.yml` written and reviewed (0.8-07). Environment `aws-publish` created by the owner,
   with the secret `PDR_PUBLISH_ROLE_ARN`.
4. Apply (owner authorization).
5. One publication (owner authorization). The scan gate must pass, and the digests are recorded.
6. C1 uses those digests.

## 6. Decision requested

| ID | Decision | Recommendation |
|---|---|---|
| A-81 | Image delivery for C1 and C2: A, B or C (section 3); keep or remove the per-campaign repositories | **B**, and remove `modules/ecr` from the campaign root for C1 and C2 |

**Not done here:** no image published, `aws-publish` not created, `publish.yml` not written, no
IAM or Terraform change.
