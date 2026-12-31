# Verification of a real provenance: v0.8.0-rc.7, pipeline image

2026-12-30, on the development machine. Read-only: the attestation is public and came from GitHub's API. No AWS operation, no publication.

**Result: accepted.** Verified with `sigstore` 4.6.0 against the public Sigstore instance: signature, certificate chain and transparency log.

| Field of the certificate or statement | Value |
|---|---|
| Subject | `pdr-images/pipeline`, SHA-256 `034a8cc8232d7d273447a1cfa93036e10b1d27ffdd5e2b17f88834d8cb930709` (the digest in `images/digests.json`) |
| Statement | `https://slsa.dev/provenance/v1` |
| Issuer | `https://token.actions.githubusercontent.com` |
| Workflow | `publish.yml` of this repository, `refs/heads/main` |
| Commit | `e9031c54957edb363b720bb589276182dd7e72bc` (the executing commit in the record) |
| Run | 51194161685, attempt 1 |
| Runner | hosted by GitHub |

Refused, as they must be: the same attestation with another workflow as the expected identity; with another branch; and with one changed digit in the digest.

**What this does not show.** The program used in operation is `tools/release/attestation.py`, which calls `gh attestation verify` on the manifest's bytes. It was not run: the CLI on this machine does not have the command, and the manifest is only in the registry. Reading it is an AWS operation, which was not authorized. That run is still required before the next publication (D-126), and rc.7 itself deploys nothing: its record has the old schema.
