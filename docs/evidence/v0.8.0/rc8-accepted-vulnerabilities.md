# rc.8: temporary acceptance of 12 vulnerabilities

> **Ended on 2026-12-24** with the retirement of rc.8 (D-124, [record](rc8-retirement.md)). It covered only the executions of rc.8, none of which happened, and passes to no other candidate.

**Approved by the owner on 2026-12-23 (D-120)**, on the [individual review](rc8-security-review.md). Image: `pipeline`, both architectures. This is a decision about risk, not a waiver of the scan
gate: the gate blocks Critical findings and has no exception for this image.

| Limit | Value |
|---|---|
| Scope | the 12 CVEs below, in these packages and versions, in the pipeline image of rc.8 |
| Valid for | **the two planned C1 executions of rc.8**, and nothing else. It ends with the second one, or when rc.8 is stopped, retired or consumed |
| Not covered | any other CVE, package, version, image, candidate or campaign |

## 1. Accepted

Installed versions: `openssl`, `libssl3t64`, `openssl-provider-legacy` 3.5.9-1~deb13u1 (fixed in 3.5.10-1~deb13u1); `libc6`, `libc-bin` 2.41-12+deb13u5 (fixed in 2.41-12+deb13u6);
`passwd`, `login.defs` 1:4.17.4-2 (fixed in 1:4.17.5-0+deb13u1).

| CVE | Component | Findings | Exposure in C1 | Reason |
|---|---|---:|---|---|
| CVE-2026-107493 | openssl | 3 | none: only the `openssl` command uses the function, and C1 does not call it | not reachable; Low for OpenSSL |
| CVE-2026-107494 | openssl | 3 | none: no QUIC | not reachable; Low for OpenSSL |
| CVE-2026-107496 | openssl | 3 | none: no CMS encryption | not reachable; Low for OpenSSL |
| CVE-2026-121482 | openssl | 3 | none: no CMS or PKCS#7 verification | not reachable; Low for OpenSSL |
| CVE-2026-124709 | openssl | 3 | none: no QUIC server | not reachable; Low for OpenSSL |
| CVE-2026-84786 | openssl | 3 | none: DANE not enabled | not reachable; Low for OpenSSL |
| CVE-2026-88823 | openssl | 3 | none: AES-GCM-SIV not used | not reachable; Low for OpenSSL |
| CVE-2026-95691 | openssl | 3 | none: no QUIC client | not reachable; Low for OpenSSL |
| CVE-2026-95692 | openssl | 3 | none: AES-GCM-SIV not used | not reachable; Low for OpenSSL |
| CVE-2026-136270 | glibc | 2 | residual: setuid programs exist, C1 starts none | needs an attacker already running code in the task |
| CVE-2026-84243 | glibc | 2 | residual: `LANGUAGE` is not set by the image or the task definition | needs control of the task's environment |
| CVE-2026-150246 | shadow | 2 | none: `usermod` is never run | not reachable |
| **12 CVEs** | | **33** | | |

**Mitigation, for all:** no inbound endpoint; user 10001, not privileged; read-only root filesystem; one task per step, for minutes; inputs checked by SHA-256; synthetic data only.

## 2. Limits of the evaluation

- Active exploitation was judged from CISA's KEV catalog and EPSS on 2026-12-23. Neither proves absence: KEV lists only confirmed cases, and EPSS is a statistical estimate.
- Reachability comes from a search of names in the code and the binaries of a local build, not from execution traces.
- **The other 79 High findings (23 CVEs) receive no exception.** They have no fix from Debian. They were checked only against KEV, none listed. The existing controls stay, and their detailed review
  is a **required gate before C2** (0.8-108).
- Copies of OpenSSL inside `cryptography`, `psycopg`, `pyarrow` and the DuckDB extensions are not seen by the scan. Their inspection is a **required gate before C2** (0.8-108).

## 3. Revalidation

Required **before the publication, before execution 1 and before execution 2**. Each result is recorded with its date.

| Check | Stops rc.8 if |
|---|---|
| Scan of the image or of its SBOM with the current database | there is a Critical, or a High that is not in the list of 2026-12-23 and has not been presented to the owner |
| KEV, for every CVE of the image, High and Critical | any of them is listed and applies |
| Debian tracker and OpenSSL advisories, for the 12 CVEs | the description, severity or conditions changed so that C1 is exposed |
| The exposure described above | the image, the task definition or the network differs from what was reviewed |

## 4. Revocation

The acceptance ends **at once, without another decision**, if exploitation that applies to C1 becomes known, or if the exposure changes in a relevant way. Any sign of a blocking vulnerability that
applies to C1, in the 12, the 79 or the embedded copies, interrupts rc.8 and goes to the owner.

**Before C2:** new base images, and a complete review.
