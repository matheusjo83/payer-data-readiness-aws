# Evidence Collector for C1 (offline implementation, 2026-12-13)

> **Update (ADR 0012, EEF adoption).** The Evidence Collector is the AWS collection
> implementation of the Experimental Evidence Framework. Every package now also carries
> `results/eef/`: the `pdr.cec/1.0` document, the kit's report and its EEF manifest. The
> indicator total, reconciled with the profile, is **72 = 58 required + 10 complementary + 1 C2 +
> 2 C3 + 1 future**; the earlier "9 complementary" was a counting error in this record. See
> [EEF on AWS](eef-aws.md).

The C1 campaign must leave enough evidence to show that the workload worked, which architecture
was actually used, and what the run cost. That evidence also has to support later technical
publications. The infrastructure is temporary, so the evidence is collected, sanitized, hashed and
exported **before** the resources that produced it are destroyed.

This record covers:
- the coverage review;
- the design and what was reused;
- the contract;
- the offline implementation and its tests.

Nothing here ran against AWS. The example package is a **fixture**: every value in it is classified
`simulated`.

## 1. Existing coverage and gaps (inventory)

| Evidence needed | Source | Existing component | Before | Gap | Implemented now | Incremental cost (estimate) | Campaign |
|---|---|---|---|---|---|---|---|
| Identity: code, authorization, workflow | candidate check | `candidate.py` (ADR 0011, #53) | partial: a commit only | five identities | `identity.json` read into the package | none | C1 |
| Image digest, scan, SBOM, provenance | `publish.yml` | digest record, `image_digests.py` | yes | not in the run's package | indicators from `images/digests.json` | none | C1 |
| Planned infrastructure | `terraform show -json` | `check_plan` in deploy | checked, not kept | resource types, compute, database, machines, logs | `deploy/infrastructure-planned.json` (allowlisted fields) | none | C1 |
| Provisioning time | deploy stage | stage timestamps | total only | plan and apply durations | `timings` in the deploy record | none | C1 |
| Observed infrastructure | tag inventory (cleanup role) | `inventory.collect` in destroy | used, not kept | inventory before removal | `destroy/infrastructure-observed.json` | none | C1 |
| Executions, states, tasks, exit codes, retries, throttling, timeouts | Step Functions history (run role, `states:GetExecutionHistory`, already granted) | `wait_execution` (status only) | status only | the whole history | `smoke/orchestration/<machine>.json`, collected right after each execution | none (history reads are not billed) | C1 |
| Step results: seconds, memory, CPU, published files and bytes | `pdr-step`'s final JSON line in the task logs (run role, `logs:FilterLogEvents`, already granted) | `pdr-step` writes it | in the logs only | parsed and kept | `smoke/steps/<machine>.json` | under USD 0.001 (log scan of one campaign) | C1 |
| dbt test summary | dbt's final line in the task logs | none | no | parsed when printed | `quality.dbt_summary` (complementary) | none | C1 |
| FHIR resources per type | upstream output | none | no | not printed in a parseable form | recorded as `not_available` | none | C1 complementary |
| FHIR validation, CRD/DTR/PAS, latency | C2 and C3 workloads | k6 gate (C3) | no | out of C1's scope | reserved (`not_applicable` in C1) | none | C2, C3 |
| Database and per-task CloudWatch metrics | CloudWatch `GetMetricData` | none | no | no role holds the permission | recorded as `not_available`; IAM proposal in section 8 | proposal only | future |
| Costs | cost model, cost guard, report | `campaign_costs`, `cost_guard`, `execution_cost_estimate` | yes | indicator form | indicators, classified `estimated` | none | C1 |
| Billed cost | Cost Explorer | `billing.py` (0.8-05) | later | billing lags | `cost.billed_usd` `not_available` at the run | USD 0.01 per query, later | after C1 |
| Cleanup and audit | destroy and audit records | `stage_destroy`, `stage_audit`, `stage_report` | yes | indicator form, final package | final phase in the report | none | C1 |
| Sanitization, manifest, checksums | `sanitize.py`, `evidence.py` | upstream package format | yes | — | reused unchanged | none | C1 |
| Export outside the cloud | evidence bucket, download and verify | `stage_export`, `verify_evidence` in destroy | yes | — | reused; the package is now the collector's | under USD 0.001 (about 40 objects) | C1 |
| Engineering effort | `WORK_LOG`, effort records, PR times | effort records | partial | consolidation | [effort consolidation](effort-consolidation.md) | none | article |

## 2. Design

A component, not a service. The Evidence Collector is `tools/evidence/collector.py`:
- the campaign controller's stages call it, with the permissions those stages already hold;
- its packager works offline.

No new AWS resource, permanent service, role or permission is created.

| Phase | Stage (role) | Collected | Kept in |
|---|---|---|---|
| Before | preflight (no AWS) | the candidate's identities | `preflight/identity.json` |
| Before | deploy (deploy role) | planned infrastructure; plan and apply durations | `deploy/infrastructure-planned.json`, `timings` |
| During | smoke (run role) | after **each** execution: its history, then its steps' log lines | `smoke/orchestration/`, `smoke/steps/` |
| Pre-cleanup | export (run role) | the package so far, sanitized and hashed; uploaded to the evidence bucket, downloaded and verified | `export/evidence/`, the evidence bucket |
| Cleanup | destroy (cleanup role) | the tag inventory before anything is removed | `destroy/infrastructure-observed.json` |
| After | report (no AWS) | the final package: cleanup, audit and completeness | `report/evidence/` |

**Incremental preservation.** Each stage's records are uploaded as that job's artifact as soon as
the job ends. This is unchanged. So an interruption loses at most the stage that was running.

**Order kept.** The C1 executions run in their dependency order:
1. `prepare`: seed, PBM and Synthea, sequential, with the prepared data and its SHA-256 manifest
   in S3;
2. the lakehouse full refresh;
3. the SMART key writer.

Then come export, cleanup, the independent audit and the report.

## 3. Collection profile (the AWS side of the EEF)

[`tools/evidence/aws-profile.json`](../../../tools/evidence/aws-profile.json): first published as `pdr-evidence-contract 1.0.0`, renamed `pdr-aws-evidence-profile 2.0.0` by [ADR 0012](../../adr/0012-eef-adoption.md). It is the AWS collection profile of the EEF, not a separate specification; the exchanged document is `pdr.cec/1.0`.

**Indicators.** There are 72 indicators. Each has a name, category, scope, tier, unit, definition,
method and source.

**Scope.** Each indicator is one of:
- `common`: comparable between clouds by definition;
- `aws`: an AWS-specific form, for example Terraform resource types;
- `architecture`: depends on the chosen architecture.

**Record fields.** Each record carries the name, value, unit, classification, source, timestamp,
window, method, run, contract version and limitations.

| Classification | Meaning |
|---|---|
| `measured` | observed in this run by the named source |
| `estimated` | from a model or list prices, not observed |
| `simulated` | produced offline; never evidence of a cloud run |
| `not_available` | the source did not provide it in this configuration (value null, with the reason) |
| `not_applicable` | does not apply to this campaign |
| `inconclusive` | observed, but the observation does not decide the value |

**Comparability across clouds** comes from the definitions, the experimental conditions and the
collection method, not from equivalent service names. GCP and Azure can adopt the same contract,
but their repositories are not changed here.

| Tier | Count | Effect |
|---|---|---|
| `c1-required` | 58 | Any one not `measured` or `estimated` makes (`not_applicable` counts only where the indicator declares `not_applicable_when`; none does in 2.0.0) the evidence incomplete. The report then never says success, and the second C1 execution is refused. |
| `c1-complementary` | 10 | Collected when available; a gap is recorded and never blocks. |
| `c2` / `c3` | 1 / 2 | Reserved: FHIR validation; CRD, DTR and PAS; latency. |
| `future` | 1 | Database metrics (needs a permission no role has). |

Grouped, these are the required C1 indicators:
- **Identity:** provider, region, campaign, deployment, start and end, code commit and tag,
  authorization commit and approval row, workflow ref and run, image digest, upstream, Terraform
  and providers.
- **Infrastructure:** planned resources by type, compute, database and orchestration; observed
  resources by kind; plan, apply and deploy seconds.
- **Orchestration:** executions, states, task exit codes, startup and run seconds, failures,
  retries, throttling, timeouts, cancellations, workload seconds, stage outcomes.
- **Data and quality:** step results, functional success, published artifacts, the SMART key
  writer.
- **Performance:** peak memory per step.
- **Security:** stage identities, image scan, SBOM and provenance, lease.
- **Costs:** estimate, cost guard, infrastructure hours, execution estimate.
- **Cleanup and audit:** cleanup seconds and outcome, evidence bucket, residual count, audit result,
  lease status, audited-clean.

The complementary C1 indicators are:
- Python and dbt versions;
- the generator settings;
- log retention;
- the dbt summary;
- FHIR resources per type;
- mean CPU;
- throughput;
- historical controls;
- the billed cost.

## 4. Package

The package keeps the existing format (`tools/lifecycle/evidence.py`): `manifest.json` with facts
and their provenance, `results/`, `LIMITATIONS.md`, `REPRODUCE.md`, and `SHA256SUMS` over every
file. It is sanitized before hashing, so it stays compatible with upstream's `evidence.py verify`.

The directory is `evidence/aws/<release>/<campaign>/<deployment_id>/`:

```
manifest.json  SHA256SUMS  LIMITATIONS.md  REPRODUCE.md
results/
  provenance.json  environment.json  contract.json
  summary.json  summary.csv  summary.md
  identity/  infrastructure/  orchestration/  execution/  data-quality/  fhir/
  performance/  security/  costs/  cleanup/  audit/        (indicators.json and source files)
```

**Offline example:**
- location: [`evidence-collector/fixture-aws/`](evidence-collector/fixture-aws/v0.8.0-rc.1/C1-smoke/smoke-01011000-fixture/results/summary.md);
- generator: `python -m tools.evidence.collector fixture --out DIR`;
- it is labeled FIXTURE in its summary, its `LIMITATIONS.md` and its manifest
  (`evidence.fixture: true`);
- every value is `simulated`, so it is never complete.

## 5. Persistence, export and retention

| Copy | Where | Lifetime | Purpose |
|---|---|---|---|
| Stage records and packages | GitHub Artifacts of the campaign run | the workflow's retention (90 days) | transport, verification, the second execution's gate |
| Pre-cleanup package | the campaign's evidence bucket | kept unless the export was verified from a download (A-67); then removed with the deployment | independent of the job runner, during the run |
| **Durable copy** | this repository, `docs/evidence/v0.8.0/campaigns/aws/<release>/<campaign>/<deployment_id>/`, by pull request after the run | permanent | the article's source; the candidate's delta accepts it as added only (ADR 0011) |

- **No new storage, and no retention changes.** The final package is small JSON, CSV and
  Markdown (the fixture is about 240 KB). No large upload goes to GitHub.
- **Raw data stays out.** Raw data, even synthetic, is never packaged. Only counts, hashes and
  summaries are.

## 6. Sanitization and integrity

- **Allowlists first.** Plan, inventory and task summaries keep allowlisted fields only. They
  never keep ARNs, account IDs or endpoints. A task family is taken from its ARN; the ARN itself
  is not kept.
- **Then the shared sanitizer.** Every file passes through `tools/security/sanitize.py` (the
  patterns shared with `check_repo.py`) before it is hashed.
- **Integrity.** SHA-256 covers every file. A download is verified before the cleanup may remove
  the evidence bucket, and the final package is verified as well. Tampering is detected (test).
- **Isolation and idempotence.** Each deployment has its own directory, and rebuilding the same
  records gives the same sums (test).

## 7. Behaviour under failure

- **Collection never fails the stage.** A collection failure (a denied call, a throttle or a
  parse error) is recorded in the stage's `evidence_errors`, and the gap appears in the
  completeness. The stage outcome does not change, and the cleanup is never held back.
- **What remains is kept.** A missing record leaves the indicators it would feed as
  `not_available`, with the reason.
- **The report never overstates.** It says success only when the run is clean **and** every
  required indicator is satisfied. With gaps it says `clean: true` and outcome failure, with the
  reason stated. The second C1 execution needs `report.evidence.complete`.
- **The export has its own check.** If the export's package or verification fails, the evidence
  bucket is kept, exactly as before.

## 8. Costs and IAM

- **Incremental cost (estimate, list prices, us-east-1): under USD 0.002 per C1 run.**
  - Step Functions history reads: not billed.
  - `FilterLogEvents` over one campaign's logs: no per-call charge, within log ingestion already
    counted.
  - About 40 S3 PUT and GET requests.

  This does not change the C1 estimate (USD 2.48; 2.73 in the sensitivity case).
- **IAM: no change needed.** The run role already holds `states:GetExecutionHistory`,
  `logs:DescribeLogGroups` and `logs:FilterLogEvents`. The deploy and cleanup roles collect what
  they already read.
- **Not proposed for C1.** `cloudwatch:GetMetricData` on the audit role would make database and
  per-task metrics available.
  - Price: USD 0.01 per 1,000 metrics requested.
  - It is not needed for any required indicator, so it stays a future item.

## 9. Tests

`tests/test_evidence_collector.py` (offline, 17 tests) covers:
- history summary (retries, throttling, timeouts, aborts, task timings, no ARN);
- log parsing (steps, dbt inside the JSON wrapper);
- plan allowlist;
- contract records and classification rules;
- layout;
- the fixture being simulated and never complete;
- missing records being `not_available` and incomplete;
- complementary gaps never blocking;
- the pre-cleanup phase leaving cleanup and audit pending;
- sanitization;
- isolation and idempotence;
- tamper detection;
- CSV and Markdown coverage;
- a collection failure being recorded without stopping the stage;
- the fixture command.

`tests/test_campaign.py` adds two things:
- the report succeeds only with complete evidence (fixture records, every value measured);
- the second execution's gate refuses incomplete evidence.

## 10. Limitations

- **Pending until a real run.**
  - The parsers for the dbt summary and the `pdr-step` line follow their formats as written. They
    are confirmed only in a real run.
  - The task description in the Step Functions history is the documented `runTask.sync` output.
    Its exact field casing is handled both ways.
- **`FilterLogEvents` is bounded.** It reads from the execution's start to one minute after its
  end.
- **Effort is documentary.** Engineering effort is not part of a run's package; see
  [effort consolidation](effort-consolidation.md).
