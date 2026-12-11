# Integrity of the security suites

Recorded 2026-12-11. Requested by the owner's authorization of 2026-12-11, section 1. Base:
`main` at `3b0bfc4`.

## 1. Why

On 2026-12-11, two merges resolved a conflict in `tools/checks/lease_mutations.py` by keeping one
side only.

| Merge | Lost | Found by | Restored in |
|---|---|---|---|
| `386a968` (main into #16) | 18 watchdog mutations, backlog row 0.8-13 | a file-by-file comparison after the merge | #19 |
| `3aba118` (main into #21) | 9 A-81 mutations (registry protection, digest record, campaign guard) | counting the runner's list after the merge (72 instead of 81) | #21, commit `ebc7e49` |

The suites still passed both times: a mutation that is not listed never runs. A count would not
have been enough either, because other mutations were added in the same merges.

## 2. The control

`tools/checks/security_integrity.py` (standard library only; in the CI `checks` job):

- **Registers.** Every required scenario is registered by a stable identifier in a JSON file under
  `tools/checks/required/`, one file per change or control group.
  - A change adds its own file. A merge that keeps one side of a mutation list therefore cannot
    also drop another change's register: new files do not conflict.
  - Identifiers: mutation names, unit tests as `module.Class.method`, Terraform test runs as
    `path::run`.
- **What fails:**
  - a registered mutation missing from its runner;
  - a registered mutation whose target text no longer occurs exactly once, meaning the control
    itself was removed or rewritten;
  - a registered unit test or Terraform test run that no longer exists;
  - a mutation in a runner that no file registers;
  - an identifier registered twice;
  - a retirement without its reason and decision.
- **Legitimate removal.** Move the identifier to the file's `retired` list, with `reason` and
  `decision` (an approval ID or a pull request).

The initial registers come from `main` at `3b0bfc4`:

| Register | Lease mutations | IAM mutations | Unit tests | Terraform runs |
|---|---:|---:|---:|---:|
| lease | 15 | | 28 | |
| cleanup | 13 | | 44 | |
| campaign-controller | 15 | | 38 | |
| watchdog | 18 | | 36 | |
| break-glass | 11 | | 22 | |
| lifecycle-simulation | | | 34 | |
| iam-guardrails | | 23 | 13 | 45 |
| repository-hygiene | | | 45 | |
| security-integrity | | | 11 | |

Each open pull request that adds scenarios carries its own register: #21 (A-81) and #22
(test 20).

**IAM mutations in CI.** They ran only locally until now. The `terraform` job now runs
`tools/checks/iam_mutations.py` after `check.sh`, with mocked providers and no credentials.

## 3. Tests

`tests/test_security_integrity.py` covers six cases:
- the 18-mutation drop of `386a968` fails, naming each mutation;
- a drop hidden by an unregistered addition (same count) fails;
- a control removed from the code fails, even though its mutation is still listed;
- a removed unit test or Terraform run fails;
- a retirement passes with a reason and a decision, and fails without them;
- duplicates, unreadable files and an empty register directory fail.

## 4. Limits

- The check proves that each scenario is still present and still aimed at existing code. It does
  not prove that the scenario still detects anything. That is the job of the mutation runs (CI
  `adapters` and `terraform` jobs) and of the test runs.
- Unit tests outside the registers are not required. A new security test should be added to its
  change's register.
- **Rule for whoever resolves a conflict in a mutation list:** keep both sides. This check
  reports a resolution that does not.
