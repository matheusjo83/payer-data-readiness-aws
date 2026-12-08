# Base image renewal check (D-46, former A-38), 2026-12-08

Measured 2026-12-08: registry metadata only (`docker buildx imagetools inspect <tag>`, and the
Docker Hub tag API for the push date); no image pulled into a deployment, no AWS call.

| Tag | Pinned digest (upstream.lock, 2026-12-07) | Digest the tag resolves to on 2026-12-08 | Tag last pushed | Change |
|---|---|---|---|---|
| `python:3.12-slim` | `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` | `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` | 2026-11-28T05:07:04Z | none |
| `postgres:16` | `sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a` | `sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a` | 2026-11-26T22:07:36Z | none |

**Result: no newer base image exists; the renewal changes nothing today.** The pins of 2026-12-07
were already the latest publication of both tags. The 27 High findings per image that Debian has
fixed ([v0.4.0 scans](../v0.4.0/scans.md)) stay until the official images are rebuilt upstream
(Docker Official Images rebuild on their own schedule, not on each Debian security update);
fixing them inside this project's images (`apt-get upgrade` at build time) would be a different
change, not proposed here. The waivers keep their expiry dates.

**Sequence of D-46.** Step 1 (new images) produced no new image. Step 2 (the v3.5.0 equivalence
with the images of step 1) is therefore already measured: equivalence run 48005422504 (commit
8c22a4c) used these same digests and was equivalent in all four judgments
([reports](../v0.4.0/equivalence-scale-arm64.md)). The stop condition of D-46 is not met; step 3
(upstream v3.6.0) proceeds.

What each digest covers, so that "passes with the new images" is not read more widely than it is:
`postgres:16` is the base of the adapted side's legacy database and catalog in the equivalence
runs (`tools/equivalence/bootstrap.sh`) and of the `pdr-legacy-db` image; `python:3.12-slim` is
the base of the `pdr-pipeline`, `pdr-api` and `pdr-dashboard` images, which the `images` workflow
builds, smoke-tests and scans on both architectures. The equivalence runs execute the pipeline on
the runner's Python, and upstream's reference side builds from the moving tags, as upstream does.
