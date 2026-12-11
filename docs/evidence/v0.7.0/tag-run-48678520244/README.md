# Equivalence on tag v0.7.0: run 48678520244

Recorded 2026-12-10, after the release. This record is an **addendum** to the
[v0.7.0 release notes](../../../releases/v0.7.0.md). It changes no gate, threshold, volatile entry
or earlier evidence. The release's runtime anchor stays
[run 48669477693](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48669477693)
at `5faaa85`.

## Source

| Item | Value |
|---|---|
| Workflow run | [48678520244](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48678520244), event `push` of tag `v0.7.0`, created 2026-12-11T00:06:08Z |
| Commit | `5498330`; documentation-only changes since `5faaa85` |
| Artifact | `equivalence-reports`, 53,092 bytes, digest `sha256:789b79ef53370f2592a3a9f1bf85a4ca79a9d6782ad3d23ac0d6d015a8ec7e33`, expires 2027-03-11 |
| Files here | the artifact's twelve `equivalence.{md,json}`, unchanged; `SHA256SUMS` lists their hashes. Sensitive-value scan: 0 findings |

## Result (measured)

| Case | Verdict |
|---|---|
| ci-matched x86_64 | **NOT SHOWN EQUIVALENT** |
| ci-matched arm64 | EQUIVALENT |
| scale x86_64 | EQUIVALENT |
| scale arm64 | EQUIVALENT |
| ci (unseeded) x86_64 | NOT SHOWN EQUIVALENT (data diagnostic); functional CI verdict **PASS** |
| ci (unseeded) arm64 | NOT SHOWN EQUIVALENT (data diagnostic); functional CI verdict **PASS** |

**Formal record: ci-matched x86_64 at the v0.7.0 tag is NOT SHOWN EQUIVALENT.** Full equivalence of
v0.7.0 on x86_64 is not claimed until backlog item 0.8-09 is resolved.

## ci-matched x86_64 details

From [`report-ci-matched-x86_64/equivalence.md`](report-ci-matched-x86_64/equivalence.md):

- **Step outcomes.**
  - The reference (upstream) failed `fhir-validate-pdex`.
  - The adapted run failed `fhir-validate-provider`.
  - Neither failure occurred on both sides.
- **Upstream repeat control.** It failed its workload checks: its reference failed
  `fhir-validate-pdex`, and its repeat did not. Upstream alone is therefore not reproducible on
  this step at identical inputs.
- **Data.**
  - dbt results (402 nodes): no differences.
  - Dataset fingerprints: equal.
  - Row counts of every relation: equal.
  - The three Gold relations that differ (`cdc_latency`, `cdc_slot_lag`, `load_reliability`) also
    vary between upstream runs.
- **Unexplained report values.** They are all in `fhir_validation_provider-access/summary.json`
  (Basis pharmacy errors and top messages), which is the output of the step that failed on the
  adapted side.

## Interpretation (hypothesis, not established)

Matched inputs and an identical runtime gave different FHIR validation outcomes on both the
upstream and adapted sides, on different validation steps. This points to run-to-run instability
in FHIR validation, for example terminology lookups or worker ordering, rather than to an
adapter difference. The hypothesis is consistent with the earlier
[FHIR pre-stop diagnostic](../a62-fhir-pre-stop.md), but this run does not prove it. It is not
presumed expected, and no exclusion is added for it.

## Follow-up

Backlog item 0.8-09 in the [release plan](../../../04-release-plan.md#aws-v080--c1-prerequisites-and-open-items):
triage the instability on the archived artifacts first, then repeat the matched x86_64 case.
Any fix is a separate, reviewed change. It is never part of the OIDC and IAM work, and it never
changes the acceptance rules.
