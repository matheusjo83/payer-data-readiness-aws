# v0.8.0-rc.3: image publication and digest record (D-98 step 6)

Recorded 2026-12-15. Sanitized facts only. The artifacts and the run log are kept in an owner-only folder.

## 1. Tag and candidate identity

| Check | Result |
|---|---|
| Tag `v0.8.0-rc.3` (created by the owner) | points at X3 `d701c9d` |
| `main` after X3 | `a951831` (merge of #73): only records changed since X3, 8 files, all allowed by ADR 0011 |
| `candidate.py v0.8.0-rc.3 --campaign C1-smoke --from-tag` and `--publish --from-tag` | **admitted** (experimental candidate; never a release) |
| Workflows started by the tag push | `release` gate failed by design: it reads the records at the tag, where rc.3 is still `proposed`. `k6` failed on Grype findings in the upstream k6 image. `ducklake-stress` failed in the adapted stress steps. `equivalence` was still running when this was recorded. None of them is a required test of the candidate; the same four failed on the rc.1 and rc.2 tags (0.8-56) |

## 2. Publication (run 49428521400)

| Item | Result |
|---|---|
| Dispatch | `publish.yml` on `main` (`a951831`), release `v0.8.0-rc.3`, image `pipeline`. The owner approved `aws-publish` |
| `build` job (00:23:07 to 00:28:30 UTC) | identity check before any build; build with bases pinned by digest; offline smoke test; rebuild without cache with the same image ID; SBOM; Grype gate. All succeeded |
| Grype | blocking 0, waived 0, expired waivers 0 (High 104, Medium 101, Low 19, Negligible 77) |
| `publish` job (00:34:13 to 00:36:14 UTC, after the approval) | integrity before any credential; immutable push; scan gate; release tag; provenance; evidence. All succeeded |
| Digest | `sha256:826aa04db5bab03b63d8c2439f7cd18abf79ca74a32c43511d42fdd742a13e70`. It differs from rc.2's (`sha256:5d60baeb…`): the code differs, and no equality was assumed |
| Registry tags on the digest | `v0.8.0-rc.3` and `c-d701c9dd0b3e-49428521400` |
| Sanitizer report | no replacement needed |

**Two identities, kept apart:**
- **candidate code:** `d701c9d` (tag, pin and digest record);
- **operational workflow:** `a951831` (the executor in the digest record and the provenance source).

## 3. Digest, security and provenance validation (read only)

| Check | Result |
|---|---|
| Registry manifest | its SHA-256 equals the digest (`application/vnd.docker.distribution.manifest.v2+json`) |
| Repository | tag mutability `IMMUTABLE`, scan on push enabled |
| Registry scan | `COMPLETE`; Critical 0, High 17, Medium 11, Low 3 (same counts as rc.1 and rc.2) |
| Archive and SBOM | the archive's SHA-256 equals its checksum file and the record (`ea596fe8…`). The SBOM SHA-256 equals the record (`8482a6b4…`). The SBOM and identity are byte-equal in both jobs |
| Identity in the run | rc.3 authorized (D-98), pinned `d701c9d`, tag `d701c9d`, ancestor of the executing commit, record-only delta |
| Attestation (GitHub API) | one Sigstore bundle v0.3, in-toto statement, SLSA provenance v1, subject `pdr-images/pipeline` with the digest above |
| Provenance content | workflow `.github/workflows/publish.yml` on `refs/heads/main`, source commit `a951831`, invocation run 49428521400 attempt 1, GitHub-hosted runner, `workflow_dispatch` |
| Signer certificate | issuer `sigstore-intermediate`; SAN the `publish.yml` workflow on `refs/heads/main`; valid 00:36:09Z to 00:46:09Z |
| DSSE signature | verified with the certificate's key (OpenSSL) |
| Rekor | log index 4409829337, integrated 00:36:09Z (inside the certificate's validity); inclusion proof and signed timestamp present |
| Negative controls | a changed payload fails the signature; rc.2's digest does not have rc.3's as subject; an unknown digest has no attestation (not found) |
| Full Sigstore verification (`gh attestation verify`: chain to the trust root, Rekor proof) | see section 4 |

## 4. Full verification

`gh attestation verify` with GitHub CLI 2.107.0, the official release of `github.com/cli/cli`. **The owner
downloaded it** into a new temporary directory and checked its SHA-256 against the release's checksum file
(`OK`). The session's safety controls had stopped the same download by the agent. The installed CLI and the PATH
were not changed. The image was read from the registry with a temporary Docker configuration, deleted afterwards.
The check covers the certificate chain to the Sigstore public-good trust root and the Rekor transparency log.

Constraints:
- `--repo` this repository;
- `--signer-workflow` `publish.yml`;
- `--source-ref refs/heads/main`;
- `--source-digest a951831` (the operational workflow commit);
- `--cert-oidc-issuer` GitHub Actions;
- `--deny-self-hosted-runners`;
- `--predicate-type` SLSA provenance v1.

| Check | Result |
|---|---|
| Verification | **passed** (exit 0): 1 attestation, transparency-log timestamp verified (00:36:09Z) |
| Subject | `sha256:826aa04db5bab03b63d8c2439f7cd18abf79ca74a32c43511d42fdd742a13e70`, the published digest |
| Certificate | issuer GitHub Actions; SAN `publish.yml` on `refs/heads/main`; source `a951831`; GitHub-hosted runner |
| Negative control | `--source-digest d701c9d` (the candidate commit) **fails**: the provenance names the workflow commit, so the two identities stay apart, as designed |

## 5. EEF and finance

- Publication duration: build 5 min 23 s; publish 2 min 1 s after the approval (measured).
- Human interventions: tag, `aws-publish` approval.
- Cost estimate: no list-price charge beyond ECR storage of one image (cents per month; estimate).
- rc.1 and rc.2 records unchanged; equivalence stays **NOT SHOWN EQUIVALENT**.
