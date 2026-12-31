# 0.8-09: FHIR validation and the public terminology server

2026-12-24. **Decided by the owner (D-121); nothing is implemented.** No AWS call, USD 0.00.

| Decision (D-121) | |
|---|---|
| The public server is unavailable | the case is **inconclusive**, never an approval |
| Recording and replaying the answers | offline study approved (section 6) |
| C2 | **not blocked** by 0.8-09: the validation is not part of that experiment |
| **Limitation, to state in every report** | 0.8-09 **still blocks any claim of equivalence that depends on this validation** |

 It extends the [triage of 2026-12-23](fhir-validation-triage-0.8-09.md), whose cause and rules stay.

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

## 5. Next steps

1. **After rc.8 is closed**, and with its own authorization: implement the label "inconclusive: external service" with the rules of the triage. Every error of the step must be a failed connection or its consequence; every attempt is kept;
   the exit code stays a failure. `docs/28-c2-technical-design.md` and the risk register are also corrected then.
2. Finish the study of section 6. Adoption is a separate decision.
3. Alternatives A, E and F are rejected. D stays as a fallback.

## 6. Study of record and replay

Based on the prototype's six answers, the validator's logs and options, and preserved reports. What was not tested is marked.

| Topic | What was found | Consequence for the design |
|---|---|---|
| **Semantic fidelity** | On one resource, live, recorded and replayed runs gave the same messages, the error included. The validator opens a session on the server (`cache-id`), so an answer can depend on earlier requests | keep the raw status, headers and body. The key is the **whole request**; only the session number and the random number of the expansion profile are ignored, each by an explicit rule. Sessions with content were **not tested** |
| **Operations covered** | seen: capabilities, terminology capabilities, opening the session, validation of a code in a code system and in a value set. Expansions, batches and lookups did not occur in the sample | the list of operations is recorded and compared; a new one stops the run. Coverage of the five real validations: **not tested** |
| **Dependence on the data** | the request contains the code, so other data means other requests | the recording belongs to one dataset. It fits method 2 of the matrix, which fixes the inputs; every other dataset needs its own |
| **Versions of the terminologies** | the validator asks for the **latest** version. The answers name theirs: LOINC 2.83, the international SNOMED CT edition of 2026-07-01, CPT 2027-1 as a partial copy. The server's software had been released the day before the test (FHIRsmith 1.2.2) | the versions and the server's software go into the manifest. "The same result next month" cannot be assumed from the live server |
| **Provenance and integrity** | HTTPS identifies the server; the answers are not signed | manifest with date, server, versions, validator, dataset and commit; SHA-256 of each answer and of the whole; the replay refuses a set that does not match. It proves that nothing changed since the recording, not that the server was right |
| **Missing answer** | the replay returned an error, and the validator reported it as an error | never a pass: the case is **inconclusive: answer not recorded** |
| **Outdated answer** | the replay alone cannot see it | a limit of age, proposed: 30 days and one upstream release. Beyond it, **inconclusive**. A live run compares every message before any claim |
| **Mechanism** | a local proxy and a certificate trusted only by the validator's process; upstream's command does not change | test environments only |

### Licences

| Content | Found | Status |
|---|---|---|
| SNOMED CT | the US National Library of Medicine asks users to [read the licence before redistributing any content](https://www.nlm.nih.gov/healthit/snomedct/snomed_licensing.html); other countries have their own rules | **not cleared** |
| LOINC | its licence page could not be read from here | **not cleared** |
| CPT (American Medical Association) | its licence page could not be read from here | **not cleared** |
| The server software | [FHIRsmith's guide](https://github.com/HealthIntersections/FHIRsmith/blob/main/AIRGAPPED.md): the terminologies "come with their own terms, wherever you run them" | applies to alternative D too |

The answers contain names of codes. **Rule until someone qualified clears it: recordings are never committed, published as artifacts of this public repository or put in an image.** Only the manifest and the checksums may be public.
This may make the solution impractical in public CI, because the jobs would need a private place for the recordings. **It is the main open question of the study.** This is not legal advice.

### No false approval

Tests required before adoption. The first two passed in the prototype, on one resource.

| Test | Expected |
|---|---|
| A code that does not exist, recorded and replayed | the same error |
| A code that was not recorded | not a pass |
| A recorded answer changed by hand | the set is refused |
| An answer recorded while the server was failing (status 5xx, connection lost) | the recording is refused, never stored as an answer |
| An outdated set; another validator; another dataset | inconclusive |
| A valid resource made invalid after the recording | fails, or inconclusive; never a pass |
| The five validations, both architectures, live against replayed | every message equal |

### Assessment

The mechanism is sound and strict. It makes a **comparison between two sides** repeatable. It does not prove conformance today, because its answers belong to the past, so it can support a claim of equivalence only together with a recent live run.
**Recommendation:** first the label, which solves the wrong verdict. Then clear the licences, **before** building anything: without a permitted place for the recordings the rest has no use. Then the test on the five validations.
