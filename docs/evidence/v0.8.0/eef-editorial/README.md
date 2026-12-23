# Derived EEF reports of the C1 campaign

Made on 2026-12-23 by [`tools/eef_report`](../../../../tools/eef_report/README.md) 1.1.0, offline, from the preserved evidence of the seven
C1-smoke attempts. These are **derived documents**. The original packages, manifests and checksums are unchanged.

- [v0.8.0-rc.7](v0.8.0-rc.7/report.html): the reference report, with the history, effort, cost and CI/CD sections.
- Failed attempts: [rc.1](v0.8.0-rc.1/report.html), [rc.2](v0.8.0-rc.2/report.html), [rc.3](v0.8.0-rc.3/report.html),
  [rc.4](v0.8.0-rc.4/report.html), [rc.5](v0.8.0-rc.5/report.html), [rc.6](v0.8.0-rc.6/report.html).
- [Simulated fixture](fixture/report.html): not evidence of an AWS run.

Each folder has `report.html`, `figures/`, `tables/`, `cec.json` (real attempts) and `MANIFEST.json`, which gives the generator
version and the SHA-256 of every source. `facts/` holds the extracted values. Download the HTML to read it: GitHub shows only its source.

**Editorial reference of rc.7:** package r2, approved by the owner on 2026-12-23 and kept outside the repository, SHA-256
`743efb32acfbc0fb5dd7fa612c2ed22a6b393247ce51891b04167d720cc0b961`. Its report, figures, tables and `cec.json` are the files in `v0.8.0-rc.7/`;
it adds the PNG files. A later generator version makes a new package and does not replace it.

## Before and after (rc.7)

| View | Original | Derived | What changed |
|---|---|---|---|
| Timeline | [before](../campaigns/C1-smoke/rc.7-run-51197284240/campaign-report/evidence/results/eef/chart-timeline.svg) | [after](v0.8.0-rc.7/figures/timeline.svg) | the 11 tasks and the approval wait appear; round axis; no clipped text |
| Durations | [before](../campaigns/C1-smoke/rc.7-run-51197284240/campaign-report/evidence/results/eef/chart-summary-s.svg) | [after](v0.8.0-rc.7/figures/steps.svg) | time per task, split into start, work, wrapper and hand-over |
| Costs | [before](../campaigns/C1-smoke/rc.7-run-51197284240/campaign-report/evidence/results/eef/chart-costs.svg) | [after](v0.8.0-rc.7/figures/cost-run.svg) | planning limits separated from the run's estimates |
| Architecture | [before](../campaigns/C1-smoke/rc.7-run-51197284240/campaign-report/evidence/results/eef/diagram-planned.svg) | [after](v0.8.0-rc.7/figures/architecture.svg) | was empty; now shows what was exercised and what was only created |
| Tests | [before](../campaigns/C1-smoke/rc.7-run-51197284240/campaign-report/evidence/results/eef/chart-tests.svg) | [after](v0.8.0-rc.7/figures/dbt-warnings.svg) | dbt results and each warning |

New: infrastructure planned, created and removed; FHIR volume; rows loaded; memory; cost by service and by attempt; indicator
coverage; the seven attempts; rework; CI/CD evolution; campaign time split into execution, queue and approval wait.

## Gaps

| Gap | rc.7 | Later runs |
|---|---|---|
| Version label (`unknown`) | corrected from the verified tag | fixed in the collector |
| Dataset generator | recovered: Synthea v4.0.0, seed 42, population 500 | collected from the task logs |
| dbt version | recovered: 1.12.5 | collected from the task logs |
| FHIR resources by type | recovered: 609,078 in 24 types | collected from the task logs |
| Resources created and removed, by type | recovered from Terraform's logs: 130 and 130 | needs the logs, as here |
| Billed cost | **unavailable**: billing pending | reconciliation (0.8-05) |
| CPU, container memory, database metrics | **unavailable**: never collected | not planned here |
| Engineering hours, review time, AI assistant time and cost | **unavailable**: never recorded | needs a decision to record them |

The collector's change is tested offline only; no AWS run has used it. In the failed attempts, dbt and FHIR values stay unavailable:
rc.1 to rc.5 stopped before those steps, and no task log of rc.6 was kept. For rc.3 and rc.4, the removal per resource was not
recorded; only the final verdict (clean) was.

## How to read the figures

- Estimated cost by service (USD 0.089) uses measured quantities at list price. It leaves out S3, logs, transfer and KMS, and has no
  contingency. It does not replace the booked USD 0.20.
- Elapsed time between attempts, approval waits and pull request times are calendar time, **not hours worked**. Human effort was not measured.
- dbt's 402 results are 325 tests (319 passed, 6 warned) and 77 models and seeds built. The original report calls all of them tests.
- Memory is the peak RSS of the largest process of a step, in MiB. The container's total was not available and is at least that much.
- Three counts differ on purpose: Terraform resources (130), AWS objects found by tag (48, without task records), and components exercised
  (10 of 13 provisioned). The API and dashboard services were not provisioned in C1; the SMART flows only had task definitions.
- CI/CD medians are observations with their sample size, not a controlled test: the set of checks changed over the period.
- C1 is one execution at 1x: no variance, no scale result. **NOT SHOWN EQUIVALENT** is unchanged.
