# Phase 12 referential audit proposal

Integrate only after the upstream auditor, mappings, profiles and fixtures have
a validated release and the owner approves a new pin. Reuse that release's
pre-publish checks, post-publish evaluator, incremental checks, negative
fixtures and evidence schema. Keep the AWS work to execution and evidence
delivery. See the [compatibility matrix](../compatibility-matrix.md).

Use the existing Step Functions and ECS Fargate components for short-lived
audit tasks. Run the upstream pre-publication gate against the same immutable
Gold snapshot used for publishing. After publication and after a controlled
increment, use the upstream auditor independently against HAPI. Keep Patient
Access and Provider Access extracts, credentials, joins and reports separate.
Read through the permitted FHIR interface with paged or streamed NDJSON if
supported by the reference auditor. Use bounded batches or spill to ephemeral
storage for joins against Gold. Use consistent publication boundaries or
watermarks and record them so rows from different publish epochs cannot mix.

Prefer task-local storage for raw extracts. Use an access-restricted temporary
S3 prefix with expiry only if the reference workload exceeds the disk envelope.
Keep staging and evidence permissions separate, with audit-specific read-only
access to required snapshots and HAPI scopes and write access to its own
evidence prefix. Keep raw resources, tokens and credentials out of retained
evidence. Retain sanitized per-access counts, missing and unresolved reference
summaries, profiles, mapping hashes, fingerprints, fixtures, commands and
checksums. Apply existing watchdog, timeout and teardown controls to any
separately authorized campaign.

Alternatives for review are a separate ECS task for independent accounting
and least privilege, or a serial command in the existing pipeline task where
the same credentials and resource limits are sufficient. Prefer the independent
task subject to the reference auditor's interface. Use no permanent compute.

Measure 1× locally first, then measure CPU time, wall time, peak memory, disk
high-water mark, streamed bytes, requests and retry counts at 10× and 30×
in an approved environment. Estimate incremental Fargate cost from measured
task seconds times vCPU and memory rates, plus extra ephemeral storage, any
S3 requests and storage, logging and extended database lifetime. Price using
the approved campaign region and snapshot. Record estimates and actual costs
separately. Keep performance runs isolated from audit work and preserve their
existing data, time boundaries and quality gates.
