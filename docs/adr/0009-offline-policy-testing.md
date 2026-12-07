# ADR 0009 — Offline policy tests with `terraform test` and mocks, not conftest on plan JSON

Status: **accepted** (approved 2026-12-07, D-21 in docs/05-approvals.md) · Date: 2026-12-07 · Release: AWS v0.2.0 · Supersedes: the "policy tests
(OPA/conftest) on a plan produced with mocked providers" clause of
[ADR 0007](0007-infrastructure-as-code.md); the rest of ADR 0007 stands.

## Context

ADR 0007 planned OPA/conftest policies on the JSON of a plan produced with mocked providers.
The Terraform documentation (v1.17.x, read 2026-12-07) shows that this plan cannot be produced:
`terraform test` has no option that writes a plan file or plan JSON, and `mock_provider` works
only inside `terraform test`. A plan JSON would need a real provider configuration (fake
credentials, endpoints redirected) or an emulator, against the USD 0.00, no-AWS-call rule of
releases v0.1.0–v0.4.0. Alternatives are compared in
[10-iac-design.md §4.2](../10-iac-design.md#42-offline-policy-testing).

## Decision

- Safety properties of the infrastructure are asserted in `terraform test` files with
  `mock_provider` (`command = plan`, `assert`, `expect_failures`, `override_data`), per module and
  per root, for every deployment profile.
- Whole-configuration rules are also enforced statically with Checkov and TFLint on the HCL.
- JSON artifacts that are not plans (Step Functions definitions, rendered IAM policy documents)
  are checked with Python `unittest`.
- No real provider configuration and no emulator are used for validation before v0.8.0.

## Consequences

No reviewable plan JSON before the smoke test; the release notes list what is asserted and what
only the smoke test can show. Rego is not introduced. If a later Terraform release can export a
mocked plan, this decision is revisited in a new ADR.
