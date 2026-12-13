# EEF on AWS: compatibility, adaptations and conformance (2026-12-13)

Record of [ADR 0012](../../adr/0012-eef-adoption.md). Everything here is offline. The example
document is a **FIXTURE**: every value is simulated, and none of it is evidence of an AWS run.

> **Superseded in part (ADR 0013, 2026-12-13).** The kit referenced below was a pre-release
> snapshot labelled 1.0.0. It differs from the published kit 1.0.0 (tag `eef-kit-v1.0.0`), which
> now replaces it. The lock is now `eef.lock`; the AWS platform schema moved into
> `eef/providers/aws/`. This record is kept as written, except for the lock link below. See the
> [reconciliation record](eef-kit-1.0.0-reconciliation.md).

## 1. Reference

| Item | Value |
|---|---|
| Source repository | `matheusjo83/payer-data-readiness-gcp` (read only, never modified) |
| Commit | `3db0f9a66d584476a3af6f732615ce0eaf44e78a` (`main`, A-14, PR #3) |
| Kit | `eef` 1.0.0, contract `pdr.cec/1.0`, 58 files, each SHA-256 checked against the kit's `KIT-MANIFEST.json` |
| Lock | `eef.lock.json` at #55 (replaced by [`eef.lock`](../../../eef.lock) under ADR 0013) |
| Source ADR | GCP ADR 0015, status `proposed` at that commit |

**Why this commit.** The GCP working tree was on a branch with uncommitted changes. The reference
is the merged commit on GCP's `main`, read with `git archive`, so nothing uncommitted was used.

## 2. Compatibility matrix: AWS Evidence Collector vs the EEF

| Element | EEF (kit 1.0.0) | AWS before (#54) | Result |
|---|---|---|---|
| Schema | `cec-v1.schema.json`, closed core | flat indicator records | **adapted**: the adapter writes `pdr.cec/1.0`; records kept under `platform.aws` |
| Versioning | `pdr.cec/MAJOR.MINOR`, compatibility rules | `pdr-evidence-contract 1.0.0` | **reused**: contract `pdr.cec/1.0`; AWS list renamed profile `pdr-aws-evidence-profile 2.0.0` (MAJOR: tighter rules) |
| Directory structure | provider's documents directory (any path) | `evidence/aws/<release>/<campaign>/<deployment_id>/` | **compatible**: kept; `results/eef/` added |
| Naming | snake_case fields; dotted lowercase metrics | dotted lowercase indicator names | **compatible**: indicator names become metric and configuration keys |
| Templates | `report.css`, `style.json`, `diagram-layout.json` | Markdown and CSV summaries | **reused**: `eef.core.report` renders HTML, MD, CSV and SVG; AWS summaries kept |
| Indicator definitions | sections (configuration, resources, lifecycle, tests, metrics, security, costs, cleanup) | 72 indicators | **mapped**: no shared meaning changed; details in §3 |
| Units | closed enum (`s`, `count`, `MiB`, `USD`, `h`, …) | free-text units | **mapped**: seconds → `s`, resources → `count`, hours → `h`, … Units with no EEF equivalent (days, lists) stay under `platform.aws` |
| Classification | 11 statuses | 6 classifications | **mapped one to one**: measured → observed, estimated → estimated, simulated → simulated, not_available → not_collected, not_applicable → not_applicable, inconclusive → partial |
| Financial methodology | cost kinds kept apart; billed pending until reconciled; no simulated estimate | estimate, cost guard, billed `not_available` | **reused**: envelope (D-72), estimate, provisional observation (cost guard), billed `pending`; a fixture estimate is a `hypothesis` |
| Sanitization | neutral rules plus a provider pack | `tools/security/patterns.py` | **reused, not duplicated**: the AWS pack *is* the repository table |
| Manifests | `eef.core.manifest` (sanitization per entry) | upstream `manifest.json` | **both**: the package keeps its manifest; `results/eef/MANIFEST.json` added |
| Checksums | SHA-256 per entry plus content digest | `SHA256SUMS` | **both**, each verified |
| Provenance | `provenance.sources` with SHA-256 | `provenance.json` (identities, digests) | **reused**: sources are the package's summary and stage records |
| Conformance criteria | K1–K8, `acceptance.md` 1–10 | collector tests | **reused unchanged**; result in §4 |
| Experimental equivalence | not defined in kit 1.0 | 1x equivalence (`tools/equivalence`, workload outputs) | **gap in the kit**: AWS keeps its own; candidate for a future kit version, proposed to the owner, not added here |
| Checkpoints | 13 | 6 phases, 9 stages | **mapped**: §3 |

**Divergences that need the owner.** None blocks adoption. Two are proposals for a later kit
version, not changes:
- experimental equivalence criteria;
- an `extensions` convention for collection profiles, so that every cloud publishes its indicator
  list the same way.

## 3. Checkpoints and indicators

| Checkpoint | AWS source |
|---|---|
| preflight | preflight stage record |
| lease_acquisition | `security.lease` |
| provisioning | deploy stage record (`provision.*`) |
| post_provision_inventory | `infra.observed.*` (inventory before removal) |
| effective_configuration | `infra.planned.compute`, `infra.planned.database` |
| execution_start | `orchestration.executions` |
| execution_sampling | `steps.results`, `performance.memory_peak_mb` |
| functional_tests | `quality.functional`, `smart.key_writer` |
| failure_recovery_tests | `not_applicable` in C1 (no fault injection; C3) |
| evidence_export_before_cleanup | export stage record |
| cleanup | destroy stage record, `cleanup.outcome` |
| post_cleanup_audit | audit stage record, `audit.result` |
| financial_reconciliation | `pending` (billing after the period, 0.8-05) |

**Indicator total, reconciled with the profile.** **72** in all:

| Tier | Count |
|---|---|
| c1-required | 58 |
| c1-complementary | 10 |
| c2 | 1 (FHIR validation) |
| c3 | 2 (CRD/DTR/PAS, latency) |
| future | 1 (database metrics) |

The earlier "9 complementary" left out one of the ten (all ten are listed in the
[collector record](evidence-collector.md) §3). No indicator was added or removed.

**No masking:**
- **Required indicators:** a required indicator is satisfied only by measured or estimated. No
  required indicator may be `not_applicable`; the record is refused, because none declares
  `not_applicable_when`.
- **Gaps:** `not_available` is always a gap. Every not_available, not_applicable or inconclusive
  record states its reason.
- **Missing values:** a measured record without a value becomes a reasoned gap.
- **Existing defect fixed:** `upstream.version` could be recorded as measured with no value. It
  now goes through the same rule.

## 4. Conformance result (offline, 2026-12-13)

```
python3 eef/conformance/run.py docs/evidence/v0.8.0/evidence-collector
K1 pass  K2 pass  K3 pass  K4 pass  K5 pass  K6 pass  K7 pass  K8 pass
provider documents checked: 1
```

| `acceptance.md` | AWS |
|---|---|
| 1. `run.py` exits 0 | yes, in CI (`checks` job) |
| 2. `provider.name` aws; cloud fields only under `platform.aws`, validated by its schema | yes, `aws-v1.schema.json` |
| 3. 13 checkpoints; not_collected and not_applicable with a reason | yes |
| 4. missing is `null` with a status, never 0 | yes |
| 5. test outcomes copied; a failure stays failed | yes (test) |
| 6. costs apart; billed pending until reconciled | yes (test) |
| 7. `eef.core.report` and an `eef.core.manifest` with clean entries | yes (both manifests verified) |
| 8. sanitizer pack covers AWS identifiers, with tests | yes (account ID, ARN, access key, RDS endpoint) |
| 9. diagrams through `eef.core.diagram` with the cloud's style | yes (`diagram-planned.svg`, neutral style, no icon) |
| 10. kit not modified | yes (SHA-256 test). The only addition under `eef/contracts/` is the AWS platform schema, which the kit's adoption guide assigns to the provider |

Tests: `tests/test_eef_aws.py`, 17 tests, registered in `tools/checks/required/eef-aws.json`.

**What conformance does not show:** that the collectors work against AWS. The parsers and the
history mapping are confirmed only in the authorized C1.

## 5. Example package

[Fixture](evidence-collector/fixture-aws/v0.8.0-rc.1/C1-smoke/smoke-01011000-fixture/results/eef/report.md).
It holds:
- `cec.json`;
- the report in HTML, Markdown and CSV;
- the SVG charts and diagram;
- `MANIFEST.json`.

The same directory keeps the AWS summaries. Its `experiment.collection_mode` is `simulated`, and
its classification says FIXTURE.

## 6. Costs and IAM

- **Cost:** none incremental. The adapter and the report run offline inside the existing report
  stage.
- **IAM:** no change. The catalogue lists the existing permission of each source.
- **Not proposed for C1:** `cloudwatch:GetMetricData` (0.8-38).

## 7. Limitations

- **Real runs:** offline conformance only; real collection is demonstrated in the authorized C1.
- **Retrospective documents:** none are built for v0.7.0 or O-1. Their evidence stays in its
  original form.
- **Kit limits:** no PNG or PDF (kit v1). The source ADR is still `proposed` in the GCP
  repository; a change there reaches AWS only through a new kit version and lock.
