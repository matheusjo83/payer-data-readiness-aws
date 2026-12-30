# The security gate

Status: **implemented offline under D-125 (0.8-109, 0.8-110, 0.8-113), 2026-12-30.** Policy: D-124. It replaces the scan gates of D-37 and keeps their thresholds. No AWS operation, image publication or candidate comes from it.

**It refuses the current baseline, for real findings.** That is the expected result until the original project's corrected release is adopted. Nothing is relaxed to make it pass.

## 1. What it answers

A package scanner lists packages. It does not see a library compiled into another package, a Java archive used as an input, or a DuckDB extension. The gate has three subjects:

| Subject | Read by | Asked of |
|---|---|---|
| Pinned requirements (`ci`, job `security`) | OSV-Scanner; every pin must appear in its answer | OSV, KEV |
| Packages of an image (`images`, `k6`, `publish`) | Syft's SBOM | Grype, KEV |
| The files themselves: images used in operation, the Synthea JAR, the slot check package (`images`, `publish`) | `tools/security/observe.py`: Java's own names, embedded SBOMs, Rust paths, JavaScript banners, and in machine code the texts of `marks.json` | Grype by package name and by CPE, KEV |

## 2. What blocks

- **Known to be exploited** (CISA KEV), whatever the severity, by any identifier of the finding.
- **Unknown severity**, or a severity word that is not known here.
- **Critical** (images, files), or CVSS 7.0 and over (requirements).
- **An exception that does not count** (section 3).
- **No answer:** a scan that identified nothing; a requirement the scanner did not list; one of four canaries not found; a database or KEV copy without identity, not valid, changed during the scan, or older than 24 hours.
- **Not known, in files only:** a library whose version nobody established, machine code nobody explained, and a library about which the scanner's database has no data.

High findings of an image do not block: they are counted in the report and reviewed before a candidate, as before (D-37, D-120). Each report says the scanner, database (version, build time, source, SHA-256) and KEV copy (version, time, SHA-256) it used. OSV publishes no version of its data: source and time are recorded.

`tools/security/embedded.json` holds what somebody established about a file: the version of a compiled-in library, or what an unnamed file is. Each entry is bound to the file's SHA-256 and names its evidence.

## 3. Exceptions

`tools/security/waivers.json`, checked by `tools/security/exceptions.py`. The classes are those of the original project's contract:

| Class | Releases something used in operation |
|---|---|
| component absent, version not affected | yes, with evidence, also for a finding in KEV |
| vulnerability not applicable | yes, with evidence, except for a finding in KEV |
| reduced exposure, accepted risk | **no**; only in the images `dashboard` and `legacy-db`, which run in CI only |

Each one names a package, a version, identifiers, architecture, evidence, owner, approval and decision, for at most 90 days. It ends without anybody's action when it expires, when the finding enters KEV, when the severity gets worse, or for another version, file or architecture. The existing exceptions were only described in the new form: no identifier, version or date was added.

## 4. Operation

`tools/security/operational.json` says what may be used in operation. Changing it needs the owner's decision.

- **Architecture:** x86-64 only. ARM64 is still built and tested in CI, and its scan runs. `image_digests.py` and `publish.yml` refuse to publish or deploy it. Reason: the binary `psycopg` package for ARM64 carries OpenSSL 1.1.1k, and which corrections it has was not established (0.8-113).
- **Synthea JAR, end-to-end generation:** disabled. `candidate.py` refuses every campaign whose inputs contain it. Local and CI use stay possible. The way out is the frozen dataset (0.8-112), or an approval of the program.

## 5. Provenance

Before: the record of digests said `attested` when a workflow step had succeeded. Nobody verified the signature.

Now `tools/release/attestation.py` asks GitHub's verifier about the manifest's bytes, whose SHA-256 is the image digest, so no registry, account or credential is needed. It compares the signed certificate with the issuer, repository, workflow on `main`, commit, run, hosted runner and digest.

1. `publish.yml` pushes with a temporary tag, waits for the registry's scan, attests, **verifies**, and only then adds the release tag.
2. The record (`pdr-image-digests/2`) holds the manifest, the architecture and what the certificate says.
3. `candidate.py` asks the verifier **again** before a campaign, and checks that the publishing commit lies between the candidate and the executing commit.

Records of schema 1 deploy nothing. The one of rc.7 stays as evidence of its smoke test, which remains valid.

The template changed, so the active copy `.github/workflows/publish.yml` and its approval manifest were removed, as in #62. **Publication is disabled** until a reviewed authorization names a candidate.

## 6. Result on the current baseline (2026-12-30, local)

| Subject | Result |
|---|---|
| Requirements | refused: PyArrow 25.0.1 is affected by CVE-2026-111497 (Brotli), which is in KEV |
| Image packages | `pipeline` refused for the same reason; `api`, `dashboard`, `legacy-db` pass |
| Files of the pipeline installation | refused: Brotli 1.1.0 inside DuckDB, same CVE; 17 other Critical findings in the copies of OpenSSL and curl inside packages; 27 libraries without an established version; 150 files not explained |
| Synthea JAR | refused: 17 Critical findings in 10 libraries; 10 files not explained |

The files were read from the pinned Python base with the pinned packages installed, on x86-64. The complete images are built and read by the `images` workflow, after the merge.

A finding in a library's version does not show that the vulnerable code is reached. That is a question for an exception with evidence, never for the gate.

## 7. Limits

- The reader finds what it has a mark for. Machine code without a recognized name is reported as not explained, never as clean.
- Seven libraries have no data in Grype's database under any product name (for example `re2` and `jemalloc`). They block until another source is asked.
- The `security` job of `ci` reads the requirements of the pinned upstream. While that pin has a finding in KEV, the job fails in every pull request.
- The verifier needs a GitHub CLI with `gh attestation`; the hosted runners have it. The verification was tested here with a synthetic verifier. Its first real run is the next authorized publication.
- `gate.py`, for a final release, does not ask the verifier. To close before v0.8.0 can be deployed.

## 8. The original project's contract

The original is writing the common contract (3.4.0, provisional). Shared now: the classes of exceptions, the limits (24 hours, 90 days), the canaries, the names of an observation (`subject_sha256`, `names`, `files`) and of a provenance (`issuer`, `repository`, `revision`, `build`). Not copied: its documents, levels and schemas. When its final version is released, its reader and policy replace `observe.py`, `exceptions.py` and `marks.json`, and the planted defects of `tests/test_security_scan.py` are run against them.

## 9. Also changed

- **dbt's experimental parser** is not installed in the pipeline image. dbt uses it only with an option that no flow sets. With and without it, `dbt parse` gave the same 396 nodes.
- **Terraform logs** are sanitized before they are cut: half a value has no form that the sanitizer knows.
- **CI:** a push to `main` no longer cancels the run of the previous commit.
- **Two suites had tests that never ran**, written under `if __name__ == "__main__"`. They run now and pass; a check refuses the pattern.
