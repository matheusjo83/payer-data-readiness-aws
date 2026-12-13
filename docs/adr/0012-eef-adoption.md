# ADR 0012: Adoption of the Experimental Evidence Framework (EEF) on AWS

Status: **accepted** (owner, 2026-12-13: "Formalizar oficialmente a utilização do EEF"). Offline
only. It adds no AWS resource, service, role or permission, and it changes no gate.

## Context

The AWS, GCP and (later) Azure projects run the same workload on different clouds. Their results
are meant to be compared and published. That needs one experimental standard: the same contract,
statuses, checkpoints, cost kinds, manifests and conformance rules. Each cloud keeps its own
collectors and architecture.

- **GCP already defines it.** The GCP project wrote the EEF first: its ADR 0015, the contract
  `pdr.cec/1.0`, a provider-neutral core, a conformance suite and a transfer kit.
- **AWS has its own collector.** It built the Evidence Collector for C1 (#54) with its own
  indicator contract, `pdr-evidence-contract 1.0.0`.

Keeping both as separate specifications would split the standard.

## Decision

1. **The EEF is the common experimental standard of the AWS project.** The Evidence Collector
   is its AWS collection implementation. There is no second AWS specification:
   - the exchanged document is `pdr.cec/1.0`;
   - the AWS indicator list is renamed a *collection profile*, `pdr-aws-evidence-profile 2.0.0`
     (`tools/evidence/aws-profile.json`). It says what is collected on AWS and how, and maps
     every record onto the common contract.
2. **Vendored kit, unchanged.**
   - **Source:** EEF kit 1.0.0 is taken from the GCP repository at commit
     `3db0f9a66d584476a3af6f732615ce0eaf44e78a`, the `main` of that repository (A-14, PR #3).
     It was read from git, never from a working tree.
   - **Files:** the 58 kit files are kept byte-for-byte, with the kit's `KIT-MANIFEST.json`, and
     recorded in `eef.lock.json`. A test checks every SHA-256.
   - **Changes:** they come only as a new kit version from the source repository. The GCP
     repository is never modified from here.
   - **Lint:** Ruff excludes the vendored paths, so they stay unchanged.
3. **AWS-owned parts, outside the kit:**

   | Part | Path | What |
   |---|---|---|
   | Platform extension | `eef/contracts/platform/aws-v1.schema.json` | `platform.aws` v1; replaces the kit's v0.1 placeholder, by the kit's own rule (latest version per platform) |
   | Adapter | `eef/providers/aws/collectors.py` | Evidence Collector records → `pdr.cec/1.0` |
   | Sanitizer pack | `eef/providers/aws/patterns.py` | built from `tools/security/patterns.py`, the repository's single pattern table (not a copy) |
   | Catalogue | `eef/providers/aws/catalog.py` | each collector's source, existing permission, checkpoints, cost and limits |
   | Diagram style | `eef/providers/aws/style.py` | neutral colours; no AWS icon (licence not reviewed) |

4. **One package, both formats.**
   - **Unchanged:** the Evidence Collector package keeps the existing format (`manifest.json`,
     `results/`, `SHA256SUMS`, sanitized), so upstream's `evidence.py verify` still applies.
   - **Added:** `results/eef/` carries the `pdr.cec/1.0` document, the report from
     `eef.core.report`, and an EEF `MANIFEST.json` (`eef.core.manifest`, sanitization status per
     entry).
   - **Nothing duplicated:** no second collector, sanitizer, exporter or manifest generator.
5. **Mapping:**
   - **Classification to status:** measured → observed; estimated → estimated; simulated →
     simulated; not_available → not_collected; not_applicable → not_applicable; inconclusive →
     partial.
   - **Checkpoints:** the campaign stages and the governing indicators give the 13 checkpoints.
     Failure recovery is `not_applicable` in C1, and financial reconciliation stays `pending`.
   - **Costs:** envelope, estimate, provisional observation and billed figure stay apart. The
     billed figure is pending until reconciled.
   - **No loss:** every profile record is also kept unchanged under `platform.aws.indicators`.
   - **No reclassification:** a failed stage stays failed.
6. **No masking of required evidence (profile 2.0.0):**
   - a `c1-required` indicator is satisfied only when it is measured or estimated;
   - `not_applicable` counts only if the indicator declares `not_applicable_when`, and none does;
   - every not_available, not_applicable or inconclusive record must state its reason;
   - a "measured" record without a value becomes a not_available gap with its reason.
7. **Conformance.** `python3 eef/conformance/run.py docs/evidence/v0.8.0/evidence-collector`
   (K1–K8) runs in CI. It must pass before the candidate commit is pinned.
   - **What it shows:** the documents follow the contract.
   - **What it does not show:** that the collectors work in a real run. The authorized C1 shows
     that.
8. **Prerequisite, not a relaxation.** The EEF becomes a prerequisite of the next authenticated
   AWS campaigns, in addition to every existing gate (D-72, D-89, ADR 0011, the C1 go/no-go).

## Lifecycle, sources, integrity, persistence

These are unchanged from the [Evidence Collector record](../evidence/v0.8.0/evidence-collector.md).

| Phase | What happens |
|---|---|
| Before | collection in preflight and deploy |
| During | smoke, after each execution |
| Pre-cleanup | export, verified from a download |
| Cleanup | the inventory before removal |
| After | the final package with completeness after the audit |

**Persistence:**
- the campaign's evidence bucket during the run;
- GitHub Artifacts for transport (90 days, not durable);
- a sanitized durable copy committed under `docs/evidence/v0.8.0/campaigns/`, added only
  (ADR 0011).

## Applicability by campaign

| Campaign | EEF use |
|---|---|
| C1 | required: profile tiers `c1-required` (58) and `c1-complementary` (10); failure recovery `not_applicable` |
| C2 | indicators reserved (FHIR validation); the benchmark adds metrics under the same contract |
| C3 | indicators reserved (CRD/DTR/PAS, latency); failure and recovery tests fill that checkpoint |
| C4 | same contract; architecture-specific values in `platform.aws` |

## Consequences

- **Comparable evidence.** AWS evidence can be compared with GCP and Azure evidence through
  definitions, conditions and method, not through equivalent service names. No provider ranking
  is intended.
- **Kit updates.** A kit update needs a lock change and the conformance run. A divergence found on
  AWS is proposed to the owner as a new kit version, never patched here.
- **Limitations kept:**
  - no database or per-task CloudWatch metrics (no `GetMetricData`; 0.8-38, not applied);
  - no PNG or PDF reports (kit v1);
  - the GCP ADR 0015 is still `proposed` in its repository.

## Alternatives

- **Keep `pdr-evidence-contract` as the AWS standard.** Rejected: a second specification.
- **Copy the GCP provider and adapt it in place.** Rejected: provider code is cloud-specific, and
  the kit is meant to be vendored unchanged.
- **Rewrite the Evidence Collector on `eef.core.checkpoints.Runner`.** Rejected for now. It would
  rework the stages just merged (#54) without changing the evidence. The adapter keeps the
  collector and produces the same contract. To be reconsidered with the kit's next version.
