# Recovery on object storage, isolation, and the frozen dataset

Status: **developed and tested offline under D-125 (0.8-111, 0.8-112), 2026-12-30.** No AWS operation. Every result here is **simulated**: DuckDB 1.5.6, DuckLake and upstream's loader are real; the bucket is an emulator (moto), and PostgreSQL and the tasks are local containers. Section 5 lists what only a real test can show.

## 1. The failure that matters

The DuckLake catalog is in PostgreSQL, across the network. If the connection breaks **after** PostgreSQL has committed and **before** the answer arrives, DuckLake takes it for a failed commit and deletes the new files. The catalog keeps pointing at them. The original project had measured this on local files; here it was reproduced on the object-storage path.

| Observed after a commit whose answer was lost | |
|---|---|
| Client | an error, as for any failed write |
| Files in the bucket | deleted |
| Reading the rows | fails |
| `count(*)` | **answers, with the lost rows included**, from the catalog's own numbers |
| Automatic retry of a table that is written whole | repairs it, and nothing shows that it happened |
| Retry of the incremental change capture | **ends with success, and the changes stay lost**: its position went forward in the same transaction |

So a row count is not evidence that the data is there. If the commit is lost **before** the server receives it, nothing is damaged and the retry is exact.

## 2. What was added

- **Check before and after** (`adapters/pdr_adapters/lakehouse_check.py`), for every step that writes the lakehouse on object storage. After: each current file of the catalog must exist with its recorded size, or the step fails, whatever its own exit code. Before: what was already missing is recorded, so a repair by a retry stays visible in the evidence (`repaired`).
- **The change capture does not start on tables that lost files.** It stops and asks for `pdr-step cdc-snapshot`, upstream's own command for a new initial load, now available as a step.
- **The dbt lock is watched** while the build runs. If its connection is lost, another build could start, so this one is stopped.
- **Reported, never acted on:** files of older versions, and objects the catalog does not know. Nothing is deleted or repaired by the check.
- It uses PostgreSQL and the S3 API only, not the engine it checks. The task role already has the permissions it needs: **no IAM change**.

**Not added: an execution key in the snapshot's message.** It was in the earlier proposal. The capture's position, stored in the same transaction, already tells whether a batch was committed, and the check tells whether its files exist. A key would need another patch of upstream, for nothing more.

## 3. Isolation

- Every container definition now drops **all Linux capabilities**, the key and proxy containers included. The images already run as an ordinary user, with a read-only root and no privileges.
- `tools/contract/run.py` starts the local tasks with the same options, from the rendered definition.
- The test asks the same questions in a container with and without the options, as root: with them nothing is left; without them the probe sees the difference.

The change is declared and tested offline. It was **not applied**, and the C1 workload was not run with it: the images cannot be built on this machine. It must pass the local contract run (`images` workflow, `c1_contract`) before any campaign.

## 4. Simulated tests

| # | Test | Result (simulated) |
|---|---|---|
| T1 | File missing, of another size, or of the same size with another end | detected |
| T2 | COMMIT lost before and after the server | before: nothing changed. After: detected; exact data after the repair |
| T3 | The same load twice | same rows |
| T4 | Load killed in the middle, then run again | earlier version intact; exact data |
| T5 | Change capture: repetition, loss before, loss after | exact; exact; stopped, recovered by a new initial load |
| T6 | First large write, over 100 MB | goes up in parts; size, ends and rows correct |
| T7, T10 | Bucket out of reach during an upload in parts | clean failure, no object visible, upload left open |
| T8 | Two writers at the same time | each one whole or not at all |
| T9 | Connection of the dbt lock lost | the build stops |
| T11 | Object the catalog does not know | listed, not deleted |

T6 showed a gap in earlier evidence: DuckDB uploads in parts only files over 80 MB (its default: 800 GB in 10,000 parts). **Whether the C1 smoke ever used an upload in parts is not established.**

Code: `tests/integration/test_lakehouse_recovery.py` (job `adapters`), `tests/test_lakehouse_check.py`. Ten mutations of these controls and of section 6 are all detected.

## 5. Prepared for S3 and Fargate, not authorized

One short run, with its own bucket and catalog, before C1. An emulator does not replace it. It needs its own authorization, plan and cost.

| # | On AWS | Passes when | Why the simulation is not enough |
|---|---|---|---|
| T2 | Lose the answer of one COMMIT, with the proxy of `tests/integration/commit_proxy.py` in the task, in front of RDS | the check finds the missing file; after the repair the data is exact | the client, TLS and the deletion on S3 are different |
| T6 | First write of a table over 1 GB | size, ends (`--footers`) and rows correct | parts, limits and speed of S3 |
| T7 | Stop the task during an upload in parts | no object visible; open uploads listed exactly | what S3 keeps and bills |
| T12 | Destroy the campaign with open uploads | nothing left, by independent audit | the bucket's rule acts after a day, and a campaign is shorter |
| Isolation | The C1 workload with no capability | all steps as in the approved baseline | Fargate applies the option itself |

Stop at the first unexplained difference. For T2 the proxy needs TLS on both sides, or a connection without TLS that RDS refuses today: to be designed without weakening the campaign's settings. T7 and T12 need `s3:ListBucketMultipartUploads` and `s3:ListMultipartUploadParts` for the auditor only.

## 6. The frozen Synthea dataset

**Two modes, never mixed.** In the next campaign one of them is used, and the evidence says which.

| | End-to-end | Frozen dataset |
|---|---|---|
| FHIR data | generated on AWS by the Synthea JAR | generated once, before, by the original project |
| Status | **disabled**: the JAR is not approved in security | prepared, **not adopted** |
| Measures | generation, load, build | load, build |
| Compared with rc.7 in time or cost | yes, if the rest is equal | **no**: the work is different |
| Same data in every cloud | only if the generator behaves the same everywhere | yes, by SHA-256 |

`tools/inputs/frozen_dataset.py` checks a dataset against a reviewed manifest: exact files, SHA-256, sizes, types, repeated ids, totals; Synthea's version, JAR and dependencies; seeds, population, dates, place, UTC; repository, commit, workflow and run. The manifest's form is provisional: the original project defines the final one, and its signature will be verified like an image's (0.8-110).

**Open, for the owner with the next campaign's design:** adopting this mode; how the dataset enters the campaign (proposal: as a pinned campaign input, placed by `inputs.py`, with the `synthea` step left out of the state machine); a new C1 baseline, because the approved one includes generation.

## 7. Limits

- A step killed from outside runs no check. The next step's check finds what it left.
- The check compares names and sizes in every step. The end of each file is read only with `--footers`; the bytes inside are never compared.
- Tables that only grow (`_load_log`, `_cdc_slot_status`) cannot be rebuilt by a retry. If one lost a file, every later step fails until somebody decides. With few rows DuckLake keeps them inside the catalog.
- Steps in parallel see each other's damage: one may fail for a table another one is about to repair. The retry settles it.
- DuckDB 2 is not covered. The tests run again with the original project's final engine.
