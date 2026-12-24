# 0.8-09: FHIR validation and the public terminology server, proposal

2026-12-24, **for the owner's decision; nothing is implemented.** No AWS call, USD 0.00. It extends the [triage of 2026-12-23](fhir-validation-triage-0.8-09.md), whose cause and rules stay.

## 1. The problem

Upstream's validation asks `tx.fhir.org`, a public server, about codes. If the server cannot be reached, a correct resource gets errors. It happened on the `v0.7.0` tag run, on upstream's side and on ours. In the evidence kept
from the later runs, 191 validation reports show no such failure: **rare, but outside our control**. The answers of the server can also change without any change in our code, as upstream noted in December.

**What it affects:** the equivalence matrix and the regression. **Not** C1, nor the C2 workload as designed: neither runs this validation. It blocks a claim of full x86_64 equivalence.

## 2. What was tested today

Validator 6.10.4, one synthetic resource with three codes, on this machine:

| Test | Result |
|---|---|
| Reuse the validator's own cache, server unreachable | **fails at start**: it asks the server for its capabilities first |
| Point it at a server over HTTP | refused: only HTTPS |
| Point it at a server on a local address | refused: "non-public address" |
| **Record** the answers through a local proxy, then **replay** them without the server | **works**: same 6 messages as online, the invalid code included; 6 answers, 392 KB |
| Replay with a code that was not recorded | reports an error; it does not pass |

This proves the mechanism on one resource, not on the five validations of the pipeline.

## 3. Alternatives

| | Alternative | For | Against |
|---|---|---|---|
| A | Keep as it is | no work | an outage looks like a defect |
| B | **Label the case "inconclusive: external service"** (the proposal of the triage) | small; honest; no gate relaxed | the case must still be repeated |
| C | **Record and replay** the answers | repeatable; all sides get the same answers; a missing answer is an error | a proxy with a test certificate; recorded answers grow old; new data needs a new recording |
| D | Own terminology server ([FHIRsmith](https://github.com/HealthIntersections/FHIRsmith), the software of `tx.fhir.org`, has a container image) | independent | the validator refuses local addresses, so it needs a proxy too; code systems must be loaded, with their licences; different content can give different results |
| E | Turn terminology off (`-tx n/a`) | no network | the codes are no longer checked: **a weaker test** |
| F | Repeat until it passes | simple | hides failures; against the rules of this project |

## 4. Risks of C, and how to contain them

| Risk | Containment |
|---|---|
| Old answers hide a change of the server | a live run at each upstream release and before any claim; differences are shown, never absorbed |
| Replay hides a real error | unknown requests fail; negative tests with a wrong code and a missing answer |
| Our experiment moves away from upstream | the same replay on every side; the report says "recorded answers", with date and checksum |
| Licences: answers can contain text of LOINC, SNOMED CT and others | not checked yet. Until then the recordings stay out of the public repository |
| The proxy certificate | created for each run, trusted only by the validator's process, one host allowed; never in a deployed image |

## 5. Recommendation

1. **Approve B now.** Implement it after rc.8 is closed, with the rules of the triage: every error of the step must be a failed connection or its consequence; inconclusive is never an approval; every attempt is kept.
2. **Approve C as a study**, after B: the five validations, both architectures, one recording and one replay each. Adopt it only if all messages are equal to the live ones.
3. Reject A, E and F. Keep D as a fallback if C fails.

**Decisions asked:** (1) B, yes or no; (2) the study of C, yes or no; (3) confirm that 0.8-09 blocks the claim of equivalence and not the C2 workload.
