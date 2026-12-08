<!-- Measured 2026-12-08. Images: workflow run 48000818738 (commit b6745bb), artifacts images-amd64 and
images-arm64 (scan/scan-images.json); dependencies: ci job `security` (artifact scan-deps); the High
breakdown from a local Grype run on the same SBOMs (x86_64). Tools pinned in tools/security/install.sh. -->
# Security scans, AWS v0.4.0 (D-36, D-37)

All measured. Gates: dependencies, no unwaived finding of CVSS 7.0 or more or of unknown score;
images, no unwaived Critical finding; no expired waiver. **All gates pass.**

## Static analysis (job `lint`)

Ruff 0.17.6, ShellCheck 0.11.0, actionlint 1.7.12, zizmor 1.33.1 (offline, auditor persona, the
workflows and the campaign template): no findings. Fixed on the way: wait loops in the
equivalence bootstrap that fell through silently when a service never came up; template
expressions inside `run:` scripts moved to `env:` (values were constants, not attacker input);
shebang scripts without the executable bit; a Choice evaluation in the ASL harness rewritten
without closures (not a bug: the closures were called at once).

## Pinned requirements (OSV-Scanner 2.7.1, `--no-resolve`)

| Source | Findings |
|---|---|
| tools/requirements-dev.txt, tools/security/requirements-lint.txt, images/pipeline/requirements.txt, upstream's requirements.txt | none |
| upstream's dashboard/requirements.txt | streamlit 1.48.1: 2 Medium (CVSS 4.7, 4.8), fixed in 1.53.1/1.54.0; below the gate, upstream's pin (not changed here) |

Negative result kept: with transitive resolution the scanner reported versions that are not
installed (pillow 9.5.0, pyarrow 9.0.0; 61 findings for the dashboard file alone). Installed
packages are scanned through the image SBOMs below.

## Images (Grype 0.122.1 on the Syft SBOMs; identical on amd64 and arm64)

| Image | Critical | High | Medium | Low | Negligible | Unknown | Gate |
|---|---|---|---|---|---|---|---|
| pipeline | 0 | 94 | 97 | 16 | 77 | 3 | pass |
| api | 0 | 82 | 86 | 16 | 55 | 3 | pass |
| dashboard (upstream's Dockerfile) | 12, waived | 148 | 119 | 17 | 55 | 3 | pass |
| legacy-db (upstream's Dockerfile) | 4, waived | 141 | 138 | 38 | 116 | 3 | pass |

Where the High findings come from: in pipeline and api, all are Debian packages of the pinned
`python:3.12-slim` base (27 with a fix available, the rest marked won't-fix by Debian); in the
dashboard, 66 more are Python packages held back by upstream's streamlit pin; in legacy-db, 32
are the Go standard library in the base image's `gosu`. Renewing the base image digests
(upstream.lock) would clear the fixable ones; it changes the basis of the v0.3.0 equivalence, so it
is proposed as its own change (A-38), not made here.

Waivers (tools/security/waivers.json, by vulnerability ID, each with reason, owner and expiry):
pillow 11.3.0 in the dashboard (12 IDs, held below 12 by upstream's streamlit 1.48.1; expires
2027-03-08), Go stdlib go1.24.6 in the postgres base's gosu (3 IDs) and libxml2 (1 ID, Debian
won't-fix), both expiring 2027-01-31.
