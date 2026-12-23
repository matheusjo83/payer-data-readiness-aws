# C1 repeatability plan (option B)

Status: **planning only, authorized offline on 2026-12-23 (D-110).** No candidate, tag, image publication or AWS call is authorized by this document.
Figures are labelled measured, estimate or hypothesis. AWS cost of this document: USD 0.00.

## 1. Question and design

*Does the same candidate, on upstream v3.10.0, give the same functional result twice, in two independent deployments?*

- Two executions of **one** candidate, with the same commit, image digest, inputs and settings.
- Each execution creates and removes its own deployment. The second starts only after a clean audit of the first.
- rc.7 (upstream v3.9.0) is a historical reference. It is not a third repetition: the pin, the image and the adapters differ.
- Two executions show agreement or disagreement. They do not support a variance, a confidence interval or any significance claim.

## 2. What is held fixed

| Condition | Value | Checked by |
|---|---|---|
| Data | Synthea population 500, seed 42, reference date 20260928; legacy and PBM generators seed 42, base volumes | facts printed by the generators, in the evidence |
| External inputs | the 8 C1 inputs, about 226 MB, by SHA-256 | `tools/inputs/campaign-inputs.lock.json` at deploy and in each task |
| Upstream | v3.10.0, `659ffa0`, patches 0001 and 0002 by SHA-256 | image labels, `upstream.lock` |
| Image | one digest of `pdr-pipeline`, x86_64, built from the candidate's commit | `images/digests.json`, preflight |
| Infrastructure | smoke profile: two db.t4g.small with 20 GB; pipeline tasks 4 vCPU, 16 GiB, 60 GB; utility tasks 1 vCPU, 2 GiB; no NAT, ALB or Spot | Terraform plan checks |
| Workload | `prepare`, `lakehouse-full-refresh`, `smart-key-writer`, in this order; 11 tasks | controller `SPECS` |
| Region | us-east-1 | preflight |

**Not under our control, so recorded:** the RDS minor version, the Fargate platform version and CPU model, the availability zone and the time of day. If the RDS
minor version differs between the executions, the comparison says so and the result is not called a repetition under equal conditions.

## 3. Expected result

The expected values come from offline validation of v3.10.0, not from rc.7. **Steps 1 to 3 are done:** two runs in local containers passed with equal exact values
([record](evidence/v0.8.0/c1-local-51414317898.md), D-115), and the owner approved them as `tools/contract/c1-expected.json` (D-116). They are simulated, not AWS evidence.

1. `tools/contract/pair.py` runs the C1 workload twice in containers built from the rendered task definitions, on the ID of the image just built. Each run has
   its own network, databases and credentials; their identifiers are recorded and must differ.
2. `tools/contract/compare_runs.py` compares conditions, tasks, rows by table, FHIR resources by type, dbt totals, every dbt node, warnings and coverage. It fails on
   any difference.
3. The result was a **proposal**. The owner approved it in a reviewed commit (`tools/contract/c1-expected.json`), **before** the first execution. No program writes that
   file, and it is never adjusted after a result is seen.

The file is bound to the upstream version, the patches and the inputs: a change of any of them needs a new validation and a new approval. A new image digest does not.
rc.7's 609,078 FHIR resources in 24 types are equal to the expected value; they are a reference only.

**On AWS (0.8-104):** `tools/contract/compare_aws.py` holds the evidence of a campaign run to the approved file. Its result is *equal*, *different* or *inconclusive*. With both
executions, it also compares them with each other. It was tested on the preserved rc.7 evidence.

## 4. Functional equality

All must be equal between execution 1, execution 2 and the expected file:

- rows of every bronze load, FHIR resources in total and by type;
- dbt totals (pass, warn, error, skip, total), and each warning with its row count;
- models, tests, seeds, sources, macros and unit tests found by dbt; documentation and test coverage;
- generator settings and the volumes they print; number of SMART clients;
- the 11 tasks, their order and their exit codes;
- all required indicators satisfied, and an audit that finds nothing left.

| Outcome | Meaning |
|---|---|
| **Repeatable** | both executions pass and every value above is equal |
| **Not repeatable** | both pass and at least one value differs; the difference is the result and is investigated |
| **Inconclusive** | an execution did not finish, evidence is missing, or a fixed condition changed |

## 5. What may vary

Reported as both values and their difference, never as a mean with an error: state and task durations, peak memory and CPU, the deploy and destroy times, object
sizes and request counts, log volume, estimated and billed cost. No threshold is set in advance, because two runs give no basis for one. A duration more than twice
the other is examined and explained, or recorded as unexplained.

Identifiers, timestamps and generated secrets always differ and are excluded by name.

## 6. Between the two executions

Execution 2 starts only if **all** hold:

1. execution 1 passed, with complete evidence and no pending recovery;
2. the destroy job and the independent audit agree that nothing is left (`audited-clean`);
3. the commit, image digest, inputs, plan shape and expected file are unchanged;
4. the default RDS PostgreSQL 16 version still accepts `wal2json` (0.8-93) and is the one execution 1 used;
5. the cost gate passes (section 8).

**Stop, and do not start execution 2:** any functional difference from the expected file, any failure, an unclean audit, or any change to the candidate. A correction
means a new candidate, and the pair starts again from execution 1.

## 7. Comparison with rc.7

| Step | Content |
|---|---|
| 1 | List every exact value that differs between rc.7 and the pair |
| 2 | For each, look for a cause that can be shown: an upstream change ([document 18](18-upstream-v3.10.0-impact.md)), an adapter change, an input, the environment |
| 3 | Classify as explained (with the evidence), or **unexplained** |

A difference is never attributed to the version change only because the version changed. Durations are described side by side, with no claim of improvement or
regression: one run on one side and two on the other cannot separate the version from the platform's variation.

## 8. Budget

| Item | USD | Kind |
|---|---:|---|
| C1 allocation (D-102) | 4.00 | cap, unchanged |
| Booked, rc.3 to rc.7 | 1.02 | provisional |
| Balance | 2.98 | |
| Both executions, at rc.7's 0.46 h each | about 0.40 | estimate |
| Both executions, at the planning model's 3 h each | 2.16 | estimate, upper case |
| Held back for stopping, cleanup and audit | 0.30 | controller |

The gate before execution 2 is `E1 + max(1.08, E1) + 0.30`, within the balance. With E1 at 0.20 it asks for 1.58. In the upper case it asks for 2.46. Both fit, so no
cap change is needed. The first execution may last at most 5 h.

## 9. The first real proof of the evidence collector

PR #120 changed the collector, and it is tested offline only. Execution 1 is its first proof. These fields must be collected live, not recovered later: dataset and
generator, dbt version, FHIR resources by type, dbt summary with `REUSED`, duration of each stage, resources planned, created and removed, and the candidate label.
A missing field does not fail C1 if it is not a required indicator. It is recorded as a collector defect, and the original evidence is not edited.

**Done:** adoption merged (#121), contract run, expected file approved.

**Before rc.8, offline, both prepared:** the comparison of an AWS run with the approved file (0.8-104), and the publication barrier (D-117, #123).

**Then, each AWS step under its own authorization:** candidate rc.8 pinned, image published, default RDS version checked again (0.8-93), bill of rc.5 to rc.7 (0.8-05),
go/no-go, execution 1, gate, execution 2, comparison report.

The higher memory of `dbt build` on v3.10.0 is accepted for C1 only, up to 1.5 times v3.9.0 (D-114). Peak memory is reported, and the C1 task size does not change.
