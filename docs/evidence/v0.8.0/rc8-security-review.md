# rc.8: review of the fixable High findings, and of `botocore`

Recorded 2026-12-23 (D-119). Offline and with public sources only: no AWS call, no image published. The owner approved both proposals (D-120): the [acceptance](rc8-accepted-vulnerabilities.md) is a
separate record, and the fixed versions are applied (section 8). Sections 1 to 7 are kept as presented.

## 1. The findings

The pipeline image has 112 High findings on 35 distinct CVEs, and no Critical. **33 findings can be fixed. They are 12 distinct CVEs**, each counted once for every Debian package it
touches. Both architectures give the same list.

| Question | Source, 2026-12-23 | Answer |
|---|---|---|
| Known active exploitation | [CISA KEV](https://www.cisa.gov/known-exploited-vulnerabilities-catalog), 1,867 entries | **none** of the 35 CVEs is listed |
| Estimated probability of exploitation in 30 days | [EPSS](https://www.first.org/epss/) | at most 0.52 % for each of the 12 |
| Severity given by the OpenSSL project | [OpenSSL advisories](https://openssl-library.org/news/vulnerabilities-3.5/) | **Low** for all nine OpenSSL CVEs; the scanner says High |
| Fixed version | [Debian tracker](https://security-tracker.debian.org/) | available for all 12 |

Absence from KEV means no *known* exploitation. It does not prove that there is none.

## 2. Exposure of C1

- No inbound endpoint: no load balancer, and the only ingress rule is from the tasks to the databases. No shell access to a task is enabled.
- Each task runs as user 10001, not privileged, with a read-only root filesystem, in its own Fargate task, for minutes.
- Input: eight files checked by SHA-256, and synthetic data. Nobody outside the campaign supplies certificates, messages or arguments.
- Outbound connections are to AWS services and the campaign's databases.

To see which component uses an affected function, every executable and library of a local build of the image was searched for the functions' names. Among the files linked to Debian's OpenSSL,
**only the command `/usr/bin/openssl` refers to them**, and no code of C1 calls that command.

## 3. One by one

| CVE | What it needs | Used in C1? | Verdict |
|---|---|---|---|
| CVE-2026-107493 (openssl) | a program that passes its own list to `PEM_X509_INFO_read_bio_ex` and uses it after a failure | no user besides the command | not reachable |
| CVE-2026-107494 (openssl) | a QUIC connection to a hostile peer | no QUIC | not reachable |
| CVE-2026-107496 (openssl) | CMS encryption to a hostile certificate | no CMS | not reachable |
| CVE-2026-121482 (openssl) | verification of a hostile CMS or PKCS#7 message with CRL checking | no CMS or PKCS#7 | not reachable |
| CVE-2026-124709 (openssl) | a QUIC **server** | no QUIC, no server | not reachable |
| CVE-2026-84786 (openssl) | a TLS client with DANE enabled | DANE is not enabled | not reachable |
| CVE-2026-88823 (openssl) | AES-GCM-SIV with data in several parts, one of them empty | AES-GCM-SIV is not used | not reachable |
| CVE-2026-95691 (openssl) | a QUIC client and a hostile server | no QUIC | not reachable |
| CVE-2026-95692 (openssl) | AES-GCM-SIV with an IV of the wrong length | AES-GCM-SIV is not used | not reachable |
| CVE-2026-136270 (glibc) | a local attacker who controls `OUTPUT_CHARSET` and starts a setuid program | setuid programs exist in the image; C1 starts none | needs code already running in the task |
| CVE-2026-84243 (glibc) | control of `LANGUAGE` in the environment of a program that uses gettext | not set by the image or the task definition | needs control of the task's environment |
| CVE-2026-150246 (shadow) | an attacker who controls an argument of `usermod`, run with privileges | `usermod` is never run; `useradd` runs only in the build, with fixed arguments | not reachable |

## 4. Proposal

**Accept the 12 CVEs temporarily, for rc.8 only.** Reason: ten are not reachable in C1; the two in glibc need an attacker who already runs code in the task or controls its
environment. Fixing them now needs new base images, which changes the validated image.

| Mitigation | State |
|---|---|
| No inbound endpoint, read-only root, no privilege, short life, synthetic data | in place, unchanged |
| New scan at publication; a Critical blocks it | in place |
| KEV and the Debian tracker read again before **each** execution, for every CVE of the image | manual, in the go/no-go and in the gate |
| Any Critical, or any High with known exploitation that applies: **NO-GO**, back to the owner | rule (D-119) |
| Expiry: the end of rc.8. Renewal of the base images and a new review are **required before C2** | backlog 0.8-108 |

## 5. What this review does not cover

- **The other 79 High findings (23 CVEs) have no fix from Debian.** They were checked against KEV only, not one by one.
- **Libraries with their own copy of OpenSSL** do not appear in the scan as OpenSSL: `cryptography` (4.0.3), `psycopg`, `pyarrow` and the DuckDB extensions. At least 4.0.3 is in the affected
  range of some of these CVEs. The functions are present in these files; the code of C1 and of upstream was searched and does not use QUIC, DANE, CMS or AES-GCM-SIV. Follow-up in 0.8-108.
- The inspection used a local amd64 build, not the image that will be published.

## 6. `botocore` 1.45.7 to 1.45.8

| Check | Result |
|---|---|
| Origin | both from PyPI, checksums match, not withdrawn |
| [Changelog](https://github.com/boto/botocore/blob/1.45.8/CHANGELOG.rst) | eight API updates, none of a service C1 uses; one option for TCP keep-alive timing |
| Files | 2,113 in each, none added or removed. 977 differ only by compression. Real changes: four Python files (the version and the new option, off by default), eight service definitions, the endpoint list |
| Dependencies | identical |
| Package list of the image | the only difference among the packages |
| Requests | 13 calls to S3, Secrets Manager, ECS and RDS, captured before sending: identical |
| Tests of storage, inputs, SMART keys and failures | 58 pass with each version |

**Result:** no incompatibility found. This holds for 1.45.8 only; no range is accepted (D-119).

## 7. Fixing the versions

**Cause:** pip takes the newest version allowed for every indirect dependency. `botocore` is only the first one that moved.

| Option | For | Against |
|---|---|---|
| A. Pin `botocore` alone | one line | the other indirect packages can still move |
| **B. A constraints file with all 72 Python packages (recommended)** | the image keeps the validated Python versions | two new lines in the Dockerfile |
| C. B plus the checksum of every file | also protects against a replaced file | needs checksums for both architectures and upstream's own requirements; larger change |

**B was tried on a local copy, with `botocore` 1.45.7, the validated version.** The image has the same 72 Python packages (and the same pip) and the same 102 Debian packages as the validated one, with no difference. The four DuckDB
extensions, which the package list does not show, are equal to those of a local image built a day earlier:

| Extension, DuckDB 1.5.6, linux_amd64 | SHA-256 |
|---|---|
| aws | `582a2753fe2870199c6dc0325e215c54515a77b15f43b5c96c118e62f8e08708` |
| ducklake | `ea906a0ffba2dabe96935e8ca19b5214b50640490a27db9139e86c5d369edb64` |
| httpfs | `ff36e7d2561e21b958c243c6bd5f6a10cfc055a98ea76c0280b94728b57588e2` |
| postgres_scanner | `6706047a549bbb4b73afe6c81c87df2f6daf863545bf38b8af2fc2d60e501fc3` |

With B, rc.8 does not need `botocore` 1.45.8 at all. B is **not applied**: it changes `images/`, so the owner decides. C is proposed before C2, with the new base images.

**Not fixed by B:** Debian packages and DuckDB extensions are downloaded at build time. The comparison after publication covers both.

## 8. The fixed versions, applied (D-120)

`images/pipeline/constraints.txt` has the 72 validated versions, equal on both architectures. pip uses them for direct and indirect dependencies. pip alone would still accept a package that is not in the
file, so the build also requires the installed list to be exactly the file, and `pip check` to pass.

| Check | Result |
|---|---|
| A package removed from the file; an extra line; an impossible version | the build fails in the three cases |
| `images` run 51446123978 at `7f137459e3f9`, amd64 and arm64, one dispatch | passed: build, 54 image checks, software lists, scans |
| Software list against the validated one, by architecture | 191 and 191 packages, **no difference** |
| Files outside upstream's code, against an earlier local image with the same packages (`/usr/lib`, `/usr/bin`, Python, Java, DuckDB extensions) | 14,170 files; only Python's compiled cache differs |
| Scan of the pipeline | Critical 0, High 112, of which 33 fixable: the same findings on both architectures; none in KEV |
| Known vulnerabilities of the 72 packages (OSV-Scanner) | none |
| Two local builds from zero, separate builders, amd64 | same image |
| A clean checkout built locally, against GitHub's amd64 build | same image configuration, `sha256:da431015c1d3...` |
| User, volumes and entry point | 10001, the three declared volumes, `pdr-step`: unchanged |

**Limits.** The image was built twice on amd64 only, the architecture of C1. A build from a working folder with older files gives another ID, because 26 files keep their older dates; contents, modes and owners
are equal. `publish.yml` builds from a clean checkout and compares two builds. The image of X8 will have another ID, because the commit's time is part of it. Tools that pip downloads only to build a package are not fixed.
