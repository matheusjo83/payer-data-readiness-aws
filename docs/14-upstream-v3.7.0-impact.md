# Upstream v3.7.0 impact assessment (AWS v0.6.0)

Status: **approved (D-64, 2026-12-08)**, A-47 to A-51 as recommended, with the conditions recorded in
D-64; implementation log in §9. Pin v3.7.0 at `d2769990b8111a81a1b0d5be6f34f877a3569c25`. No deploy,
AWS spend USD 0.00. Figures are labelled measured (by upstream or here), estimate or hypothesis.

## 1. What was read

- Upstream v3.7.0, tag `v3.7.0`, commit `d276999`, released 2026-12-08 ("Phase 9: the FHIR API in
  operation"), read at the tag in a read-only clone (`.build/upstream-v3.7.0`, not committed);
  upstream `main` not consumed. Its release notes, `CHANGELOG.md`, `docs/results.md` (Phase 9) and
  the diff from v3.6.0: 13 commits, 44 files, +2,295 / -144 lines.
- This repository at v0.5.0 (`91633b5`): adapters, docker shim, patches, equivalence and
  regression harnesses, Terraform modules, cost model.

## 2. Release notes review (upstream's items, as released)

| Item | What upstream released | Measured by upstream |
|---|---|---|
| 9.5 | Prior authorization state machine in the gateway | CI checks |
| 9.1 | Bulk Export jobs persisted in the legacy database (schema `bulk_export`), so they survive a gateway restart | CI checks |
| 9.2 | One member's Payer-to-Payer consent: a new legacy table `mbr_p2p_rvk` (captured by CDC), a `p2p_consent` schema in the legacy database, new dbt models (`stg_legacy__p2p_revocations`, `cdc_current__mbr_p2p_rvk`, `fhir_p2p_consent_revocation`) | CI checks |
| 9.0 | HAPI at 10x and 30x, H2 against PostgreSQL (`make scale-api`, optional input of the scale workflow; default `none`) | H2 fails at 10x and 30x (out of memory); PostgreSQL holds 30x: 2.53 M resources in 109 min, 21.9 GB, servers' peak 2.9 GB. Decision on HAPI's database left by upstream to Phase 10 |
| 9.4 | Failure matrix (`make fhir-failure-check`, now in upstream's CI): expired token, six exports at once, duplicates, the legacy database stopped and started, the Provider Access FHIR server off the network and back | CI checks |
| 9.3 | FHIR API benchmark with k6 (`make fhir-perf`, image `grafana/k6:2.4.0` pinned by digest; workflow `perf`): a report, not a gate | Base volume: Patient Access p50 21-62 ms; Provider Access p50 about 890 ms (about 15 times slower, uncached reads of attribution and consents) |

Operational notes from upstream: `make reset` needed (new table); the Provider Access gateways need
`LEGACY_PG_DSN`; payer clients re-registered (`Group.cruds`); HAPI still in memory (H2): a restart
empties it; the authorization server is still a demonstration (Phase 10).

## 3. Impact on what exists (measured here unless stated)

- **Patches.** `0001` and `0002` apply unchanged to v3.7.0 (`git apply --check`, measured).
- **Database adapter.** `ensure_legacy_schema` runs upstream's init scripts, so `mbr_p2p_rvk`
  comes with them. New: the gateway creates the schemas `bulk_export` and `p2p_consent` in
  `payer_legacy` at start (`CREATE SCHEMA IF NOT EXISTS`, `fhir/gateway/export_jobs.py`): on RDS the
  application role needs `CREATE` on the database (hypothesis: the role created by the database
  adapter has it as the database owner; to check with the integration test).
- **Networking.** The Provider Access gateways now connect to the legacy database. All ECS tasks
  share one security group whose PostgreSQL egress reaches the RDS group (measured in the
  Terraform module): no network change expected.
- **CDC.** One more captured table; the slot gate (D-58) and the CDC capture digest
  (`cdc_capture.json`) cover it without change (they read every `legacy_*_changes` table).
- **Docker shim (AWS mode).** `fhir-failure-check` calls `docker stop/start` on the legacy
  database container and `docker inspect` / `docker network disconnect|connect` on the Provider
  Access FHIR server. The shim routes `stop/start` to the services backend but refuses `inspect`
  and `network` (measured in `docker_shim.py`): the adapted side would fail this step.
  `scale-api` uses `docker compose -f ... -f docker-compose.hapi-postgres.yml`, `docker stats`,
  `docker inspect --size` and `docker exec psql` into a HAPI database container: refused too.
  `fhir-perf` uses `docker run` (k6): refused.
- **Equivalence harness.** `tools/equivalence/run.py` replays upstream's CI sequence; v3.7.0 adds
  `fhir-failure-check` before `fhir-validate-all`, and `fhir-validate-all` validates two more
  Payer-to-Payer messages. The scale sequence is unchanged (`api` defaults to `none`).
- **Regression harness.** New dbt models and a changed `cdc_latency.sql`: the lineage
  (`lineage.json`) and the explanations (`explained.json`) are per version pair and are rebuilt
  for v3.6.0 → v3.7.0 under the criteria of D-48 and D-52 to D-58. Identity models are not changed
  by v3.7.0 (measured in the diff).
- **Images and inputs.** New image `grafana/k6:2.4.0` (digest pinned by upstream); the HAPI-on-
  PostgreSQL variant uses `postgres:16`, already pinned. No new data input.
- **Architecture and cost.** The campaigns run the APIs at 1x (C3), where H2 holds (upstream
  measured 1x on H2: complete, servers' peak 2.15 GB). The monthly projections with continuous
  APIs assume H2; at 10x or 30x H2 fails (upstream, measured).

## 4. Compatibility matrix (to update on adoption)

HAPI row: v3.7.0 keeps H2 as default and adds a measured PostgreSQL variant; the decision is
upstream's (Phase 10). Failure checks and the k6 benchmark are new rows. Bulk Export and consent
state move to the legacy database.

## 5. Sizing (estimate)

No change to the pipeline task (v3.7.0 does not change the data pipeline's steps). The API stack
at 1x is unchanged in kind; the k6 load task of C3 already exists in the cost model. A HAPI database
(alternative B of A-49) would add an RDS instance and about 22 GB at 30x (upstream's figure),
not priced here unless chosen.

## 6. Local regression and 1x comparison

As for v0.5.0: the equivalence (adapted against upstream, both architectures, with
`fhir-failure-check` in the CI sequence once the shim supports it), and the cross-version
regression v3.6.0 → v3.7.0 with classes E, T, Q, R, the slot gate and the CDC capture digest.

## 7. Not verifiable without AWS

The failure checks against real RDS and ECS (stopping an RDS instance takes minutes; cutting a
task off the network has no Docker equivalent), the k6 load against the services, and everything
already listed for v0.5.0.

## 8. Decisions requested

| ID | Question | Alternatives | Recommendation |
|---|---|---|---|
| A-47 | Adopt upstream v3.7.0 (`d276999`) as the v0.6.0 baseline? | A: adopt now; B: wait for a later upstream release | **A**: patches apply unchanged, and v0.6.0's scope (persistence, Bulk Export, consent, load) is what v3.7.0 released. Move the pin and the gate's commit when the items start; also update the CLAUDE.md authorization line, still at "v0.1.0–v0.4.0" |
| A-48 | How the adapted side runs upstream's failure checks (9.4) | A: extend the shim, locally only (`inspect`, `network` to the services backend, as `stop/start` already are), AWS mapping deferred; B: A, plus a failure adapter for AWS (stop and start of the legacy RDS instance, the network cut as a security group change on the FHIR task), tested offline against the fake cloud, verified only in the smoke test, as the slot drill adapter (D-28); C: declare the step an environment failure on the adapted side | **B**: the equivalence needs A anyway; the AWS mapping changes what the check measures (minutes for RDS stop and start), so it is designed and tested like the slot drill rather than left for the campaign. C hides a whole item |
| A-49 | HAPI's database in the AWS profiles | A: keep H2 (upstream's default), the APIs at 1x as planned; B: HAPI on RDS PostgreSQL now; C: a PostgreSQL container in the API task | **A**: upstream left the decision to Phase 10 (not to be pre-empted, CLAUDE.md); H2 holds 1x, the only factor the campaigns run the APIs at. Record that the APIs at 10x and 30x need PostgreSQL (upstream's measurement) and revisit with upstream's Phase 10 |
| A-50 | The k6 benchmark (9.3) | A: pin and scan the k6 image like the other bases (`upstream.lock`, Grype), map `fhir-perf` to the C3 load task later; not in the equivalence (upstream's CI does not run it, a report not a gate); B: run it in the equivalence too | **A** |
| A-51 | Regression v3.6.0 → v3.7.0 | Same harness and criteria as v0.5.0 (D-48, D-52 to D-59), lineage and explanations rebuilt for the new pair; new relations as new in head with their item | Accept |

## 9. Implementation log (v0.6.0, D-64)

- **Pin (A-47).** `upstream.lock` at v3.7.0, full SHA `d2769990b8111a81a1b0d5be6f34f877a3569c25`
  (release 2026-12-08T15:02:23Z, Latest, not a draft or prerelease; `main` pointed at the tag); v3.6.0
  moved to `previous_pins`. Both patches apply unchanged; the 58 staged inputs verify against the
  v3.7.0 sources with 0 mismatches. `release-gates.json` v0.6.0 `in_progress` with the commit;
  CLAUDE.md authorizes v0.1.0 to v0.6.0, still with no deploy and AWS spend USD 0.00.
- **Lineage (A-51).** `git diff v3.6.0 v3.7.0 -- dbt/` changes no identity model, so class E is
  empty for this pair (`lineage.json`: changed and descendants empty) and an identity relation that
  differs between v3.6.0 and v3.7.0 is a regression (class R) rather than an expected difference.
  The class E machinery stays tested on the v3.5.0 to v3.6.0 lineage as a fixture. Upstream
  published no identity figures for v3.7.0; the base run (v3.6.0's pipeline) is still checked
  against v3.6.0's, and the head must equal the base.
- **k6 image (A-50).** `grafana/k6:2.4.0` resolved here to the digest upstream pinned
  (`sha256:d41bb79c…`, index for amd64 and arm64), added to `upstream.lock`.
- **Explanations (A-51).** `explained.json` rewritten for v3.6.0 to v3.7.0: the v3.6.0 entries
  (identity figures, EOB net, evaluation models and checks, the nickname seed, the new
  `quality_runs` columns) removed, kept at tag v0.5.0; the measurement, storage and count rules
  kept, their causes stripped of v3.6.0 claims. New, from the diff and measured with `dbt ls` on
  both tags: 70 to 73 models and 304 to 319 tests, all for item 9.2, none removed; four relations
  new in head (`bronze.legacy_mbr_p2p_rvk_changes`, `silver.stg_legacy__p2p_revocations`,
  `silver.cdc_current__mbr_p2p_rvk`, `gold.fhir_p2p_consent_revocation`). Entries the regression
  run shows to be needed are added only after reading the difference and its cause.
- **CDC check with `mbr_p2p_rvk` (A-51).** The slot gate's CDC condition now requires every run
  of the pinned release to have captured each table its loader lists (`ingestion/cdc_legacy.py`
  `TABLES`, read from `.upstream`; missing list = missing evidence, gate fails), so
  `legacy_mbr_p2p_rvk_changes` is checked on every v3.7.0 run, with the same content between
  them. The base (v3.6.0's pipeline, nine tables) is compared exactly on the tables both have;
  only the table and the exact item the release adds are left out of that comparison, each named
  with its cause (`cdc_new_in_head`, `exact_new_in_head`); an undeclared one fails.
  `snapshot.py` leaves the gateways' state schemas (`bulk_export`, `p2p_consent`, like
  `pas_notify`) out of the dataset digests.
- **Failure checks, local (A-48).** `fhir-failure-check` is in the equivalence's CI sequence
  (upstream's order: after `fhir-prior-auth-check`) and a `pdr-step` step. The shim maps, on the
  aws platform only: `docker stop|start payer-legacy-db` to `failures.py`
  (`PDR_LEGACY_DB_CONTROL=docker:pdr-eq-legacy` in the isolated environment: the container that
  plays RDS); `docker inspect --format '{{json .NetworkSettings.Networks}}'` and `docker network
  disconnect|connect --alias fhir-server-provider` of `payer-fhir-server-provider`, exactly as
  upstream issues them, to the services backend. Any other `inspect` or `network` call is
  refused. The failure and the recovery are upstream's own assertions (503 with Retry-After
  during the outage; the export completed, a new one accepted and completed, after it), unchanged.
  `compose.adapted.yml` gives `fhir-gateway-expiry` the legacy DSN, as v3.7.0's Compose file does.
- **Database outage on AWS, fake cloud only (A-48).** `failures.py` `rds:<instance>`:
  StopDBInstance and StartDBInstance, each waited for (stopped, available) so the call returns as
  `docker stop|start` does; refused unless the instance carries this project's and deployment's
  tags. Validated against moto (`tests/test_failures.py`, in the CI job with moto). Not verified:
  whether real RDS stops and starts within upstream's own waits (120 s for the database to answer
  after the start returns, 180 s for the export); RDS stop and start usually take minutes
  (hypothesis). Needed before the smoke test, not done (IAM is a protected scope): the role of the
  task that runs the check needs `rds:StopDBInstance`, `rds:StartDBInstance`,
  `rds:DescribeDBInstances` and `rds:ListTagsForResource` on the legacy instance.
- **FHIR server outage on AWS: the approved mapping does not apply (A-48, open).** §8 proposed
  the network cut "as a security group change on the FHIR task". The API family is one
  multi-container task (docs/11 §3.6, A-24): its containers share one network namespace and reach
  HAPI on localhost, which no security group filters. Alternatives in §10.
- **New schemas (A-48), measured, negative.** Provisioning `bulk_export` and `p2p_consent`
  beforehand, owned by the application role, does not spare it `CREATE` on the database:
  PostgreSQL 16 checks that privilege before it looks for the schema, so the gateway's
  `CREATE SCHEMA IF NOT EXISTS` fails with "permission denied for database" even when the schema
  exists. Not new: `pas_notify` (since v3.5.0) has the same statement, and the application role
  has owned the legacy database since v0.3.0 (bootstrap.sh, the `rds` module). v3.7.0 asks for no
  new privilege. Kept as a test (`tests/integration/test_gateway_schema_privileges.py`): both
  outcomes, so a change in PostgreSQL or in upstream's DDL shows.
- **HAPI (A-49).** H2 at 1x only; `scale-api` (10x, 30x) is not a step. Upstream's failure check
  never restarts HAPI (it disconnects it: a restart empties H2); the local mapping does the same.
  Any AWS mapping that restarts HAPI must republish and check the republish before the recovery
  is declared (§10).
- **k6 (A-50).** The images workflow makes an SBOM of the pinned k6 image and runs the same Grype
  gate on it, in a step of its own; the report stays out of the equivalence; `fhir-perf` is not a
  step until C3 is authorized. Measured locally on 2026-12-08: **1 Critical**, zlib 1.3.2-r0
  CVE-2026-4738 (fixed in 1.4-r0), 32 High: the gate fails on it with no waiver. Decision in §10.
- **k6 after D-65 (A-53).** No waiver. The k6 scan left the images workflow (its gate covers the
  images v0.6.0 builds) for a workflow of its own, `k6`: job `upstream` scans upstream's digest,
  kept in `upstream.lock` for reproduction, and fails while the Critical is there, so it stays
  visible; job `derived` builds `images/k6` and runs the same gate. No official fixed image of k6
  2.4.0 exists (Docker Hub, 2026-12-08: `2.4.0`, `v2` and `latest` pushed 2026-11-12, `2.4.0`
  still at upstream's digest), so the derived image is upstream's digest with `apk upgrade zlib`
  alone. Measured locally (amd64): the package lists differ by `zlib-1.3.2-r0` to `zlib-1.4-r0`
  only; `/usr/bin/k6` byte-identical (SHA-256 `ae93e9a5…`), `k6 v2.4.0 (commit/dd9395906d)`;
  user, working directory and entrypoint the base's; Grype: 0 Critical (31 High, 27 Medium, 8 Low,
  1 Unknown, against 1, 32, 27, 8, 1). A first attempt, `apk add --upgrade "zlib=1.4-r0"`, also
  upgraded musl (1.2.6-r2 to r3): the workflow's check (only zlib may differ) caught it, and the
  Dockerfile upgrades zlib alone and asserts its version. Still open for C3: the derived image has
  a local image ID only (the build fetches the Alpine index, so it is not reproducible to the
  byte); a validated digest needs a registry push, which C3's authorization covers. C3 stays
  blocked until then (D-65).

- **Missed by this assessment (negative result, kept):** item 9.1's check in
  `fhir/provider_api_check.py` kills the gateway (`docker kill payer-fhir-gateway`) while an export
  runs, then starts it. §3 did not list the call; the shim refused it (exit 2) and the adapted
  `fhir-provider-api-check` failed in equivalence run 48167405921 on both architectures (two
  checks of "export jobs: restart"; the reference side passed). The shim now sends `kill` without
  options to the services backend, like `stop`/`start`, and refuses it with options or without a
  backend. An inventory of every `docker` call in the pinned upstream found no other unmapped one
  (`evidence.py`'s `inspect` and `version` predate v3.7.0; `scale_api.py` and k6 are not steps).
- Input staging: HTTP 429 from a public host failed the inputs job of three runs on 2026-12-08
  (the input cache key changes with `upstream.lock`). `tools/inputs/stage.py` now retries 429,
  502, 503 and 504 at most five times (Retry-After honoured, at most 120 s a wait); every input is
  still verified against its pin or lock.

- Equivalence run 48175672274 (commit caa8daa, measured): steps the same on both sides; the scale
  suite equivalent on both architectures; the outage proxy proof passed on both (cut closed the
  open connection, three new requests unanswered, 0 connections to HAPI while cut, 200 after open,
  HAPI neither restarted nor republished). Regression 48176207606 on the same commit: passed.
  The ci suite NOT SHOWN EQUIVALENT on two values of item 9.1's restart check:
  - the per-file values of "after the restart: its files served, the same bytes": keyed by URLs
    that carry the random job ID, their bytes differing between two upstream runs too; excluded in
    `volatile.json` with that evidence, the check's own verdict still compared (true on every side).
  - `export_expiry.restart.state_at_kill`: `accepted` on both adapted runs, `in-progress` on the
    two reference, two control and the earlier reference run. **Not excluded.** Upstream's check
    accepts both and reads the state right after the POST, racing the gateway's runner claiming
    the job; `attempts` is 2 on every side, so every job was claimed before the kill and run again.
    Hypothesis, not measured: the adapted gateway reaches the legacy database through the host's
    published port (as the task would reach RDS) where the reference reaches it on the Compose
    network, delaying the claim. `snapshot.py` now records each export job's claim delay
    (`export_jobs.json`, not compared) so the next run measures it on each side; the decision on
    this value follows that measurement.
  - **Measured, run 48182766686 (commit 3423bd1): the hypothesis is refuted (negative result,
    kept).** The adapted gateway claims export jobs faster, not slower: median claim delay of the
    24 single-run jobs 8 ms adapted against 12 ms reference on x86_64, 7 ms against 10 ms (control
    12 ms) on arm64; the restarted job about 0.5 to 0.65 s on every side. And `state_at_kill`
    varies between upstream runs: `accepted` on both reference runs, `in-progress` on the arm64
    control; adapted `in-progress` on x86_64, `accepted` on arm64. The earlier 2-of-2 against
    0-of-5 split was chance on a race of about 10 ms. Not excluded: the comparison sees it vary
    between upstream runs.
- Equivalence run 48182766686 (commit 3423bd1; the x86_64 control job rerun once after the
  runner's Docker build daemon failed, `rpc error ... EOF`, before any step ran): **EQUIVALENT**
  on all four (ci and scale, x86_64 and arm64), no unexplained difference; the outage proxy proof
  passed on both architectures.

## 10. Open points of the implementation (for the owner's decision)

| ID | Question | Alternatives | Recommendation |
|---|---|---|---|
| A-52 | The FHIR server outage of the failure check on AWS (the security group mapping of A-48 B does not apply to one multi-container task) | A: run the Provider Access HAPI as its own ECS service in the API family, reached through ECS Service Connect; the outage becomes a security group change, as Docker's network disconnect (no restart, no republish); B: keep one task; the outage stops the HAPI container through a restart policy and ECS Exec, then republishes and checks the republish before recovery (A-49); upstream's check expects the same data back, so the mapping must hold the reconnect until the republish is verified; C: no AWS mapping; that group of the check runs only in the isolated environment | **A**: the only one that keeps what upstream's check measures (the server out of reach, its data intact) without a republish in the middle; it changes the API family's layout (two task definitions, Service Connect) and needs its own design note before code. Validated offline and against the fake cloud only, like the rest |
| A-53 | The Critical finding in the pinned k6 image (zlib CVE-2026-4738) | A: waiver for `image:k6` (zlib 1.3.2-r0, this ID only), reason "load generator, not built or deployed, not in the data path; run only in C3, which is not authorized", owner the repository owner, expiry 2027-03-08 or C3's authorization, whichever first; B: pin a newer k6 image with the fix, against upstream's pin (the benchmark tool then differs from upstream's); C: rebuild k6 with the zlib upgrade (a modified image) | **A**, with the re-check at C3's authorization: nothing runs k6 before then, and the benchmark stays upstream's. B or C if C3 is authorized before upstream renews its pin |

## 11. Design note: the Provider Access FHIR outage through a local proxy (A-52, D-65)

Status: **approved (D-66) and implemented**, test profile only; evidence in "Implementation"
below. Local and free CI only; no network change, no deploy, nothing on AWS.

**Purpose.** Upstream's failure check takes the Provider Access HAPI server out of the gateway's
reach and expects: before, an export and a read succeed; during, a new export and a read answer
503 with `Retry-After`; after, the server is reachable again and an export completes. It
disconnects the container from the Docker network precisely so that HAPI is not restarted (H2
keeps its data in memory). On the API task (one multi-container task, A-24, kept by D-65) there is
no network between the gateway and HAPI to cut. A proxy in between, in the test profile only,
gives the same three phases with HAPI untouched. **What it shows:** the application's reaction to
an unreachable FHIR server. **What it does not show:** a network failure on AWS (security groups,
tracked connections, ENIs); that is not claimed.

**Shape.**

- A TCP proxy, a small Python program (standard library, asyncio) in the API image, run as one
  more container of the API task **only when the task definition is rendered with the test
  profile**; the default profile has no proxy and the gateway talks to HAPI as today.
- In the test profile the Provider Access gateway's `UPSTREAM_FHIR_URL` points at the proxy
  (`http://localhost:<proxy port>/fhir`), which forwards to HAPI (`localhost:8080`). Upstream's
  code is unchanged; only that variable, which upstream's Compose file already sets per service.
- Two states. `open`: forward. `cut`: close every established connection (both directions, so no
  connection survives the cut, unlike a security group change) and refuse new ones. Switching is
  idempotent and reported (state, connections closed, time).
- Control on loopback only (a Unix socket in a volume shared inside the task), so nothing outside
  the task can reach it and no port is opened in any security group. The failure check, in the
  test profile, then runs **inside the API task** (one-off container of the same task definition
  family) rather than in a batch task, for the same reason.
- Shim mapping, `PDR_FHIR_OUTAGE_CONTROL=proxy:<socket>`: `docker inspect --format '{{json
  .NetworkSettings.Networks}}' payer-fhir-server-provider` answers one placeholder network;
  `docker network disconnect <it> payer-fhir-server-provider` sets `cut`; `docker network connect
  --alias fhir-server-provider <it> payer-fhir-server-provider` sets `open`. Unset: as today
  (local engine passthrough, or refused).

**Validation (local, then free CI), before any AWS use.**

1. Unit tests of the proxy: forwarding byte for byte, `cut` closes established connections and
   refuses new ones, `open` restores, repeated switches.
2. The adapted equivalence side with the proxy in front of the Provider Access HAPI (a Compose
   override of the test profile): upstream's `fhir-failure-check` passes all its "FHIR server
   down" assertions through the proxy mapping, its other groups unchanged.
3. HAPI untouched, checked by the run: the container's start time and restart count equal before
   and after; the Provider Access server's resource counts equal before and after; no publish
   step between them. A failed check is a failed run.
4. The default profile unchanged: without the test profile the rendered API task definition has
   no proxy container and the gateway's `UPSTREAM_FHIR_URL` points at HAPI (Terraform test with
   mocks).

**Alternatives kept out.** ECS Service Connect with a separate HAPI service (D-65: changes the
architecture, and a security group change may not drop tracked connections); restarting HAPI
(empties H2: a republish in the middle changes what the check measures).

**Implementation (D-66).**

- `adapters/pdr_adapters/outage_proxy.py`: the proxy (asyncio, standard library). `cut` aborts
  both sides of every established connection and closes the listener; `open` listens again on the
  same address. Counters: connections accepted, connections opened to the upstream, those opened
  while cut (must stay 0), connections closed at a cut, cuts, opens. Control: Unix socket, its
  directory created or tightened to 0700 and refused if another user owns it, the socket 0600,
  each control connection's peer checked with `SO_PEERCRED` to be the proxy's own user.
- Shim: `PDR_FHIR_OUTAGE_CONTROL=proxy:<socket>`; upstream's `inspect` gets the placeholder
  network `pdr-outage-proxy`, its `network disconnect` cuts, its `network connect --alias
  fhir-server-provider` opens; no Docker call reaches the engine, so HAPI is never stopped.
- Local test profile: `tools/equivalence/compose.outage-proxy.yml` (python:3.12-slim at the locked
  digest, read-only, the runner's user, control directory of the runner's, mode 0700, port on
  loopback), added to `fhir-up` by `run.py` when the variable is set; `bootstrap.sh` sets it for
  the adapted side. The Provider Access gateway's `UPSTREAM_FHIR_URL` is the proxy; nothing else
  changes.
- Proof: `tools/outage/drill.py`, run by `run.py --around fhir-failure-check=...` on the adapted
  side of the ci suite (not a step, not compared; `hooks.json`), then judged by its own step of
  the equivalence workflow, artifact `outage-proxy-<arch>`. Conditions as in "Validation" above,
  every one required.
- ECS: `modules/ecs` `test_profile` (default false) adds the `fhir-outage-proxy` container to the
  api family only: not essential, no port mapping, loopback, user 10001, read-only root, the
  control socket on its own task volume. `terraform test` with mocks: the default profile has no
  proxy container and no control volume; the test profile has exactly one proxy, on api only. The
  API image carries the proxy (`/opt/pdr/outage_proxy.py`, smoke-tested). The gateway's
  `UPSTREAM_FHIR_URL` in the task is set when the API family becomes multi-container (A-24, smoke
  test design); not done here.

**Measured locally (2026-12-08, amd64)**, against upstream's HAPI image at its locked digest and
the proxy in containers of their own (upstream's failure check itself not run here: its shim
calls replayed, its report stubbed):

- Through the shim, upstream's three calls cut and reopened the proxy; HAPI's container id, start
  time and restart count (0) and its resource counts (3 patients) the same before and after.
- Explicit cut: a connection with an answered request was closed by the cut (`closed: 1`, the
  client read end of stream); three new connections, each with a request, got no answer; the
  proxy opened **0** connections to HAPI during the cut; after `open` a new request was answered
  (200). **Negative result, kept:** from the host, the new connections were not refused: Docker's
  port publisher accepts the handshake and then closes it, finding nothing behind it. The drill
  therefore requires "no answer" (refused or closed without a byte) and judges "never reached HAPI"
  by the proxy's count, not by the refusal. On the task's loopback, and from the gateway's
  container, nothing accepts the handshake.
- Control: the drill does not pass when it should not: with HAPI restarted between `before` and
  `after` (a restart the test made on purpose), the start time changed and the counts went from 3
  to 0, and conditions 2 and 4 failed.
- Unit tests (`tests/test_outage_proxy.py`, `tests/test_docker_shim.py`): byte-for-byte
  forwarding (200 KB), the cut closing an open connection on both sides, three new connections
  refused with the upstream's accept count unchanged, recovery, idempotent switches, socket and
  directory modes, a peer of another user refused with nothing switched, a foreign-owned
  directory refused, the run.py hooks outside steps.json and failing the run.
