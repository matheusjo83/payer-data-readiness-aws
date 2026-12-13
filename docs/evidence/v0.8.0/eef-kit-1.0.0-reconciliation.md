# EEF kit 1.0.0 (published): reconciliation with the AWS EEF work (2026-12-13)

Record of [ADR 0013](../../adr/0013-eef-kit-1.0.0-published.md), approved under D-92. It follows
the GCP [handoff](https://github.com/matheusjo83/payer-data-readiness-gcp/blob/eef-kit-v1.0.0/docs/35-eef-kit-adoption-handoff.md)
§7. Everything here is offline: no network beyond reading the public release, no credentials and
no AWS call. The example package is a **FIXTURE**, not evidence of an AWS run. Figures are
measured on this machine unless labelled otherwise.

## 1. Release verified

| Item | Value | Check |
|---|---|---|
| Release | `eef-kit-v1.0.0` in `matheusjo83/payer-data-readiness-gcp`, published 2026-12-13T02:10:54Z, not a draft or pre-release | GitHub API |
| Tag | annotated, pointing to commit `b232b6da9ec3f31c4f8627e51d98df1e13272df4` | GitHub API (tag object) |
| `eef-kit-1.0.0.tar` | 358,400 bytes, SHA-256 `70718580dc69b2d28c3659f6094426a7eb27850d141d4e6fcf8534206805e7ad` | `sha256sum -c` OK; equal to the owner's value and to the handoff |
| Listing | relative paths only (`README-KIT.txt`, `KIT-MANIFEST.json`, `eef/...`), regular files | `tar -tvf` before extraction |
| Release `KIT-MANIFEST.json` | the same `files` list as the manifest inside the tar (64 entries); `tar.sha256` equals the digest above | handoff §3 check, "manifest OK" |
| Every shared file | SHA-256 equal to its manifest entry, 64 of 64 | `sha256sum -c` |
| Kit, contract | `1.0.0`, `pdr.cec/1.0` | manifest, `eef/VERSION` |

The tar was downloaded into a new, empty scratch directory outside the repository and was never
executed from there. Integrity is not authenticity: the digest is the one published with the
release and given by the owner.

## 2. Inventory before change (handoff §7.1)

| Group | Component | Path | Action |
|---|---|---|---|
| (a) kit shared parts | contract, core, templates, synthetic fixtures, conformance, provider template | `eef/{VERSION,__init__.py,core,contracts,templates,fixtures/synthetic,conformance,providers/__init__.py,providers/_template}` | **replaced** by the published kit, unchanged |
| (a) | kit manifest | `eef/KIT-MANIFEST.json` → `KIT-MANIFEST.json` | **moved** to the root (K9 reads it there) and replaced by the published one |
| (a) | kit governance and licence | `eef/GOVERNANCE.md`, `eef/LICENSE` | **added** with the kit; the repository's `LICENSE` is unchanged |
| (a) | lock | `eef.lock.json` → `eef.lock` | **renamed**, kit format (GOVERNANCE §5) |
| (b) adapter | records → `pdr.cec/1.0` | `eef/providers/aws/collectors.py` | kept, unchanged |
| (b) | sanitizer pack (from `tools/security/patterns.py`) | `eef/providers/aws/patterns.py` | kept, unchanged |
| (b) | catalogue | `eef/providers/aws/catalog.py` | kept, unchanged |
| (b) | diagram style | `eef/providers/aws/style.py` | kept, unchanged |
| (b) | platform schema `platform.aws` v1 | `eef/contracts/platform/aws-v1.schema.json` → `eef/providers/aws/contracts/platform/aws-v1.schema.json` | **moved**, content unchanged (§4) |
| (b) | AWS validation of `platform.aws` | `eef/providers/aws/platform.py` | **added**: kit validator, then the AWS schema |
| (b) | adapter version | `eef/providers/aws/__init__.py` | **added**: `ADAPTER_VERSION = "1.0.0"`, `REQUIRES_KIT = "1.0"` |
| (b) | Evidence Collector (collection in the campaign stages) | `tools/evidence/collector.py` | kept; validation now through `platform.validate` |
| (b) | collection profile | `tools/evidence/aws-profile.json` | 2.0.0 → **2.0.1**: lock path only |
| (c) retrospective builders | — | none in this repository | nothing to keep. A retrospective document for the A1b and O-1 runs is not proposed here (§7) |
| (d) evidence and documents | fixture package (profile 2.0.0, snapshot rendering) | `docs/evidence/v0.8.0/evidence-collector/fixture-aws/` | **kept unchanged**; conformant under kit 1.0.0 (§3) |
| (d) | EEF adoption record (ADR 0012) | `docs/evidence/v0.8.0/eef-aws.md` | kept; note at the top and the lock link corrected |
| (d) | Evidence Collector record, C1 go/no-go | `evidence-collector.md`, `c1-go-no-go.md` | kept; go/no-go row 12 now says K1–K9 |
| (d) | ADR 0012 | `docs/adr/0012-eef-adoption.md` | unchanged (accepted records are not rewritten); superseded in part by ADR 0013 |

No component was duplicated. There is still one collector, one sanitizer table, one exporter,
one manifest generator and one lock.

## 3. Conformance (K1–K9)

```
python3 -I eef/conformance/run.py eef/fixtures/synthetic/valid docs/evidence/v0.8.0/evidence-collector
K1 pass  K2 pass  K3 pass  K4 pass  K5 pass  K6 pass  K7 pass  K8 pass  K9 pass
provider documents checked: 5        (conformance.json: kit 1.0.0)
```

The five documents are four kit synthetic documents, including `aws-minimal.json`, and the AWS
fixture's `cec.json`. The AWS validator (`eef.providers.aws.platform.validate`) accepts the fixture
document too.

**Unit tests:**
- `python3 -m unittest discover -s tests`: all pass (results in the work log).
- `tests/test_eef_aws.py` has 22 tests, 5 of them new:
  - the lock names the published release and this adapter;
  - K9 refuses a modified shared file, an added shared file and a stale lock (on a temporary copy);
  - the fixture passes kit and AWS validation;
  - the AWS schema still refuses a malformed extension that the placeholder would accept;
  - the recorded `aws-minimal.json` divergence.

## 4. Conflicts found in kit 1.0.0

A trial on a disposable worktree came first: the published kit with the AWS layout as it stood.
It was then removed.

| # | Finding (measured) | Effect | Handling here | Proposal to the source |
|---|---|---|---|---|
| K-1 | K9 lists `eef/contracts/` as shared and fails on any added file there: `file added to a shared part: eef/contracts/platform/aws-v1.schema.json`. The adoption guide (§2) lists `contracts/platform/<cloud>-v1.schema.json` among the provider's files. `eef.core.contract.platform_schemas()` loads only `eef/contracts/platform/` | a provider schema can live nowhere the core reads | schema in `eef/providers/aws/contracts/platform/`; the AWS validator applies it after the kit's | either the core also loads `eef/providers/<cloud>/contracts/platform/`, or the kit ships `aws-v1` (the placeholder says "until that repository publishes v1") |
| K-2 | With `aws-v1` where the core reads it, the kit's `aws-minimal.json` fails K2 and K5: `platform.aws` lacks `schema`, `profile`, `phase`, `required_complete`, `indicators`, and has `account_ref`, `note` | a provider schema makes the kit's own fixtures fail | the kit applies its placeholder; a test records the divergence and will fail when a kit release aligns them | align `aws-minimal.json` with `platform.aws` v1 in the release that ships or loads it |
| K-3 | K9 reads `KIT-MANIFEST.json` and `eef.lock` at the repository root | the snapshot layout (`eef/KIT-MANIFEST.json`, `eef.lock.json`) fails K9 | files moved to the kit layout | none: documented behaviour |

K-1 and K-2 join the two earlier proposals of backlog 0.8-40 (experimental equivalence criteria; a
common convention for collection profiles) as backlog 0.8-42. They are proposals to the owner and
the source repository, not changes here.

## 5. Behaviour compared (handoff §7.5)

**The committed fixture document rendered by kit 1.0.0** (`eef.core.report.generate`, AWS style),
compared byte for byte with the committed snapshot rendering:

| Output | Result |
|---|---|
| `cec.json`, `checkpoints.csv`, `costs.csv`, `metrics.csv`, `resources.csv`, `tests.csv`, `report.md`, `diagram-planned.svg` | identical |
| `chart-costs.svg`, `chart-summary-s.svg`, `chart-tests.svg`, `chart-timeline.svg`, `report.html` (which embeds them) | presentation only: each chart gains a status legend (for example "simulated") and its height grows by 18 px |

**The fixture package rebuilt with kit 1.0.0** (`python3 -m tools.evidence.collector fixture`):
- **Problems:** none.
- **Sanitizer:** 13 of 13 EEF manifest entries have no finding under the published sanitizer.
- **Differences from the committed package:**
  - the profile version (2.0.1);
  - the chart legend above;
  - one locally derived value: `toolchain.dbt_version` is filled from this machine's
    `.build/upstream`, where the committed fixture had it unavailable. This depends on the
    machine, not on the kit.
- **Why the committed package was not rewritten:** documents keep the version they were written
  with (GOVERNANCE §3).

**Adapter API.** The published core is compatible with the adapter and the collector. In the
trial, 772 of 774 tests passed before any AWS change. The two failures were the lock digest and
K9, both expected.

## 6. Effect on the C1 path

- **Candidate commit.** X becomes the merge commit of this change, in place of `64399a7`
  (D-92). The O-2 sequence is otherwise unchanged (D-91).
- **Gates.** Unchanged. EEF conformance on X is now K1–K9 (go/no-go row 12).
- **Cost and IAM.** None incremental. No AWS call was made.

## 7. Not done, and why

- **No migration of earlier evidence to `pdr.cec/1.0`.** The A1b and O-1 runs have no campaign
  package. A retrospective document must be labelled (K8) and is a separate owner decision.
- **No icons, PNG or PDF.** These are kit 1.0.0 limitations (EEF-12).
- **Known false positive.** The kit's IPv6 rule flags Python slices such as `[::2]` (EEF-18,
  candidate fix in 1.0.1). It produced no finding in the AWS fixture package.
