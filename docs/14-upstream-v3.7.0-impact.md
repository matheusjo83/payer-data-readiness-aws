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
