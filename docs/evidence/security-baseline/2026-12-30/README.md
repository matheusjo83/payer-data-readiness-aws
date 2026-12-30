# The first baseline of the integration check (D-126, D-127)

What `tools/security/baseline.json` holds, for the owner's review. **Every occurrence still blocks operation**; none is an exception.

- File: SHA-256 `b2e146b76987b7dea96f676d2459061607b817a74505ffd14d53ff31c8fed275`; decision D-126; recorded 2026-12-30.
- Requirements: read from `main` at `d4efbfed37ab443639313e5402805e25d7c2a6e1`.
- Images and files: built from `cd82476dfde8c8336eadee5c831d8f25a976c17e`, the branch of the change, by the `images` workflow (run 52858236734).
- Databases: in each report, with version, build time and SHA-256.

## 126 occurrences, 29 vulnerabilities

An occurrence is one vulnerability, in one component and version, in one artifact, architecture and place. The same flaw in three packages and two architectures is six occurrences.

| Artifact | any | x86-64 | ARM64 | Total |
|---|---|---|---|---|
| `artifact:api-files` | 0 | 1 | 5 | 6 |
| `artifact:pipeline-files` | 0 | 46 | 49 | 95 |
| `artifact:slot-check` | 0 | 0 | 4 | 4 |
| `artifact:synthea` | 0 | 17 | 0 | 17 |
| `deps` | 2 | 0 | 0 | 2 |
| `image:pipeline` | 0 | 1 | 1 | 2 |
| **Total** | 2 | 65 | 59 | **126** |

Severity: Critical 126.

| Component | Version | Occurrences | Distinct vulnerabilities | any / x86-64 / ARM64 | KEV |
|---|---|---|---|---|---|
| openssl | 3.6.0 | 30 | 5 | 0 / 15 / 15 | no |
| curl | 8.17.0 | 26 | 13 | 0 / 13 / 13 | no |
| curl | 8.20.0 | 26 | 13 | 0 / 13 / 13 | no |
| openssl | 1.1.1k | 12 | 4 | 0 / 0 / 12 | no |
| openssl | 3.6.2 | 6 | 3 | 0 / 3 / 3 | no |
| openssl | 4.0.3 | 4 | 1 | 0 / 2 / 2 | no |
| pyarrow | 25.0.1 | 4 | 1 | 2 / 1 / 1 | **yes** |
| org.hl7.fhir.utilities | 5.6.36 | 3 | 3 | 0 / 3 / 0 | no |
| org.hl7.fhir.validation | 5.6.36 | 3 | 3 | 0 / 3 / 0 | no |
| org.hl7.fhir.convertors | 5.6.36 | 2 | 2 | 0 / 2 / 0 | no |
| org.hl7.fhir.r4b | 5.6.36 | 2 | 2 | 0 / 2 / 0 | no |
| org.hl7.fhir.r5 | 5.6.36 | 2 | 2 | 0 / 2 / 0 | no |
| brotli | 1.1.0 | 1 | 1 | 0 / 1 / 0 | **yes** |
| commons-text | 1.9 | 1 | 1 | 0 / 1 / 0 | no |
| org.hl7.fhir.dstu2 | 5.6.36 | 1 | 1 | 0 / 1 / 0 | no |
| org.hl7.fhir.dstu2016may | 5.6.36 | 1 | 1 | 0 / 1 / 0 | no |
| org.hl7.fhir.dstu3 | 5.6.36 | 1 | 1 | 0 / 1 / 0 | no |
| org.hl7.fhir.r4 | 5.6.36 | 1 | 1 | 0 / 1 / 0 | no |

The column of distinct vulnerabilities adds up to 58, and not to 29, because some affect more than one component or version:

- CVE-2023-24057: org.hl7.fhir.convertors 5.6.36, org.hl7.fhir.r4b 5.6.36, org.hl7.fhir.r5 5.6.36, org.hl7.fhir.utilities 5.6.36, org.hl7.fhir.validation 5.6.36
- CVE-2026-10536: curl 8.17.0, curl 8.20.0
- CVE-2026-111497: brotli 1.1.0, pyarrow 25.0.1
- CVE-2026-11564: curl 8.17.0, curl 8.20.0
- CVE-2026-11856: curl 8.17.0, curl 8.20.0
- CVE-2026-18924: curl 8.17.0, curl 8.20.0
- CVE-2026-19931: curl 8.17.0, curl 8.20.0
- CVE-2026-33180: org.hl7.fhir.convertors 5.6.36, org.hl7.fhir.dstu2 5.6.36, org.hl7.fhir.dstu2016may 5.6.36, org.hl7.fhir.dstu3 5.6.36, org.hl7.fhir.r4 5.6.36, org.hl7.fhir.r4b 5.6.36, org.hl7.fhir.r5 5.6.36, org.hl7.fhir.utilities 5.6.36, org.hl7.fhir.validation 5.6.36
- CVE-2026-34182: openssl 3.6.0, openssl 3.6.2
- CVE-2026-63073: openssl 3.6.0, openssl 3.6.2
- CVE-2026-75803: openssl 3.6.0, openssl 3.6.2
- CVE-2026-86414: curl 8.17.0, curl 8.20.0
- CVE-2026-87866: curl 8.17.0, curl 8.20.0
- CVE-2026-8924: curl 8.17.0, curl 8.20.0
- CVE-2026-8925: curl 8.17.0, curl 8.20.0
- CVE-2026-8926: curl 8.17.0, curl 8.20.0
- CVE-2026-8927: curl 8.17.0, curl 8.20.0
- CVE-2026-9079: curl 8.17.0, curl 8.20.0
- CVE-2026-92388: curl 8.17.0, curl 8.20.0

## Known to be exploited: 1 vulnerability, 5 occurrences

- CVE-2026-111497: brotli 1.1.0, `artifact:pipeline-files`, amd64, duckdb==1.5.6
- CVE-2026-111497: pyarrow 25.0.1, `deps`, any, .upstream/requirements.txt
- CVE-2026-111497: pyarrow 25.0.1, `deps`, any, images/pipeline/constraints.txt
- CVE-2026-111497: pyarrow 25.0.1, `image:pipeline`, amd64, python
- CVE-2026-111497: pyarrow 25.0.1, `image:pipeline`, arm64, python

**Not in this list, and also blocking operation:** what the scans could not decide, such as 27 compiled-in libraries of the pipeline without an established version. One of them is the Brotli of PyArrow, and on ARM64 also the one of DuckDB. They are in the reports as incomplete.

## Nothing in it came from the change itself

The images were scanned on the branch, so this had to be shown. The packages of the branch's images were compared with those of `main`'s own run (51450388256, commit `d4efbfe`), from the SBOMs of both:

| Image, both architectures | Packages only in the branch | Packages only in `main` |
|---|---|---|
| `pipeline` | none | `dbt-core-experimental-parser` 2.0.15, removed by the change |
| `api` | none | none |
| `legacy-db` | none | none |
| `dashboard` | `numpy` 2.6.0, `rpds-py` 2026.12.2 | `numpy` 2.5.5, `rpds-py` 2026.9.1 |

`dashboard` takes the newest indirect dependencies at each build, and has no occurrence in the baseline. The Synthea JAR is the same file, by SHA-256, and the slot check package has the same two pins. The vulnerable requirements were read from `main` itself.

Relation of the commits: `cd82476` descends from `d4efbfe` (`main`) and belongs to the change. Where each group of occurrences comes from:

| Occurrences | Where | Why it is in `main` too |
|---|---|---|
| 2 | requirements | read from `main` itself; the same two pins in the change |
| 2 | pipeline packages | `main`'s own SBOMs, scanned again with the same scanner and database: the same blocking findings on both architectures |
| 49 | inside `pyarrow` 25.0.1, `duckdb` 1.5.6, `cryptography` 50.0.2 and `psycopg-binary` 3.3.6 (images and slot check) | the same versions in `main`; PyPI does not let a published file be replaced |
| 56 | DuckDB extensions `aws`, `httpfs`, `postgres_scanner` | compared by SHA-256: the branch's files are the ones that DuckDB's server has published since 2026-09-27, before `main`'s build of 2026-12-23 |
| 17 | Synthea JAR | the same file, by SHA-256 |

**Limits:** for the packages, "the same version" stands for "the same file": `main`'s run kept no hash of each file, so the 49 rest on the package index and not on a comparison of bytes. The build downloads the DuckDB extensions without a fixed hash, in `main` as in the change: a later build could get other files, and only the `images` workflow would show it. `main`'s images were not scanned inside their files with this gate; they also hold the parser that the change removes.

## No operational exception

`waivers.json` was put in a new form by the same change, without a new identifier, version or date. All its entries are for `dashboard` and `legacy-db`, which run in CI only. None is for an occurrence of the baseline.
