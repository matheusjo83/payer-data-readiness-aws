# 0.8-98: the equivalence matrix could not run its adapted side (2026-12-12 to 2026-12-23)

Status: **cause established and corrected offline on 2026-12-23.** No earlier result is reclassified by this record.

## 1. What happened

On 2026-12-12 `pdr-step` began to refuse S3 over plain HTTP when the platform is `aws` (commit `b3c787c`, D-88). That guard is right on AWS. The equivalence matrix also
runs the `aws` paths, but against an emulator on the runner itself, over plain HTTP. From then on every step of its adapted side stopped at once, with exit code 2:

`LAKEHOUSE_S3_ENDPOINT is for a local emulator (plain HTTP); never set on aws`

| Run | Tag | Adapted jobs that failed with this message | Reference and control jobs |
|---|---|---:|---|
| 49128204500 | rc.1, 2026-12-13 | 6 of 6 | 12 passed |
| 49187402971 | rc.2, 2026-12-14 | 6 of 6 | 12 passed |
| 49428362073 | rc.3, 2026-12-15 | 6 of 6 | 12 passed |
| 49692000846 | rc.4, 2026-12-16 | 6 of 6 | 12 passed |
| 51333483090 | adoption branch, 2026-12-23 | seen in 3 of 6, then cancelled | cancelled |

Read in the log of each job on 2026-12-23. The regression workflow uses the same setup, but it was not run in this period.

## 2. Why it stayed unseen for eleven days

1. The matrix is not a required check of a candidate. Its failures were recorded as failures, without a cause.
2. Item 0.8-56 read them as failures "by design or by runner environment" and removed the matrix from candidate tags on 2026-12-16. For the matrix that reading was
   **wrong**. The removal keeps its own reason (the candidate has other checks), but it also hid the defect: **rc.5, rc.6 and rc.7 never ran the matrix.**
3. The guard's tests covered the guard, not the matrix that depends on it.

`ducklake-stress` failed on the same tags for **other** reasons, before reaching any step: HTTP 401 while fetching inputs (rc.1), and two pinned versions of
`cryptography` in conflict (rc.4 and 2026-12-17). The publication record of rc.4 says it failed in the adapted stress steps; the log shows it did not get there.

## 3. Effect on earlier conclusions

| Conclusion | Effect |
|---|---|
| v0.7.0 and before | **None.** Those runs precede the guard. The tag result stays NOT SHOWN EQUIVALENT for one case (0.8-09) |
| rc.1 to rc.4: equivalence failed | The failure stands. It says nothing about the adapters' results: they were **not measured**. It is neither a sign of a difference nor of equivalence |
| rc.5 to rc.7 | **No equivalence evidence exists**, for or against. This was not stated before |
| C1-smoke passed on AWS with rc.7 | **None.** It rests on the run itself: 11 tasks, 396 dbt nodes passed, 58 of 58 indicators. It never claimed equivalence |
| Equivalence on AWS | Unchanged: **NOT SHOWN EQUIVALENT** |

The adapters changed between v0.7.0 and rc.7. The new matrix covers the adapters of its own commit, on upstream v3.10.0. It does **not** prove anything about rc.1 to
rc.7 afterwards. Their records are not edited.

## 4. Correction

The guard accepts one exception, and only if **all** of these hold:

| Condition | Refused, and tested |
|---|---|
| the endpoint is exactly `127.0.0.1:PORT` | other addresses, names (`localhost` too), a URL, look-alike hosts, `user@host` forms |
| both keys are the placeholder `test` | any other key, an empty or missing key |
| nothing announces real credentials | container credentials, ECS metadata, the Fargate marker, web identity, role, profile, credential or configuration file, session token: each one alone is enough to refuse |
| no custom AWS endpoint is set | `AWS_ENDPOINT_URL` and its variants |

- ECS sets the container credentials, the metadata address and the Fargate marker in our tasks. Each alone refuses, so the exception cannot apply there.
- With the exception in force no real credential exists to be sent, and the address does not leave the machine.
- **A second, independent barrier was already there:** Terraform refuses to plan a task with either emulator setting as a plain value, `127.0.0.1` included
  (`infra/terraform/modules/ecs/variables.tf`, two registered tests).
- 20 changes that weaken one condition each were tried on a copy. The tests caught all 20.
- A test reads the matrix's own settings from `tools/equivalence/bootstrap.sh`. If the guard and the matrix part ways again, the unit tests of the next code change fail.

## 5. Lessons

- A failing job without a cause is an open item, also when it is not required.
- A safeguard needs a test on the legitimate use it could block.
