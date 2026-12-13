# Block O-2: preparation (offline, 2026-12-13)

O-2 publishes the candidate image `v0.8.0-rc.1` (pipeline) through `publish.yml`. This record holds
the offline preparation and the two real blockers found while preparing it. Nothing here runs
against AWS or GitHub settings.

## 1. Blocker 1: image builds were not reproducible. Fixed in this change (measured)

**Why it blocked.** `publish.yml` rebuilds without cache and requires the same image ID. With the
Dockerfiles on `main`, two builds differ
([A-81 review](build-reproducibility.md), section 2), so the gate fails closed.

**Change.** This applies the candidate fix measured in the A-81 review, section 3:
- **Commit time.** `images/build.sh` passes `SOURCE_DATE_EPOCH`, the commit time (`git log -1 --format=%ct`).
  The Dockerfiles declare it. It sets the image's `created` time, and pip then writes hash-based
  `.pyc` files.
- **File times.** The output is written with `rewrite-timestamp=true`, which clamps file times to
  `SOURCE_DATE_EPOCH`.
- **No pip cache.** `PIP_NO_CACHE_DIR=1` keeps the nested sdist build from leaving a pip cache.
- **No build logs.** The pipeline image no longer keeps the `apt` and `dpkg` logs or the
  `ldconfig` aux-cache.
- **Dedicated builder (new finding).**
  - On this machine, Docker's default builder (the `docker` driver, with the containerd image
    store) refuses `rewrite-timestamp`: "exporter option "rewrite-timestamp" conflicts with
    "unpack"" (measured).
  - The reproducible images are therefore built on a dedicated `docker-container` builder,
    `pdr-build`, whose BuildKit image is pinned by digest.
  - `publish.yml`'s rebuild prunes that builder's cache, instead of `docker builder prune --all`,
    which would not touch that builder's cache.
- **Unchanged.** The dashboard and legacy-db images, which are upstream's Dockerfiles, are not
  published and are unchanged.

**Measured (2026-12-13).**
- Setup: this machine (amd64), `pdr-build` pruned before every build, commit time
  2026-12-12 23:36:27Z.
- The offline smoke test passed afterwards (21 ok).

| Image | Build 1 | Build 2 | Same |
|---|---|---|---|
| pipeline | `sha256:52f7f2c1…` (172 s) | `sha256:52f7f2c1…` (172 s) | **yes** |
| api | `sha256:9861fed3…` (34 s) | `sha256:9861fed3…` (19 s) | **yes** |

**Effect on the image contents.**
- The image has no build logs and no pip cache.
- Its `.pyc` files are hash-based.
- File times are the commit time.

The application files and the installed packages do not change.

**Not covered (hypotheses, unchanged from A-81).**
- **Over time.** `apt-get update` reads the current Debian archive, and the sdist's build
  dependencies are fetched unpinned. Reproducibility over days is therefore a hypothesis; within
  one publish run, where both builds are minutes apart, it was stable here.
- **The GitHub runner.** It is not measured. The runner creates `pdr-build` itself, on its own
  Docker.

## 2. Blocker 2: a candidate cannot name the commit it runs on. Decided: option (a), [ADR 0011](../../adr/0011-candidate-identity.md), implemented

**Finding (from reading, not from a run).**
- `publish.yml` runs only on `main`. It requires:
  - the release tag at `HEAD`;
  - that `release-gates.json`, **read from that same checkout**, pins the candidate to
    `GITHUB_SHA`.
- The operational `campaign.yml` has the same requirement through
  `candidate.py --commit "$GITHUB_SHA"`, and requires that `images/digests.json` names the same
  commit.
- A commit cannot contain its own hash. So the authorization (status `authorized`, `commit`) and
  the run's `HEAD` can never be the same commit.
- As written, every candidate run is refused. It fails closed, but it can never pass.

**Alternatives.**

| | Design | For | Against |
|---|---|---|---|
| (a) **recommended** | **Ancestor pin with a records-only delta.** The pinned commit must be an ancestor of `HEAD`, and the tag must point at it. Between the pinned commit and `HEAD`, only a fixed list of record paths may change: `release-gates.json`, `docs/05-approvals.md`, `images/digests.json`, `docs/**`. `publish.yml` builds from the pinned commit (tag checkout) and reads the authorization from `main`. | The authorization lives on `main` after the code it authorizes. The built and deployed code is exactly the pinned commit, provably, through the path check. | `candidate.py` and both templates change; new tests. |
| (b) Authorization outside the repository (environment variable or approval comment) | — | No self-reference. | It moves the authorization out of the reviewed repository, against D-40's model. |
| (c) The tag's commit carries a placeholder; the gate trusts the tag | — | Small. | The tag itself is the only binding, and it is mutable unless the ruleset exists. Weaker. |

**Decision (owner, 2026-12-13): option (a).**
- Recorded in [ADR 0011](../../adr/0011-candidate-identity.md).
- Implemented offline:
  - `tools/release/candidate.py`: `--from-tag`, `--head` and `--publish`; the ancestor condition,
    the records-only delta with a meaning check per record, and the five identities;
  - `publish.yml`: the check runs on HEAD, the build runs from the tag's commit, and the digest
    record's `commit` is the code's commit, with `executor` apart;
  - `campaign.yml`: the gate step and full history;
  - `check_repo.py`: the campaign path accepts the A1b copy until O-3, or the reviewed
    operational copy.
- `tests/test_candidate_identity.py` replays the full sequence in a temporary git repository:
  pin, authorize and activate `publish.yml`, tag, digest record, O-3 activation. It also exercises
  every refusal on its own.
- The candidate `v0.8.0-rc.1` stays `proposed`, and `v0.8.0` stays `blocked`.
