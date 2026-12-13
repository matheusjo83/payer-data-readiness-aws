# ADR 0013: The published EEF kit 1.0.0 replaces the pre-release snapshot (supersedes part of 0012)

Status: **accepted** (owner, 2026-12-13, D-92). Offline only. It adds no AWS resource, service,
role or permission, and it changes no gate.

## Context

- **ADR 0012** vendored "kit 1.0.0" from the GCP repository's `main` at `3db0f9a`. The kit had not
  been published then, and GCP ADR 0015 was still `proposed`.
- **The GCP project then published kit 1.0.0** (A-16.1, GCP ADR 0015 accepted):
  - tag `eef-kit-v1.0.0`, commit `b232b6da9ec3f31c4f8627e51d98df1e13272df4`;
  - tar SHA-256 `70718580dc69b2d28c3659f6094426a7eb27850d141d4e6fcf8534206805e7ad`;
  - [handoff](https://github.com/matheusjo83/payer-data-readiness-gcp/blob/eef-kit-v1.0.0/docs/35-eef-kit-adoption-handoff.md).
- **The published kit is not the snapshot**, although both say 1.0.0. The kit's governance allows
  a version to change before its first publication. Measured differences:
  - 16 shared files differ, among them the sanitizer;
  - 6 files were added: `GOVERNANCE.md`, `LICENSE`, the AWS and Azure synthetic documents and
    their example styles;
  - a new check, K9, fails on a modified or added shared file and on a lock that does not match
    the kit manifest.
- **Why now, before the candidate commit X:** a C1 package built at `64399a7` would name kit
  1.0.0 with a manifest that is not the published one. Its evidence would not be comparable with
  GCP's. No tag, publication or O-2 pull request existed yet, so nothing is lost.
- **Two conflicts inside kit 1.0.0** (reproduced offline,
  [record](../evidence/v0.8.0/eef-kit-1.0.0-reconciliation.md) §4):
  1. The adoption guide lists `contracts/platform/<cloud>-v1.schema.json` among the provider's
     files. But the core loads platform schemas only from the shared `eef/contracts/platform/`,
     and K9 refuses any file added there.
  2. The kit's synthetic `aws-minimal.json` does not follow the AWS `platform.aws` v1 schema.
     With that schema in `eef/contracts/platform/`, K2 and K5 fail on the kit's own fixtures.

## Decision

1. **Vendor the published kit, unchanged.**
   - The tar is verified against the published digest and inspected before extraction.
   - The 64 shared files replace the snapshot in one change, with no partial update.
   - `KIT-MANIFEST.json` moves to the repository root, where K9 looks for it.
2. **One lock, in the kit's format.**
   - `eef.lock` (GOVERNANCE §5) replaces `eef.lock.json`. The file is renamed, not duplicated.
   - It records the tar digest, the manifest digest, the source tag and commit, and the adapter.
3. **Versioned AWS adapter.** `eef.providers.aws` declares `ADAPTER_VERSION = "1.0.0"` and
   `REQUIRES_KIT = "1.0"`.
4. **The AWS platform schema stays the provider's.**
   - **Location:** `eef/providers/aws/contracts/platform/aws-v1.schema.json`, inside the
     provider package. This is the template table's reading of the adoption guide. The content is
     unchanged.
   - **Validation:** `eef.providers.aws.platform.validate` runs the kit's validator, then the AWS
     schema on `platform.aws`. The Evidence Collector uses it, so every package is still checked
     against `platform.aws` v1.
   - **What the kit applies:** its own `aws` v0.1 placeholder, which accepts any object. Nothing
     the kit checks is lost.
5. **Conformance K1–K9.**
   - CI runs it on the kit's synthetic documents and on the AWS evidence:
     `python3 -I eef/conformance/run.py eef/fixtures/synthetic/valid docs/evidence/v0.8.0/evidence-collector`.
   - It must pass on X, as ADR 0012 already requires for K1–K8.
6. **Collection profile 2.0.1.**
   - Its only change is the lock path (`eef.lock`).
   - Indicators, tiers and rules are unchanged from 2.0.0.
7. **Preserved, not rewritten:**
   - the Evidence Collector, the adapter, the sanitizer pack, the catalogue and the style;
   - the committed fixture package (profile 2.0.0, rendered by the snapshot), which stays
     conformant under kit 1.0.0;
   - the ADR 0012 record. It gets a note and a corrected lock link, nothing else.
8. **The kit conflicts go to the source** as proposals for the next kit version (backlog 0.8-42),
   never as local patches. When a kit release resolves them, AWS adopts it in one pull request and
   moves its schema into the kit if the release says so.

## What stays from ADR 0012

Everything not named above stays:
- the EEF as the common standard;
- `pdr.cec/1.0`;
- the mapping and the no-masking rules;
- one package with both formats;
- the lifecycle, sources and persistence;
- applicability by campaign;
- the limitations.

## Alternatives

- **Keep the snapshot until a later kit release.** Rejected. C1 evidence would name a kit
  version whose manifest no published kit has. It would also miss the published sanitizer.
- **Keep `aws-v1.schema.json` in `eef/contracts/platform/`.** Rejected: K9 fails, and the kit
  says a provider that edits the shared parts goes red.
- **Edit the kit, by allowing the file in K9 or fixing `aws-minimal.json`.** Rejected: the kit is
  never patched here.
- **Wait for GCP to publish a fixed kit before pinning X.** Rejected for now. It makes C1 depend
  on another repository's schedule, while decision 4 needs no kit change.

## Consequences

- **New candidate commit.** X becomes this change's merge commit, replacing `64399a7`.
- **Kit's own validator.** It no longer checks `platform.aws` against v1; the AWS validator
  does. A tool that uses only the kit sees the placeholder rules until the kit carries the AWS
  schema.
- **Rendering.** Reports rendered by kit 1.0.0 differ from the snapshot's only in presentation:
  the charts gain a status legend. Data, CSV, Markdown and the diagram are identical (record §5).
