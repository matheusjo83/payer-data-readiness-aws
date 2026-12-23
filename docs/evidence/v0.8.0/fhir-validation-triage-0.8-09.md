# 0.8-09: why the FHIR validation differed on the v0.7.0 tag

Status: **cause established on 2026-12-23, offline, from the archived artifacts.** The proposal in section 3 is not implemented and needs the owner's decision. No gate,
threshold or exclusion was changed. The v0.7.0 result stays as recorded: NOT SHOWN EQUIVALENT for the matched x86_64 case.

## 1. What was found

Run [48678520244](../v0.7.0/tag-run-48678520244/README.md), tag `v0.7.0`, suite `ci-matched`:

| Side | Step | Errors | Cause of each |
|---|---|---:|---|
| Upstream, x86_64 | `fhir-validate-pdex` | 42 | all 42: the connection to the public terminology server `tx.fhir.org` failed; 42 warnings say the same |
| Adapted, x86_64 | `fhir-validate-provider` | 4 | 2: the same connection failure. 2: a value-set binding error on the same two resources |
| Control, x86_64 | validation | 0 | |
| All three sides, arm64 | validation | 0 | |

- The two binding errors are read as a **consequence** of the lost connection: without the server, the validator does not emit the note that upstream uses to classify such a
  code as unverifiable. This step is inferred, not demonstrated.
- The failure appeared on upstream's own side as well as on the adapted side. The data and the adapters are not the cause.
- Upstream v3.10.0 does not change `fhir/validate.py`. The dependency on a live external server **remains**, and the same failure can return in any run.

## 2. What this does not show

That the two sides are equivalent on that tag. A comparison that could not be made is not a comparison that passed.

## 3. Two kinds of failure, kept apart

| | External unavailability | Functional failure |
|---|---|---|
| Meaning | the validator could not ask the terminology server | the validator got its answer and the resource is wrong |
| Evidence | the error names a failed connection to that server | any other error |
| What it says about the resource | nothing | it does not conform |
| Result of the case today | **failed** | **failed** |
| Result of the case under the proposal | **inconclusive: external service**, still a failing exit code | **failed**, unchanged |

## 4. Proposal, for decision

1. The label "inconclusive" needs **every** error of the step to be a failed connection, or a binding error on a resource that has such a failure. One other error is
   enough for "failed".
2. Inconclusive is **never** an approval. The case stays NOT SHOWN EQUIVALENT, satisfies no gate, and is not left out of the report.
3. The whole case is repeated on the same commit, on all three sides. Every attempt stays in the record. There is no automatic retry until it passes.
4. No gate, threshold, exclusion or list of known errors changes.

Today's behavior is kept until the owner decides. A local terminology server would remove the dependency, but it changes what upstream validates against. It is not
proposed.
