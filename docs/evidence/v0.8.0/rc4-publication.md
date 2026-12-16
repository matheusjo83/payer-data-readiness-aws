# v0.8.0-rc.4: image publication and digest record (D-99)

Recorded 2026-12-16. Sanitized facts only. The artifacts and the run log are kept in an owner-only folder.

## 1. Tag and candidate identity

| Check | Result |
|---|---|
| Tag `v0.8.0-rc.4` (pushed on the owner's authorization) | points at X4' `505032b` |
| `main` after X4' | `b5bf6ea` (merges of #82 and #83): only records changed since X4', 9 files, all allowed by ADR 0011 |
| `candidate.py v0.8.0-rc.4 --campaign C1-smoke --from-tag` and `--publish --from-tag` | **admitted** on `b5bf6ea` (experimental candidate; never a release). The first run at `c1a18f2` failed only on the approval row form, fixed by #83 |
| Workflows started by the tag push | `release` (49692000662), `k6` (49692000656), `ducklake-stress` (49692000774) and `equivalence` (49692000846) failed. None of them is a required test of the candidate; the same four failed on the rc.1, rc.2 and rc.3 tags (0.8-56). `equivalence` failed in the adapted runs and `compare`, as on the rc.2 and rc.3 tags |

## 2. Publication (run 49695437989)

| Item | Result |
|---|---|
| Dispatch | `publish.yml` on `main` (`b5bf6ea`), release `v0.8.0-rc.4`, image `pipeline`. The owner approved `aws-publish` |
| `build` job (01:44:56 to 01:50:21 UTC) | identity check before any build; build with bases pinned by digest; offline smoke test; rebuild without cache with the same image ID; SBOM; Grype gate. All succeeded |
| Grype | blocking 0, waived 0, expired waivers 0 (High 104, Medium 101, Low 19, Negligible 77, Unknown 8) |
| `publish` job (01:50:39 to 01:52:03 UTC, after the approval) | integrity before any credential; immutable push; scan gate; release tag; provenance; evidence. All succeeded |
| Digest | `sha256:692a35f99de72fb46a61f6263b631b7d7dfdebd5c9e742830770d721e4a2c366`. It differs from rc.3's (`sha256:826aa04d…`): the code differs, and no equality was assumed |
| Registry tags on the digest | `v0.8.0-rc.4` and `c-505032b25527-49695437989` |
| Sanitizer report | no replacement needed |

**Two identities, kept apart:**
- **candidate code:** `505032b` (tag, pin and digest record);
- **operational workflow:** `b5bf6ea` (the executor in the digest record and the provenance source).

## 3. Digest, security and provenance validation (read only)

| Check | Result |
|---|---|
| Registry manifest | its SHA-256 equals the digest (`application/vnd.docker.distribution.manifest.v2+json`) |
| Repository | tag mutability `IMMUTABLE`, scan on push enabled (basic scanning) |
| Registry scan | `COMPLETE`; Critical 0, High 17, Medium 11, Low 3, Undefined 6 (same High, Medium and Low counts as rc.1 to rc.3) |
| Archive and SBOM | the archive's SHA-256 equals its checksum file and the record (`04906375…`). The SBOM and identity are byte-equal in both jobs. The SBOM SHA-256 equals the record (`c8e174b0…`) |
| Identity in the run | rc.4 authorized (D-99), pinned `505032b`, tag `505032b`, ancestor of the executing commit, record-only delta, cap USD 2.73 |
| Attestation (GitHub API) | one Sigstore bundle v0.3, in-toto statement v1, SLSA provenance v1, subject `pdr-images/pipeline` with the digest above |
| Provenance content | workflow `.github/workflows/publish.yml` on `refs/heads/main`, source commit `b5bf6ea`, invocation run 49695437989 attempt 1, GitHub-hosted runner, `workflow_dispatch` |
| Signer certificate | issuer `sigstore-intermediate`; SAN the `publish.yml` workflow on `refs/heads/main`; valid 01:51:59Z to 02:01:59Z |
| DSSE signature | verified with the certificate's key (OpenSSL) |
| Rekor | log index 4429609051, integrated 01:51:59Z (inside the certificate's validity); inclusion proof and signed timestamp present |
| Negative controls | a changed payload fails the signature; rc.3's digest does not have rc.4's as subject; an unknown digest has no attestation (not found) |
| Full Sigstore verification (`gh attestation verify`: chain to the trust root, Rekor proof) | see section 4 |

## 4. Full verification

`gh attestation verify` with GitHub CLI 2.107.0, the official release of `github.com/cli/cli`. **The owner
downloaded it** into a new temporary directory and checked its SHA-256 against the release's checksum file
(`OK`), as for rc.3. The installed CLI and the PATH were not changed. The image was read from the registry with a
temporary Docker configuration, deleted afterwards. The check covers the certificate chain to the Sigstore
public-good trust root and the Rekor transparency log.

Constraints:
- `--repo` this repository;
- `--signer-workflow` `publish.yml`;
- `--source-ref refs/heads/main`;
- `--source-digest b5bf6ea` (the operational workflow commit);
- `--cert-oidc-issuer` GitHub Actions;
- `--deny-self-hosted-runners`;
- `--predicate-type` SLSA provenance v1.

| Check | Result |
|---|---|
| Verification | **passed** (exit 0): 1 attestation, transparency-log timestamp verified (01:51:59Z) |
| Subject | `sha256:692a35f99de72fb46a61f6263b631b7d7dfdebd5c9e742830770d721e4a2c366`, the published digest |
| Certificate | issuer GitHub Actions; SAN `publish.yml` on `refs/heads/main`; source `b5bf6ea`; GitHub-hosted runner |
| Negative control | `--source-digest 505032b` (the candidate commit) **fails** (exit 1, expected `505032b…`, got `b5bf6ea…`): the provenance names the workflow commit, so the two identities stay apart, as designed |

## 5. EEF and finance

- Publication duration: build 5 min 25 s; publish 1 min 24 s after the approval (measured).
- Human interventions: tag authorization, `aws-publish` approval, merge of #83.
- Cost estimate: no list-price charge beyond ECR storage of one more image (cents per month; estimate).
- rc.1 to rc.3 records unchanged; equivalence stays **NOT SHOWN EQUIVALENT**.
