# ADR 0017: Two security decisions, integration and operation

- **Status:** accepted: approved by the owner on 2026-12-30 (D-126), with conditions
- **Date:** 2026-12-30
- **Decision ID:** D-126

## Context

The required check `security` failed in every pull request, for a real finding of the pinned baseline (PyArrow 25.0.1, CVE-2026-111497, known to be exploited). The correction depends on the original project's next release. Until then nothing could be merged, not even an improvement of the security controls. An exception is not allowed (D-124), and neither is an administrative merge.

## Options

| Option | For | Against |
|---|---|---|
| A. Wait for the corrected baseline | nothing new to build | stops all development, including corrections |
| **B. Two decisions: may this be merged, and may this be used in operation** | development goes on; operation stays blocked | a green check that could be read as approval; a list of tolerated findings that could grow |
| C. Administrative merges, one by one | no code | no rule, no record of what was compared; bypasses a required check |

## Decision

Option B. The two risks have their own controls:

1. **`security` only compares a pull request with `main`**, and says so in every result, with the operational state next to it. It is never a count: each occurrence is a vulnerability, component, version, artifact, architecture and location.
2. **`operational-security` is the full gate of D-124.** It runs on `main` and on request, never in a pull request. `gate.py` and `candidate.py` require it and `images/build`, on the exact commit, whatever a release or a candidate lists. The name of the other job is not accepted.
3. **The baseline of tolerated findings grows only by the owner's review of the exact commit**, with the words "security baseline reviewed". A finding disclosed later blocks until it is fixed or reviewed.
4. **The judge is `main`'s copy of the tools**, so a pull request does not judge itself.

Details, limits and tests: [document 29, section 9](../29-security-gate.md#9-integration-and-operation-d-126).

## Consequences

- `operational-security` and `images` are red on `main` until the corrected baseline is adopted. That is the true state.
- A pull request that changes a control, the baseline or the third-party content of an image needs an approving review by the owner, after its last commit, and then a new run of the check.
- Why a review and not a repository variable: the automation account can write variables. It cannot approve as the owner.
- The ruleset did not change.
