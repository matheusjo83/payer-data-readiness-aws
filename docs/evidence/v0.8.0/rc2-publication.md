# v0.8.0-rc.2: image publication and digest record (step 2 and 3 of the D-96 package)

Candidate `v0.8.0-rc.2`, X2 `c331c789fbbff490563fecd169f8873f5cefbae1` (tag `v0.8.0-rc.2`).
Owner's authorization: the consolidated D-96 operational package, steps 1 to 7 (2026-12-14).
All figures are measured unless labelled otherwise. No account ID, ARN or endpoint is recorded.

## 1. Tag and candidate identity

| Check | Result |
|---|---|
| Tag `v0.8.0-rc.2` (created by the owner) | remote tag points at `c331c78` |
| `candidate.py v0.8.0-rc.2 --campaign C1-smoke --from-tag`, at `main` `0a48e3c` | **admitted** (experimental candidate; never a release) |
| Workflows started by the tag push (`release`, `k6`, `ducklake-stress`, `equivalence`) | `release` failed by design: it reads the records at the tag, where rc.2 is still `proposed` (ADR 0011 puts the authorization after X2); the other three are not required tests of the candidate. The same four failed on the rc.1 tag. Backlog 0.8-56. |

## 2. Publication (run 49187482014)

| Item | Result |
|---|---|
| Dispatch | `publish.yml` on `main` (`0a48e3c`), release `v0.8.0-rc.2`, image `pipeline`; the owner approved `aws-publish` |
| `build` job | identity check before any build; build with bases pinned by digest; offline smoke test; rebuild without cache with the same image ID; SBOM; Grype gate: all succeeded |
| Grype (High; blocking, waived) | 104; 0 blocking, 0 waived, 0 expired waivers |
| `publish` job | integrity before any credential; immutable push; scan gate; release tag; provenance; evidence: all succeeded |
| Digest | `sha256:5d60baebe749b79f5e4156e219e07f7e442a8ef2b87c2d141ee191c68d58f82b`. It differs from rc.1's (`sha256:15c1a61b…`): the code differs, and no equality was assumed |
| Registry tags on the digest | `v0.8.0-rc.2` and `c-c331c789fbbf-49187482014` |
| Sanitizer report | no replacement needed |

## 3. Digest, security and provenance validation (read only)

| Check | Result |
|---|---|
| Registry manifest | its SHA-256 equals the digest (`application/vnd.docker.distribution.manifest.v2+json`) |
| Repository | tag mutability `IMMUTABLE`, scan on push enabled |
| Registry scan | `COMPLETE`; Critical 0, High 17, Medium 11, Low 3 (same counts as rc.1) |
| Archive and SBOM | local SHA-256 of the downloaded artifacts equal to the record (`2545868f…`, `5eec004d…`); the SBOM and identity are byte-equal in both jobs |
| Identity in the run | rc.2 authorized (D-96), pinned `c331c78`, tag `c331c78`, ancestor of the executing commit, record-only delta |
| Attestation (GitHub API) | one Sigstore bundle v0.3, in-toto statement, SLSA provenance v1; subject `pipeline` with the digest above |
| Provenance content | workflow `.github/workflows/publish.yml` on `refs/heads/main`, source commit `0a48e3c`, invocation run 49187482014 attempt 1, GitHub-hosted runner, `workflow_dispatch` |
| Signer certificate | issuer `sigstore-intermediate`; SAN the `publish.yml` workflow on `refs/heads/main`; source commit `0a48e3c`; valid 00:57:45Z to 01:07:45Z |
| DSSE signature | verified with the certificate's P-256 key (OpenSSL) |
| Rekor | log index 4384235678, integrated 00:57:46Z (inside the certificate's validity); inclusion proof and signed timestamp present |
| Negative controls | a changed payload fails the signature; rc.1's digest is not the subject; an unknown digest has no attestation (HTTP 404) |
| Full Sigstore verification (`gh attestation verify`: certificate chain to the trust root, Rekor proof) | passed (section 4) |

## 4. Full verification

`gh attestation verify` with GitHub CLI 2.107.0, the official release of `github.com/cli/cli`. It was
downloaded on the owner's specific authorization into a new temporary directory, and its SHA-256 was
checked against the release's checksum file before extraction. The installed CLI and the PATH were
not changed. The image was read from the registry with a temporary Docker configuration, deleted
afterwards. The check covers the certificate chain to the Sigstore public-good trust root and the
Rekor transparency log.

Constraints: `--repo` this repository; `--signer-workflow` `publish.yml`; `--source-ref
refs/heads/main`; `--source-digest 0a48e3c`; `--cert-oidc-issuer` GitHub Actions;
`--deny-self-hosted-runners`; `--predicate-type` SLSA provenance v1.

| Check | Result |
|---|---|
| Verification | **passed** (exit 0): 1 attestation, Rekor timestamp verified |
| Subject | `sha256:5d60baebe749b79f5e4156e219e07f7e442a8ef2b87c2d141ee191c68d58f82b`, the published digest |
| Repository | `github.com/matheusjo83/payer-data-readiness-aws` |
| Signer workflow | `.github/workflows/publish.yml@refs/heads/main`, signer digest `0a48e3c` |
| Operational commit | source digest `0a48e3c2c4f558aaaf0d8d111698111ce381b171`, ref `refs/heads/main` |
| Runner, issuer, trigger | `github-hosted`; `token.actions.githubusercontent.com`; `workflow_dispatch`; run 49187482014 attempt 1 |
| Candidate identity `c331c78` | Not a field of the provenance, which names the executing commit, as for rc.1 (source `9274e46`, candidate `da0b69f`). Established by: the run's identity check before the build (`identity.json`: pinned `c331c78`, tag `c331c78`, ancestor of `0a48e3c`, record-only delta); the record's `commit`; the registry tag `c-c331c789fbbf-49187482014`; `candidate.py --from-tag` admitted |

Negative controls (each expected to fail; each failed):

| Control | Result |
|---|---|
| Candidate commit given as the source digest | refused: expected `c331c78`, got `0a48e3c` |
| rc.1's digest against rc.2's source commit | refused: expected `0a48e3c`, got `9274e46` |
| Another signer workflow (`campaign.yml`) | refused (certificate identity does not match) |
| Another repository | refused: no attestations found |

## 5. EEF indicators (step 2 and 3)

| Indicator | Value |
|---|---|
| Owner interventions | tag creation; `aws-publish` approval; authorization of the GitHub CLI download; merge of this record |
| Re-dispatches | 0 |
| Failures | 0 in the publication; the tag-triggered workflows failed by design (section 1) |
| Cost (estimate) | publication: about USD 0.00 (no AWS compute; inbound transfer free). ECR storage of a second image, about 0.36 GB, about USD 0.04 a month at USD 0.10 per GB-month, inside the guardrail estimate's `registry_gb = 2` line |
