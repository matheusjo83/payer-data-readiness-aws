# Image build reproducibility (A-81 review, 2026-12-11, offline)

**Measured locally:**
- Docker Engine 29.8.0 with the containerd image store;
- buildx 0.37.0;
- x86_64.

**Commit:** `349ba8e`, the head of the A-81 branch with W4.

Nothing was pushed or published, and no AWS call was made. No change to the images, to `images/build.sh` or to the `publish.yml` gate is made here. The fix below is a proposal.

## 1. Method

The `publish.yml` gate rebuilds without cache and requires the same image ID. Locally, the same check ran with two differences:
- **On a dedicated buildx builder** (`docker-container` driver), pruned before each build. This avoids the template's `docker builder prune --all`, which would delete the developer machine's whole build cache. The builder was removed afterwards.
- **The image ID is the manifest digest** under the containerd store. On the GitHub runner's classic store it is the configuration digest. Both change when any layer or the configuration changes.

## 2. Result with the current Dockerfiles: **not reproducible** (measured)

| Image | Build 1 | Build 2 | Same |
|---|---|---|---|
| pipeline | `sha256:b49a27c9…` | `sha256:e73619f5…` | no |
| api | `sha256:1e9eab7d…` | `sha256:0bbee6b4…` | no |

**The `publish.yml` gate fails closed, as designed.** The template therefore cannot be activated as it stands.

**Comparison of the two `docker save` outputs, layer by layer and file by file:**

| Source of difference | Where | Kind |
|---|---|---|
| File and directory modification times | every layer built by `RUN` or `COPY` (pipeline layers 4–14, api layers 4–10); the base layers are identical | metadata |
| Image configuration `created` | both images | metadata |
| `var/log/apt/*`, `var/log/dpkg.log`, `var/log/alternatives.log`, `var/cache/ldconfig/aux-cache` | pipeline, `apt-get` layer (5 files) | content with build time inside |
| `.pyc` files written at install (timestamp-based) | pipeline, 3,313 files of the pip layer; api, 204 files | content |
| `root/.cache/pip/http-v2/*` | pipeline, pip layer | content. Pip's HTTP cache is in the image despite `--no-cache-dir` |

**Why the pip cache is in the image (measured in the build log).** `dbt-core-experimental-parser` (an upstream requirement) has no wheel:
- pip builds it from its sdist;
- the isolated build environment fetches its build dependencies with a nested pip call, which does not receive the `--no-cache-dir` flag.

The image therefore also carries cache files, and **the build dependencies of that sdist are not pinned** (finding; upstream's requirements are not changed here).

## 3. Result with a candidate fix: **reproducible** (measured)

| Change (proposal) | For |
|---|---|
| `ARG SOURCE_DATE_EPOCH`, passed as the release commit's time | the configuration's `created` and history; `py_compile` then writes hash-based `.pyc` files |
| `--output type=docker,rewrite-timestamp=true` (BuildKit) | file times clamped to `SOURCE_DATE_EPOCH` |
| `ENV PIP_NO_CACHE_DIR=1` | the nested pip calls write no cache |
| remove `var/log/apt`, `var/log/dpkg.log`, `var/log/alternatives.log`, `var/cache/ldconfig/aux-cache` after `apt-get` | build-time logs |

| Image | Build 1 | Build 2 | Same |
|---|---|---|---|
| pipeline | `sha256:ded34ffc…` | `sha256:ded34ffc…` | **yes** |
| api | `sha256:6c7ad609…` | `sha256:6c7ad609…` | **yes** |

Build times on this machine: pipeline 141 s and 188 s; api 58 s and 26 s.

Applying the fix needs a decision, because it changes the image contents:
- no logs;
- no pip cache;
- hash-based `.pyc` files.

It also needs the `images/build.sh` change and the smoke and scan gates rerun. The gate stays as strict as it is: rebuild without cache, same ID.

## 4. What the fix does not cover (limits)

- **Reproducible in time, not only run to run.**
  - `apt-get update` reads the current Debian archive, so a later rebuild can install newer package versions. A Debian snapshot pin would close this.
  - The sdist's build dependencies are fetched unpinned at build time.

  Both were stable between the builds here, minutes apart. Over days they are a hypothesis.
- **One machine and one architecture.** The arm64 build and the GitHub runner's classic store were not measured.
- **Not a security result.** Reproducibility supports the provenance claim; it does not replace the SBOM, the scan or the provenance attestation.
