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
