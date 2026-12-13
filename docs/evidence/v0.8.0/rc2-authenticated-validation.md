# rc.2: first authenticated results after ADR 0014 (2026-12-13)

Recorded 2026-12-13. Each step below ran under the owner's authorization. Figures are
**measured** unless labelled. Logs and plan files are kept outside the repository in an
owner-only folder; the copies used here have the account, every ARN and the state bucket name
removed. Implementation record: [rc2-implementation.md](rc2-implementation.md).

## 1. Sequence

| Time (UTC) | Step | Result |
|---|---|---|
| before 21:03 | the owner disables `campaign.yml` | `disabled_manually`; `cleanup.yml` stays `active` |
| 21:03:04 | the owner merges #62 (`5dd0b22`) | — |
| 21:03:58 | cleanup plan for `smoke-12131709-1158`, run 49163578314, **new code, old IAM** | `inconsistent` (exit 3): `listing error in kms`, `listing error in messaging`; the other 11 services read without error |
| 21:19:01 to 21:19:14 | guardrails `plan -out` from `5dd0b22` | `2 to add, 5 to change, 0 to destroy` |
| 21:20:44 to 21:21:01 | apply of that saved plan (SHA-256 `5cfcc581…1233` checked first) | `2 added, 5 changed, 0 destroyed` |
| after the apply | post-apply plan | `No changes`; watchdog schedule `DISABLED`; Lambda environment only `PDR_REGISTRY_URI` (dry run) |
| 21:22 | cleanup plan again, run 49165544900, new IAM | `inconsistent` (exit 3): **`listing error in messaging` only**; KMS now read |

Both cleanup plans: guards `inputs`, `identity` and `registry` passed; 0 eligible resources, 0
actions; lease `held` by run 49138425217 (expired at 19:35:19Z by time; **not proof** of a clean
environment). The plan report's `registry` field is `null` by design: `cleanup.py` fills it only
when `execute` writes the registry. The registry entry itself, read read-only from the owner's
profile, exists with status `active` and `expires_at` 23:09:09Z (an expiry, not proof). The sanitizer found nothing to
replace in either artifact. Execute and verify were skipped in both.

## 2. Guardrails plan compared with the hypothesis

Hypothesis (implementation record, section 8): 2 to add, 4 to change. Measured: 2 to add, **5**
to change. The fifth is the watchdog Lambda: it packages `lifecycle/`, where `inventory.py` and
`teardown.py` changed (D2). Only `source_code_hash` changed; runtime, handler, architecture,
memory, timeout, role, reserved concurrency and environment were equal before and after.

The four planned policies were compared statement by statement with
`rendered-policies.json` (account and VPC normalized): **identical**. Statements added: audit
`CampaignBucketReads`, `InventoryListings`, `InventoryTagReads`; cleanup
`BucketConfigurationRemoval`, `InventoryListings`, `InventoryTagReads`; deploy
`AlertTopicCreate`, `AlertTopicChange`, `DatabaseSecretKey`. Changed: cleanup `RemoveTagged`,
guardrails `DenyPermanentRemoval`. None removed. The ECS and RDS service-linked roles were
created with their custom description (hypothesis confirmed). 39 resources unchanged; 9 drift
entries, no action.

## 3. The remaining `messaging` error (new finding, D2)

`iam:SimulatePrincipalPolicy` on the real cleanup role (read only, owner's profile):

| Action | Resource | Decision |
|---|---|---|
| `sns:ListTopics` | `*` | allowed |
| `sns:ListTagsForResource` | a campaign topic | allowed |
| `sns:ListTagsForResource` | **the guardrails alert topic** | **explicit deny** (`pdr-github-guardrails`, `DenyAlertTopicChanges`) |
| `sqs:ListQueues` | `*` | allowed |
| `sqs:ListQueueTags` | a queue | allowed |

The account has 0 queues and 1 topic, the guardrails alert topic. The inventory read the tags of
every listed topic; `DenyAlertTopicChanges` denies `sns:*` on `pdr-guardrails-*`, tag reads
included. The first run's `messaging` error had the same cause plus the missing SQS reads.

**Why the offline matrix missed it (negative result).** Its inventory rows evaluated each tag
read on a campaign resource only. The listings return every resource in the account, permanent
ones included. The watchdog function had been found that way and identified by the code; the
guardrails topic had not. The matrix now also has rows for the tag reads the inventory makes on
permanent resources (the registry repository and the watchdog log group: allowed) and for the
guardrails topic (denied, identified by the code). The other 11 services were read without
error by the real role, which is the stronger evidence for them.

**Correction (ADR 0014, D2 amendment).** The same rule as for the watchdog: the guardrail is not
weakened to let a read pass (the ADR's rejected alternative). The inventory identifies the
guardrails alert topic by its exact name `pdr-guardrails-alerts` in the account and region it
lists, records it under `protected` and never reads its tags. Any other topic in the
`pdr-guardrails-*` name space, in another region or malformed raises, so the service is an error
and the run is not clean. `DenyAlertTopicChanges` is unchanged.

**A weaker identity than the watchdog's (recorded limitation).** `ListTopics` returns only the
ARN, and every other read of that topic is denied, so the identity is the exact name in the
listed account and region. The watchdog adds its execution role. No GitHub role may create,
change or delete a topic in that name space (`DenyAlertTopicChanges`; `AlertTopicCreate` only on
`pdr-<env>-*-alerts`).

**No IAM change and no apply.** The code runs from `main` in `cleanup.yml`. The guardrails plan
will show a Lambda code hash change (the watchdog packages `inventory.py`) until a later
authorized apply. That is not a functional change: the watchdog stays disabled and in dry run.

## 4. Next steps (each under its own authorization)

1. Merge of the correction (manual).
2. Cleanup plan again. Expected (hypothesis): `consistent`, 13 services read, the guardrails topic
   under `protected`, 0 eligible resources.
3. Execute with the confirmation, verify, independent audit and registry reconciliation.
4. Optional: `tools/checks/iam_simulate.py` over the whole matrix.

## 5. EEF record

Defects found by authenticated validation after the offline implementation: 1 (the guardrails
topic tag read). Owner interventions in this sequence: 5 (disable, merge, two dispatches, apply
authorization). Rework: 1 correction pull request. An IAM-level alternative (excluding the tag
read from the deny) was drafted and dropped before review because it contradicts the ADR's
rejected alternative. Cost of the sequence (estimate): no charge (IAM, the Lambda code update,
read-only calls). No indicator is filled with zero for what was not collected. The experiment is
not classified as a success. NOT SHOWN EQUIVALENT is kept.

## 6. Recovery: cleanup plan clean, first execute refused (2026-12-13, after #63)

| Time (UTC) | Step | Result |
|---|---|---|
| 21:56:00 | the owner merges #63 (`68de13a`) | — |
| 22:14:27 | cleanup plan, run 49171125364 | **`clean`**: 13 services read, no inconsistency, 0 eligible resources, 0 actions; the D2 validation under the real cleanup role is complete |
| 22:16 to 22:17 | cleanup **execute**, run 49171278579 (owner-authorized; `confirm` set, evidence `keep`) | plan job `clean`; execute job took the lease over from the campaign (generation 2, `takeover from campaign (external check)`) and stopped before any action: **`inconsistent`, "the plan handoff cannot be checked without its salt"**; verify job `inconsistent`, no registry write, **lease released** with outcome `inconsistent` (its normal path: the execute job leaves the lease to verify) |

State afterwards (read only, owner's profile): lease `released` (generation 2, outcome
`inconsistent`); registry entry `active`, unchanged. No resource was touched. The environment
`aws-campaign-cleanup` asked for no review, so there was no approval step to see.

**Two defects in the keyed plan handoff (since `173f6dc`, A-71; not from rc.2).** The salt did
reach the execute job (the step's environment shows a 64-character value).

1. `compare_with_plan` read an empty hash list as a missing one (`not plan.get("hashes")`), so
   an empty plan, the expected plan for a deployment that created nothing, could never pass.
2. `allowed_keys` iterated the `Assessment` itself, which is not iterable: any non-empty plan
   would have raised `TypeError` in the execute job after the lease was taken.

No unit test covered the keyed path (only the workflow template's wiring); the simulation and
A1b used the full plan. Correction: an empty list is valid, but it must agree with its
`eligible_count` and, with no hash to show it, with its `check` under this salt; `allowed_keys`
iterates the keys. New tests: `tests/test_cleanup_handoff.py` (7) and two fake-cloud runs of the
`cleanup.yml` path (`test_03a`, `test_03b`), each failing without the correction. Five code
mutations, all detected.

**Salt visible in the public step logs (0.8-53), assessed and fixed in the same pull request.**
The handoff's docstring says the salt never appears in a log, but GitHub prints each step's
environment and the repository is public, so the salt (log) and the hashes (artifact) are both
readable. Masking would drop the value from the job outputs. Risk: the only non-public part of
an eligible key is the account ID (inside ARN-shaped keys such as task definitions), and 10^12
guesses can be tested offline. Exposure so far: none (every keyed handoff published had an empty
hash list; the non-empty path raised before this fix). Fix: the account ID is replaced in each key
before it is hashed, so a public salt confirms only names already derived from the public
deployment ID. No secret, workflow or IAM change. Test:
`test_a_public_salt_does_not_reveal_the_account`; one more mutation, detected.

**My error.** Before the execute, I described what verify writes on success but not that a
failed execute still ends with verify releasing the lease. The release is the designed path
(not a forced release, not `audited-clean`), and nothing was deleted. Next time the owner sees
both outcomes before authorizing.

**EEF.** Defects found by the authenticated recovery: 2 (both pre-existing), plus 1 design gap
(0.8-53), all fixed in one pull request.
Owner interventions: 3 more (merge, two dispatches). Cost (estimate): no charge.

**Next (each under authorization):** merge of the correction; cleanup plan; cleanup execute
again (expected, hypothesis: execute `clean` with 0 actions; verify `clean`, registry
`audited-clean`, lease released); the independent audit.
