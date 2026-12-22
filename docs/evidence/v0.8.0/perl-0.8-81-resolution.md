# 0.8-81: the Debian perl Critical findings, investigation and proposed resolution

Recorded 2026-12-22, from local work only: no AWS call, no publication, no image pushed. Equivalence stays
**NOT SHOWN EQUIVALENT**. The resolution below is a **proposal** for the owner's approval in the rc.5 preparation
pull request. No vulnerability is waived, ignored or hidden, and the scan gate (`tools/security/scan.py`, D-37) is unchanged.

## 1. The findings

| | CVE-2026-151128 | CVE-2026-151129 |
|---|---|---|
| Component | Module::Load before 0.40 (`load_remote`, `autoload_remote`: code built from names and run with a string eval) | Module::Load 0.22 to before 0.40 (module names with repeated leading separators load a file outside `@INC`) |
| Debian packages (trixie, the images' base) | `perl`, `perl-base`, `perl-modules-5.40`, `libperl5.40` 5.40.1-6+deb13u1 | same |
| Grype | Critical, no fixed version, blocking in all four images | same |

## 2. Official fixes (read 2026-12-22, about 00:40 UTC)

- **Debian:** the security tracker lists both CVEs as vulnerable in bookworm, bookworm-security, trixie, forky and sid
  (bug 1157740). There is no DSA, no DLA and no fixed package version.
- **Upstream:** Module::Load 0.40 fixes both, in commits `bbffd45e84e2` (CVE-2026-151128) and `3caca1b990e6`
  (CVE-2026-151129) of the module's repository. No perl release that bundles 0.40 is named.
- **Backports:** none from Debian. A third-party distribution advisory patches CVE-2026-151128. It is not a Debian
  source, so it cannot be used for these images.

## 3. Where perl is in the images, and what uses it (measured)

| Image | Perl packages | Who depends on them at run time |
|---|---|---|
| pipeline | all four, from `postgresql-client` (through `postgresql-common`) and the base | `/usr/bin/psql` is `pg_wrapper`, a Perl script. The adapters run `psql` (the docker shim, `reset.py`); nothing else runs perl |
| api, dashboard | `perl-base` only (from the base, Essential) | nothing |
| legacy-db (local only, never published) | all four, plus `libjson-perl`, `libtext-*-perl` | the PostgreSQL client wrappers; the server and `docker-entrypoint.sh` do not use perl |

C1 pulls **only the pipeline image** (`Spec.images`). `publish.yml` publishes only pipeline and api. The `images` workflow
scans all four, and the release gate requires it.

## 4. Alternatives

| Alternative | Feasible now | Effort | Impact | Risks | Tests needed |
|---|---|---|---|---|---|
| A. Wait for the Debian fix | no fix exists, no date | none | rc.5 stays blocked | open-ended delay | rebuild, scan |
| B. Debian backport or upstream patch built into our own `.deb` | possible | high: rebuild perl from source, sign and pin our own packages | our own build of an Essential package | our build is no longer Debian's, so provenance gets weaker and the fix must be maintained until Debian ships one | full package tests, reproducibility |
| C. Module::Load 0.40 from CPAN over Debian's copy | possible | low | — | the scanner still sees the Debian package version, so the finding remains. Removing it from the report without removing the package would hide it, which is refused | — |
| **D. Remove every package of the perl source from the final images** | **yes** | **low** | the images no longer contain perl, a layer less on the pipeline image, about 85 MB smaller | an Essential package removed: `apt` and `dpkg` maintainer scripts no longer work in the image (never used at run time); inert Perl scripts of other packages stay (no interpreter) | build, configuration identity, smoke, SBOM, scan, the C1 workload under the ECS contract (R-1), reproducibility |
| E. Multi-stage runtime image without the client tools (psql from another stage) | possible | medium: copy psql and its libraries by hand | — | the copied files lose their package identity in the SBOM, so provenance gets weaker | as D, plus library completeness |
| F. Another base image (Alpine, distroless, Wolfi) | possible | high: Python wheels (musl), Java, the PostgreSQL client and the DuckDB extensions all change | every earlier image evidence and the equivalence baseline would need rework | compatibility (musl), a new supply chain | the full CI, the equivalence and regression suites, C1 again from scratch |

The k6 fix (images/k6, D-65) upgraded one package to a release the distribution had already fixed. Here no fixed
package exists, so that path does not apply.

## 5. Proposal: D, removal (proof of concept, measured)

- **`images/noperl.sh`** runs in a build stage as root.
  - It links each PostgreSQL client command that `pg_wrapper` serves (the Perl script) to its real binary in
    `/usr/local/bin`, which comes before `/usr/bin` on every image's PATH.
  - It purges every package of the `perl` source and the packaged Perl modules (`dpkg --purge --force-remove-essential
    --force-depends`).
  - It fails if a perl package or a `perl` binary is left.
- **One layer.** The image is `FROM scratch` plus `COPY --from=<that stage> / /`, so no layer keeps a removed file:
  the files are gone, not hidden under a later layer.
- **The same configuration.** For pipeline and api the final stage restates it in the Dockerfile. For dashboard and
  legacy-db (upstream's Dockerfiles, unchanged) `images/noperl_derive.py` writes it from the built image.
  `images/build.sh` then compares the perl-free image with the full stage on env, user, working directory,
  entrypoint, command, ports, volumes, health check, stop signal and labels, and fails on any difference.

| Check (local, amd64) | Result |
|---|---|
| `images/build.sh` (all four), configuration identity | pass |
| `images/smoke.sh` (offline, includes the 0.8-83 read-only checks) | pass, 57 s |
| SBOM (syft pinned by digest), packages | pipeline 195 → 191: only `perl`, `perl-base`, `perl-modules-5.40` and `libperl5.40` removed |
| `scan.py images` (Grype, the CI gate) | **pass on all four**. Pipeline: Critical 8 → 0, High 121 → 109. api: no Critical. dashboard and legacy-db: their earlier waivers only (streamlit's dependency, gosu; neither is perl), no perl finding |
| `perl` in any image | none; 0 packages of the perl source |
| Perl scripts left | 22 to 37 per image (`adduser`, `debconf`, `dpkg-reconfigure`, `pg_ctlcluster`...): inert without an interpreter; none is run by a step |
| R-1, the C1 workload with the perl-free pipeline and legacy-db images | 10 of 10 steps succeed ([R-1](r1-readonly-dbt.md)): `psql` through the link works |
| Reproducibility (rebuild without cache, the same image ID, as `publish.yml` requires) | pass for pipeline and api after one fix (section 6) |

The arm64 build, smoke and scan run in the `images` workflow (both architectures) on the pull request's branch
(`workflow_dispatch`) before the merge.

## 6. Reproducibility

- **First attempt (pipeline): different image IDs.** One file differed, `/var/cache/ldconfig/aux-cache`, rewritten
  by the purge's ldconfig trigger. The base stage already deletes it after `apt-get` for the same reason, so
  `noperl.sh` now deletes it too. api was reproducible from the start.
- **After the fix**, two builds each with the builder's cache pruned first:

  | Image | Build 1 | Build 2 |
  |---|---|---|
  | pipeline | `sha256:d1c200b91d23…` | the same |
  | api | `sha256:3ca27b01702a…` | the same |

  `publish.yml` makes the same check before any push.

## 7. What the owner decides

- Approve D as the resolution of 0.8-81. The images keep their Debian base and its provenance, minus the perl packages.
- 2027-01-05 stays the date to check for an official Debian fix. If one is published, the plain base can return
  through the same gate.
- E and F are not needed. They stay as recorded options, with no migration (the owner's instruction).
