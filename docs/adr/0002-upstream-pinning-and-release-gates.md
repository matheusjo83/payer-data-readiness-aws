# ADR 0002 — Upstream consumed only as pinned releases; machine-readable release gates

Status: **accepted** (approved 2026-12-07, D-09 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.1.0

## Context

Upstream `main` was 43 commits past its latest release (v3.5.0) at assessment, with work toward
v3.6.0 (performance and identity changes that alter benchmark results). Mixing released and
unreleased upstream code would make the AWS results impossible to attribute.

## Decision

- [`upstream.lock`](../../upstream.lock) pins one upstream release by tag **and** commit SHA
  (v3.5.0, `fb4d005`), its tool versions, and (from v0.3.0) its container images by digest.
- Upstream `main` is never consumed; it may be read for planning.
- No automatic upgrades. A new upstream release triggers an impact assessment (release notes
  against the [compatibility matrix](../compatibility-matrix.md)) and an approval before the lock
  changes.
- [`release-gates.json`](../../release-gates.json) declares, per AWS release: required upstream
  version and commit, previous AWS release, tests, evidence, maximum authorized AWS spend,
  whether cloud deployment is permitted and whether human approval is required. From v0.4.0 CI
  refuses to promote a release (tag) whose gate is not met.
- Upstream work planned for v3.6.0–v3.8.0 is not re-implemented here.

## Consequences

AWS v0.5.0–v1.0.0 stay blocked until their upstream releases exist. If upstream changes its
roadmap, the AWS roadmap changes only after an impact assessment and approval.
