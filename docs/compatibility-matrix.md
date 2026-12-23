# Compatibility matrix

How each upstream area maps to this project, per upstream version. **Confirmed** means read in the
source or documentation of a released tag. **Planned** means listed in the upstream backlog and not
released: nothing planned is assumed to arrive as planned. Upstream `main` is never consumed.

Active integration: AWS **v0.8.0 in development** on upstream **v3.10.0** (D-74, D-110).
Historical baseline: AWS **v0.7.0** and candidate **v0.8.0-rc.7** on upstream **v3.9.0** (D-68).
See [upstream.lock](../upstream.lock) for image digests, tool pins and earlier versions, and
[document 18](18-upstream-v3.10.0-impact.md#7-implementation-log-and-differences-d-110) for the differences between the two.
The older tables below document the history through v0.6.0.

## Released baseline, active integration and proposed convergence

| Area | AWS v0.6.0 released | AWS v0.7.0 local integration | Phase 12 convergence proposal |
|---|---|---|---|
| Source revisions | Upstream v3.7.0 `d2769990b8111a81a1b0d5be6f34f877a3569c25`; AWS tag at `b010cb1b3fd16d88d1d796b9a62582c2fe1cd91e` | Upstream v3.9.0 `7920c4dc87def9495260f6d7a12c0d84548b59f4`; AWS evidence anchor `a9f09e3201dac09695928cb50ce40853a47bee47` | v3.10.0 released 2026-12-11 (`659ffa0`), assessed in [document 18](18-upstream-v3.10.0-impact.md). D-74 (approved 2026-12-11): C1 stays on v3.9.0, and adoption follows after C1 and before C2 |
| dbt models and mappings | Model revision is the upstream pin; 73 models per the v0.6.0 impact assessment | Tracked `dbt/models` and `fhir/view_definitions` have the same combined checksum as v3.7.0 (below); adapter patch 0002 preserves upstream's 100 DuckLake retries | Record upstream's fixture, model, profile and mapping versions once validated |
| FHIR validation | FHIR R4 4.0.1, CARIN BB 2.1.0, Da Vinci PDex 2.1.0; validation selection from upstream `fhir/validate.py` | Same package pins; upstream adds security, traceability and persistence checks | Reuse upstream pre-publish validation, independent post-publish auditing and incremental checks |
| Images and databases | Digest-pinned bases in lock at tag; HAPI v8.12.0-2 on H2; PostgreSQL major 16 for legacy and catalog | Same HAPI image; Patient Access HAPI, Provider Access HAPI and publish state use separate databases on the PostgreSQL 16 catalog stand-in with verified TLS. Runtime image digests and SBOM per build | Freeze exact image digests and record actual PostgreSQL and wal2json versions before comparing runtime evidence |
| Dependencies | DuckDB 1.5.6, dbt-core 1.12.5, dbt-duckdb 1.11.0, Splink 5.0.0, psycopg 3.3.6, Synthea v4.0.0, HL7 validator 6.10.4 | Same pins in the lock; upstream requirements checksum below; adapter dependencies are tracked in `images/pipeline/requirements.txt` and `tools/requirements-dev.txt` | Capture dependency deltas at the approved pin |
| Seeds and fingerprints | Default seed 42 for legacy and PBM generation and the 1x scale benchmark; keep Synthea settings, change-batch seed and clock with each run | Same seed policy. Compare `fingerprint.json` with the reference and its repeat control. Scale adds upstream's initial fingerprint and exact post-change inputs and state | Keep matching synthetic datasets at 1×, 10× and 30× with recorded seeds, fingerprints and per-access results |
| Evidence and criteria | Four 1x equivalence cases in run 48182766686; run 48193710766 found no v3.6.0 → v3.7.0 regression | 1x CI and scale on x86_64 and arm64; compare Gold, canonical FHIR outputs, CDC, datasets, step outcomes and functional checks with a repeated reference. Compare v3.7.0 → v3.9.0 on both reference and adapted paths. See [§9 of the impact assessment](15-upstream-v3.9.0-impact.md#9-implementation-log-v070-local-d-68) for run-specific results | Define acceptance from the released auditor and fixture suite; report negative cases and incremental recovery separately from performance |
| Known differences and pending work | A-52 test proxy only; A-53 derived k6 digest pending; C3 blocked | Key delivery uses task-scoped Secrets Manager and init containers under D-69; `smart_auth` and `access_audit` verified functionally; AUDIT-02 container-count wording is constrained in comparisons. Real ECS/RDS behavior pending | Local design only. Assess reference auditor, evidence formats, resource demand and cost before proposing a cloud campaign |

Checksums reproduced in both pinned upstream checkouts, using tracked relative
paths from the checkout root:

- `git ls-files -z -- dbt/models fhir/view_definitions | xargs -0 sha256sum | sha256sum` gives
  `ef4a5d8bcedb99b8c8242ccc9d8a61c20c612e3b5205b0848774f0f918186af3`.
- `sha256sum requirements.txt` gives
  `39e191ad4c219965e745fc5f2e7f7f3455fd39ae8b9c3fa28cc35b86eab4e00b`.

Run 48385992389 at `a9f09e3` recorded these `fingerprint.json` aggregate digests
for reference and adapted respectively:

| Case | Reference | Adapted |
|---|---|---|
| CI arm64 | `bdf6d6e44c47f07e068bc2714f59e015107adfb22f555af9b979df58a1837e65` | Same |
| CI x86_64 | `30342fb71e018482dfdea973fb29ccdef4aadc2f276de2b562e9cb65b9d4cacf` | Same |
| Scale arm64 | `50af6aba80cf52635d594b7d4c4f6bf5bfd56fb8229bf12d94edf80fda95c965` | Same |
| Scale x86_64 | `d1c117f0b91a2a24db9a5e97477e0d822b37cffb7250ffad5075c85d58991976` | `6319d83c85d8b4a69f36e8acdecdb8955a0bf76818a03eaf1fbf732980518e90` |

Scale x86_64's Synthea AllergyIntolerance file differed within upstream's
observed variation. Exact initial scale data, change parameters and post-change
legacy state matched in both scale cases. Matching CI input fingerprints
coexisted with unexplained CI report differences on both architectures.

The local cache can contain reports from earlier releases. Use the exact run
and artifact metadata before quoting a fingerprint as baseline evidence.

## Historical mappings

| Area | v3.5.0 (previous pin, confirmed) | v3.6.0 (pinned, confirmed at `0f8e3d0`) | After v3.6.0 (planned) | AWS component | AWS release that integrates it | Infrastructure redesign if it changes? |
|---|---|---|---|---|---|---|
| Runtime dependencies | `requirements.txt`, `docker-compose.yml` | Both unchanged (byte-identical) | — | Pipeline, API, dashboard and legacy-db images | v0.5.0 (rebuilt from the new source only) | No |
| Legacy source and CDC | Postgres 16 + wal2json; slot with `max_slot_wal_keep_size=1GB`; peek/advance with LSN watermark; change batch picks rows with Postgres `random()` | No schema change (no `make reset`). The scale benchmark's change batch is repeatable: `--seed` and `--as-of`, rows taken in a fixed order, a synthetic clock (`make change-batch-test`). `make changes` and `cdc-check` still use the wall clock and are unseeded | — | RDS PostgreSQL 16 parameter group; DSN from Secrets Manager | v0.3.0 (adapter), v0.5.0 (repeatable batch in the comparison) | No: the batch is a workload input |
| Slot drill | `pg_switch_wal()` + `CHECKPOINT` as superuser | Unchanged | — | Adapter drill: `pg_logical_emit_message`, `CHECKPOINT` only if permitted (R-02; verified locally) | v0.3.0 | No |
| DuckLake lakehouse | Postgres catalog, Parquet on a local path | `ingestion/lakehouse.py` and `dbt/profiles.yml` unchanged: the two build-time patches (D-33) apply unchanged (checked with `patch --dry-run`); the object storage proposal is not adopted | — | Catalog on RDS; Parquet on S3 or task storage (ADR 0005) | v0.3.0 | No: `LAKEHOUSE_DATA_PATH` is the interface |
| dbt models and tests | v3.5.0 rules version | Terminology check joins on (system, code) (8.2); SQL on FHIR compiler, one `json_extract` per path step, same output (8.3); identity evaluation tables `identity_eval_metrics`, `identity_pr_curve` (8.4); first-name guard, day-month swapped birth date level, birth-year blocking (8.6), dedupe first-name guard (8.7), birth date guard and review reason `birth_date_disagrees` (8.11); seed `first_name_nicknames_public.csv` | — | Unchanged workload in the pipeline image | v0.5.0 | No: the image changes, not the infrastructure |
| Splink thresholds and quality gates | As in v3.5.0 | Decision thresholds (`member_xref`, `pbm_duplicate_pairs`), dbt variables and the numeric limits of the identity gates (`assert_identity_match_quality.sql`, `scale_check.py`) identical to v3.5.0; the models' comparisons and blocking changed (row above). Identity gates still fail at 10x and 30x, by design | — | Never modified here | v0.5.0 | No |
| Public-names scenario | — | New, optional (8.5, upstream ADR 0003): `NAMES=public`; derived tables committed; the SSA and Census sources are downloaded by hand only to verify them (SHA-256 pinned) | — | Not in the campaign plan (original names, as upstream's reference); its inputs would be staged only if adopted | Not planned | No |
| Terminology inputs | CMS ICD-10-CM (SHA-256 pinned), FDA NDC (weekly, unpinned) | Unchanged inputs; the benchmark records the ISO week of the code system releases (`terminology_week`); FHIR validation counts a code of a system tx.fhir.org cannot resolve as unverified, not as an error | — | Pre-staged in the input bucket, one NDC snapshot per campaign | v0.3.0 | No |
| Synthea | v4.0.0, base population | Unchanged; the generator writes `data/synthea/settings.json` for the evidence packages | — | Pre-staged jar; generation task | v0.3.0 | No |
| Scale benchmark harness | `docker compose` reset, `docker stats`, `wait4`, `pg_ls_waldir()`; SQL names the databases `payer_legacy` and `lakehouse` | Same Docker calls (`compose`, `exec ... psql`, `stats`, `volume rm`) plus three in `scripts/evidence.py`, found by the 1x run, not by the assessment: `psql -v ON_ERROR_STOP=1` (accepted by the shim since v0.5.0), `docker version` and `docker inspect` (refused on AWS, where no Docker exists; upstream records those facts as empty); new `--seed`, `--names`, `--stage`; one evidence package per factor; the `pipeline_ref` input (a pipeline of another ref on the same data) in the workflow | — | Benchmark execution framework with AWS adapters (shim: one psql variable accepted in v0.5.0) | v0.3.0 (framework), v0.5.0 (options, packages) | No: the framework records facts; the format is versioned |
| Evidence package format | Not in v3.5.0 | Released (8.1, upstream ADR 0002, `scripts/evidence.py`): facts with provenance, logs sanitized, `REPRODUCE.md`, `LIMITATIONS.md`, `SHA256SUMS`, nested packages verified in turn; `make evidence-verify` | — | AWS facts in an outer package with upstream's packages nested unchanged, replacing the v0.4.0 sidecar (D-41) | v0.5.0 | No |
| Quality history | Snapshots and CI artifacts | Archive branch `quality-history` (8.0, upstream ADR 0001); `dq-history` reads it | — | Stays in GitHub; AWS runs emit snapshots | v0.5.0 | No |
| HAPI FHIR | v8.12.0-2, embedded H2, republished in full | Unchanged | HAPI at scale and H2 vs PostgreSQL (9.0) | One ECS task, H2 kept | v0.6.0 | Possibly: a HAPI database would add an RDS instance (a module input, not a redesign) |
| Bulk Export jobs | In memory, deleted on restart | Unchanged | Persistent jobs (9.1) | Task-local; documented as lost on task stop | v0.6.0 | Possibly: persistence may need storage the task mounts |
| Consent and revocation | Group-level revocation | Unchanged | Individual revocation (9.2) | No AWS-specific behavior | v0.6.0 | No |
| API load testing | None | None | k6 benchmark (9.3) | Load task inside the VPC | v0.6.0 (method), v0.8.0 (run) | No |
| PAS notifications | Outbox in the legacy DB, backoff | Unchanged | State machine (9.5) | Outbox on RDS | v0.6.0 | No |
| SMART authorization server | Project server; key and tokens in memory; no TLS | Unchanged | Comparative ADR and changes (10.1) | Not redesigned here; follows the upstream ADR | v0.7.0 | Possibly: a persistent key (Secrets Manager or KMS) or a separate identity service |
| Conformance suites | HL7 validator + tx.fhir.org | Unchanged (validation counting fix above) | Inferno spike (10.3) | Egress to tx.fhir.org | v0.7.0 | No |
| Orchestration | Airflow 3 DAGs (30-minute refresh, manual full refresh, 5-minute slot monitor) | Unchanged | — | Step Functions + EventBridge Scheduler, same tasks and retries (ADR 0003) | v0.3.0 | No |
| CI | GitHub Actions `ubuntu-24.04` | Scale workflow inputs `stage`, `pipeline_ref`, `terminology_week`, `seed`, `names`, `terminology_equivalence_ref`; `Quality history archive` workflow | — | This repository's own workflows | v0.4.0, v0.5.0 (seed and as-of in the equivalence suites) | No |

## Upstream v3.7.0 (released AWS baseline at `d276999`)

Only the areas v3.7.0 changed; every other row of the table above holds for v3.7.0 (measured in
the diff, [14](14-upstream-v3.7.0-impact.md) §2 and §3).

| Area | v3.7.0 (confirmed) | AWS component | AWS release | Infrastructure redesign? |
|---|---|---|---|---|
| Legacy source and CDC | New table `mbr_p2p_rvk`, captured by CDC (9.2); `make reset` needed | RDS PostgreSQL 16; the slot gate's CDC condition requires every table of the loader's list | v0.6.0 | No |
| dbt models and tests | 70 to 73 models, 304 to 319 tests, all for item 9.2; no identity model changed | Unchanged workload in the pipeline image | v0.6.0 | No |
| Bulk Export jobs | Persisted in the legacy database, schema `bulk_export` (9.1); survive a gateway restart | Schema on the legacy RDS instance; the application role already owns the database (measured: `CREATE` on the database is needed even if the schema exists) | v0.6.0 | No |
| Consent and revocation | One member's Payer-to-Payer consent, schema `p2p_consent` (9.2) | Legacy RDS instance; Provider Access gateways take `LEGACY_PG_DSN` (same security group path) | v0.6.0 | No |
| PAS notifications | Prior authorization state machine in the gateway (9.5) | Outbox on RDS, unchanged | v0.6.0 | No |
| HAPI FHIR | H2 kept as default; PostgreSQL variant measured at 10x and 30x (9.0, `make scale-api`, not a step here) | One ECS task, H2, 1x only (A-49) | v0.6.0 | Not at 1x; a HAPI database would add an RDS instance (a module input) |
| Failure checks | `make fhir-failure-check` (9.4): legacy database stopped and started, Provider Access FHIR server off the network and back, gateway killed during an export (9.1) | Shim maps `stop`, `start`, `kill`, `inspect` and `network` to the services backend; RDS stop and start through `failures.py` (fake cloud only); FHIR outage through a proxy in the test profile only (D-65, D-66) | v0.6.0 | No: the API task keeps one task (D-65) |
| API load testing | k6 benchmark (9.3, `grafana/k6:2.4.0` by digest), a report, not a gate | Load task inside the VPC; derived k6 image with zlib upgraded (D-65), C3 blocked until a validated digest | v0.6.0 (method), v0.8.0 (run) | No |

## Known upstream limitations carried over

These are upstream properties, documented upstream, that the AWS port inherits and does not fix
(fixing them would duplicate upstream work or change semantics). As of v3.6.0, with v3.7.0's changes noted:

- The SMART server keeps its signing key, codes and refresh tokens in memory, has no revocation,
  introspection or TLS; the member login is simulated.
- Bulk Export jobs live in memory; a gateway restart loses running and finished jobs (fixed in
  v3.7.0: persisted in the legacy database).
- HAPI runs on embedded H2 and is republished in full on every publish; the FHIR APIs are not run
  at scale (v3.7.0: H2 fails at 10x and 30x, PostgreSQL holds 30x; H2 still the default).
- The identity quality gates fail at 10x and 30x (v3.6.0: linkage recall 91.8% and 80.0% in the
  original scenario; with public names the linkage gate fails at 10x and 30x on 2 and 9 wrong
  links). By design, recorded as results, not relaxed.
- The full build's peak memory at 30x is 9.7 GB (v3.6.0, from 8.5 GB in v3.5.0), against a DuckDB
  limit of about 11 GB on a 16 GB runner.
- The benchmark records the containers' CPU, not the dbt process's.
- The NDC directory is not pinned upstream; tx.fhir.org can change its answers without a code change.
- The legacy image uses the moving `postgres:16` tag and an unpinned wal2json package (this
  repository pins the base by digest).
- `$bulk-member-match` answers synchronously; no X12 278; one service per PAS request.
- One DuckLake catalog commit conflict was observed upstream in four local 1x runs (cause not established).

Not verifiable before an authorized campaign (stated in the release notes): real IAM permissions,
OIDC federation, resource creation and destruction, billing data, the watchdog against real APIs.
