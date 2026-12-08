# PAS Subscription validation failure: cause (local experiment, 2026-12-08)

Local only, no AWS: HL7 validator 6.10.4 (`.inputs/validator/`), FHIR 4.0.1, the IGs of
upstream's `prior-auth` mode (Da Vinci PAS, CRD and DTR 2.1.0), terminology by tx.fhir.org. The
resource is the PAS Subscription built by upstream's own `fhir/provider_ehr.py` `subscription()`
(status `active`, as the server stores it). Each variant ran with its own empty `user.home`.

| Variant | Package cache | Resources loaded from `subscriptions-backport.r4#1.1.0` | Result |
|---|---|---|---|
| A | The staged packages installed as `pdr_adapters/inputs.py` does (the tarball extracted as is) | 1 | 6 errors, the same as both sides in CI |
| B | Empty; the validator downloads and installs every package itself (as in upstream's CI cache) | 24 | 0 errors |
| C | As A, with only that package's shipped `package/.index.json` removed | 24 | 0 errors |

**Cause (measured).** The published tarball of `hl7.fhir.uv.subscriptions-backport.r4#1.1.0`
(SHA-256 `083c7b36…43ea`, the one pinned in `tools/inputs/inputs.lock.json`) ships a
`package/.index.json` that lists 0 files, while the package holds 23 resource files. The
validator trusts a package's index when present: from A's cache it loads no extension, so
`backport-filter-criteria` and `backport-payload-content` cannot be resolved. When the validator
installs the package itself (B) it writes a new index (23 files), as it does when the index is
missing (C). Of the 48 staged packages this is the only one whose shipped index is incomplete
(`hl7.fhir.us.core.3.1.1` has no index but also no resources: an alias package).

So the failure is in this repository's installation of the staged inputs, shared by both sides,
not in the adapters nor in upstream; this confirms the hypothesis recorded in
`tools/equivalence/volatile.json`, with a more precise mechanism (an incomplete shipped index,
not a missing dependency). Logs and outputs of the three runs are local (`.build/pas/`), not
published.
