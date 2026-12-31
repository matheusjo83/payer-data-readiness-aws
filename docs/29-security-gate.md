# The security gate

Status: **implemented offline under D-125 (0.8-109, 0.8-110, 0.8-113), 2026-12-30.** Policy: D-124. It replaces the scan gates of D-37 and keeps their thresholds. No AWS operation, image publication or candidate comes from it.

**It refuses the current baseline, for real findings.** That is the expected result until the original project's corrected release is adopted. Nothing is relaxed to make it pass.

## 1. What it answers

A package scanner lists packages. It does not see a library compiled into another package, a Java archive used as an input, or a DuckDB extension. The gate has three subjects:

| Subject | Read by | Asked of |
|---|---|---|
| Pinned requirements (`ci`, jobs `security` and `operational-security`) | OSV-Scanner; every dependency file, found by the gate itself; every pin must appear in its answer | OSV, KEV |
| Packages of an image (`images`, `k6`, `publish`) | Syft's SBOM | Grype, KEV |
| The files themselves: images used in operation, the Synthea JAR, the slot check package (`images`, `publish`) | `tools/security/observe.py`: Java's own names, embedded SBOMs, Rust paths, JavaScript banners, and in machine code the texts of `marks.json` | Grype by package name and by CPE, KEV |

## 2. What blocks

- **Known to be exploited** (CISA KEV), whatever the severity, by any identifier of the finding.
- **Unknown severity**, or a severity word that is not known here.
- **Critical** (images, files), or CVSS 7.0 and over (requirements).
- **An exception that does not count** (section 3).
- **No answer:** a scan that identified nothing; a requirement the scanner did not list; one of the canaries not found; a database or KEV copy without identity, not valid, changed during the scan, or older than 24 hours.
- **Not known, in files only:** a library whose version nobody established, machine code nobody explained, and a library about which the scanner's database has no data.

High findings of an image do not block: they are counted in the report and reviewed before a candidate, as before (D-37, D-120). Each report says the scanner, database (version, build time, source, SHA-256) and KEV copy (version, time, SHA-256) it used. OSV publishes no version of its data: the file is downloaded once per run and identified by its SHA-256 and newest entry.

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

## 6. Result on the current baseline (2026-12-30)

| Subject | Result |
|---|---|
| Requirements | refused: PyArrow 25.0.1 is affected by CVE-2026-111497 (Brotli), which is in KEV |
| Image packages, both architectures | `pipeline` refused for the same reason; `api`, `dashboard`, `legacy-db` pass (the last two with exceptions for CI only) |
| Files of `pipeline` | refused: 36 Critical findings on x86-64 and 39 on ARM64, among them Brotli 1.1.0 inside DuckDB, same CVE; 27 libraries without an established version; about 190 files not explained |
| Files of `api` | refused: 1 Critical on x86-64, 5 on ARM64; 4 libraries without an established version; 98 files not explained |
| Slot check package, ARM64 | refused: 4 Critical; 12 libraries without an established version |
| Synthea JAR | refused: 17 Critical findings in 10 libraries; 10 files not explained |

Source: the `images` workflow on the branch of this change, commit `cd82476` (run 52858236734), and the requirements of `main`. Reports: `docs/evidence/security-baseline/2026-12-30/`. They give 126 occurrences of 29 vulnerabilities in the baseline of section 9; two components are known to be exploited, PyArrow and the Brotli inside DuckDB. Not measured: the files of the images of `main` before this change, which also hold dbt's experimental parser.

A finding in a library's version does not show that the vulnerable code is reached. That is a question for an exception with evidence, never for the gate.

## 7. Limits

- The reader finds what it has a mark for. Machine code without a recognized name is reported as not explained, never as clean.
- Seven libraries have no data in Grype's database under any product name (for example `re2` and `jemalloc`). They block until another source is asked.
- The verifier needs a GitHub CLI with `gh attestation`; the hosted runners have it. The tests of the verification use invented answers: see section 10.

## 8. The original project's contract

The original is writing the common contract (3.4.0, provisional). Shared now: the classes of exceptions, the limits (24 hours, 90 days), the canaries, the names of an observation (`subject_sha256`, `names`, `files`) and of a provenance (`issuer`, `repository`, `revision`, `build`). Not copied: its documents, levels and schemas. When its final version is released, its reader and policy replace `observe.py`, `exceptions.py` and `marks.json`, and the planted defects of `tests/test_security_scan.py` are run against them.

## 9. Integration and operation (D-126)

Two questions, two jobs, two answers ([ADR 0017](adr/0017-integration-and-operation-gates.md)). **No finding is excepted.**

| | `security` (required) | `operational-security`, with `images/build` |
|---|---|---|
| Question | Does this pull request make the known situation worse? | Is this commit free of blocking findings? |
| Runs | pull requests; on `main`, against the baseline | `main` and on request |
| Known finding of the baseline | tolerated for the merge | **blocks** |
| Read by | the ruleset | `gate.py`, `candidate.py`: tag check, publication, release, campaign |

`security` prints three lines in every outcome, for example:

    DEVELOPMENT MERGE: ACCEPTED
    OPERATIONAL SECURITY: BLOCKED
    KNOWN BASELINE FINDINGS: PRESENT

**A blocking finding is tolerated for a merge only if all of this holds:**

1. It is in `tools/security/baseline.json`, and in a preserved scan report whose SHA-256 the baseline names.
2. `main` has the same occurrence today, found in the same run of the scanner, with the same database and KEV copy.
3. It is not worse than when it was reviewed, nor than in `main`: score, severity, known exploitation.
4. The component is not used in more places. Imports and names in code are counted file by file, for components of the requirements and for every component in KEV.

**The owner must review the exact commit** when a pull request adds to the baseline (the review says "security baseline reviewed"), changes a security control, removes a registered security test, or changes the third-party content of an artifact. A review never replaces the four conditions. For a change to an image, run the `images` workflow on the branch first: it lists what the artifacts have that the baseline does not.

**Updating the baseline:** keep the new scan report in `docs/evidence/security-baseline/`, run `python tools/security/integration.py propose`, and open a pull request for the owner's review. Taking out a finding that is gone needs no review.

**Nothing a pull request brings runs in the job** once this gate is in `main`: the scripts, the scanners and the judge are `main`'s, the token can only read, and no secret is used. The scanners run in an empty folder with an empty configuration. Before this was corrected (D-127), an `osv-scanner.toml` or a `.grype.yaml` in the change made every finding disappear, also in the operational gate, and the change's own copy of `fetch.sh` ran before the judge. A third way was found the same day: `python3 -m venv` in `main`'s own `install.sh` imported a `venv` folder of the change. In the pull request that introduces the gate, `main` has no judge yet, so its own copy judges: there the owner's review is the control.

What the first baseline holds, and why none of it came from the change: [record](evidence/security-baseline/2026-12-30/README.md).

**Limits of the comparison:**

- A pull request can change `ci.yml` itself. The ruleset asks for a job by its name, not for its content. The automation account cannot push workflow changes, and the judge reports them for review.
- The content of images is compared by the `images` workflow and the owner's review, not by the required check.
- **The gate does not stop a tag made by hand.** The tag ruleset restricts who can create one; `gate.py` and `candidate.py` refuse what follows from it. No workflow creates tags.
- "Used in more places" is read from the code. It does not measure network exposure or data flow.

## 10. Final releases and the real provenance (D-126)

From v0.8.0, `gate.py` also requires the full security gate on the exact commit, the digest record of a candidate of that release that ran, with its code and publication in the release's history, and the provenance verified again. `publish.yml` used to ask a final version only for its tag; it now runs `gate.py --publish` before the build. Without GitHub (`--offline`) these conditions fail.

**A real verification is required before the next publication.** `operational.json` records it as pending, and `gate.py` and `candidate.py` refuse until a reviewed commit records the report of `gh attestation verify` on a published image.

Done on 2026-12-30, without any AWS operation: the public attestation of the rc.7 pipeline image was verified with another program ([record](evidence/v0.8.0/provenance-real-rc7.md)). It shows that the attestation is real and has the identity our verifier expects. It does **not** exercise our verifier, which needs the manifest's bytes, and those are only in the registry.

## 11. Also changed

- **dbt's experimental parser** is not installed in the pipeline image. dbt uses it only with an option that no flow sets. With and without it, `dbt parse` gave the same 396 nodes.
- **Terraform logs** are sanitized before they are cut: half a value has no form that the sanitizer knows.
- **CI:** a push to `main` no longer cancels the run of the previous commit.
- **Two suites had tests that never ran**, written under `if __name__ == "__main__"`. They run now and pass; a check refuses the pattern.
