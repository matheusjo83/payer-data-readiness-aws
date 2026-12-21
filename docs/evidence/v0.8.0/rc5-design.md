# v0.8.0-rc.5: design proposal for the rc.4 defects

Status: **proposed 2026-12-21, awaiting the owner's decision.** Nothing here is implemented or applied. It covers 0.8-76
(with its extension 0.8-83) and 0.8-77. Evidence: [rc.4 cycle 1](c1-rc4-cycle-1.md).

## 1. Finding: 0.8-76 is wider than the results directory

The known fix (results under `/scratch`) is necessary and not sufficient. Upstream's steps write inside their own tree:
`data/`, `tools/`, `dbt/target/`, `dbt/logs/`. In the task that tree is `/opt/upstream`, on the read-only root.

Checked 2026-12-21 on the agent's machine with `bwrap`: read-only root, only `/scratch` writable, uid 10001, the pinned and
patched upstream, `pdr-step` from `main`. **Measured in a simulation**, neither in the image nor on Fargate.

| Case | Result |
|---|---|
| Today's settings, `synthea` | exit 1 at `results.mkdir`, `[Errno 30]`: the rc.4 failure reproduced |
| Results under `/scratch`, `synthea` | **exit 1**: `mkdir: Read-only file system` in `scripts/generate_synthea.sh` |
| Results under `/scratch`, `dbt parse` | **exit 2** (dbt cannot write in `dbt/`) |
| Upstream copied to `/scratch/upstream`, results under `/scratch`, `synthea` (population 3) | exit 0, result file written |
| Upstream copied to `/scratch/upstream`, `dbt parse` | exit 0 |

The copy is 323 files, 11 MB, 29 ms on this machine.

**Second finding, documented and not measured:** on Fargate an empty volume is owned by `root` with mode 0755 unless the
image declares the path with `VOLUME` ([AWS documentation](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/bind-mounts.html)).
No image here declares one, and the pipeline runs as uid 10001. `/scratch` itself may therefore not be writable. rc.4
stopped before any write to it, so it proves nothing about this. The SMART key volumes (A-58) have the same gap. The local
key delivery test uses Docker named volumes, which take the image directory's owner, so it cannot show it.

Not exercised: `pbm` and `dbt build` (they need PostgreSQL), and the steps after `prepare`.

## 2. Options for the working tree (0.8-76, 0.8-83)

| Option | For | Against |
|---|---|---|
| **A. Copy upstream to `/scratch/upstream` at the start of each step (recommended)** | the root stays read-only; every upstream write path is covered, known or not; upstream unchanged; the simulation passes | a small copy per task; the key readers need their mounted keys linked into the copy |
| B. Writable volumes over each written directory | no copy | a list to maintain (`data`, `tools`, `dbt/target`, `dbt/logs`, `dbt/seeds`, compiled macros, ...); a missed path fails in a paid run |
| C. `read_only_root = false` for the pipeline families | one line | removes a security control to hide the defect |

Option A in detail:

1. `images/pipeline/Dockerfile`: create `/scratch` owned by 10001 and declare it and the two key directories with `VOLUME`;
   `PDR_RESULTS_DIR=/scratch/results`. `images/api/Dockerfile`: `VOLUME` for its two key directories.
2. `pdr-step`: a new `PDR_WORK_DIR` (`/scratch/upstream` in the image; unset locally, where nothing changes). When set, the
   step copies `PDR_UPSTREAM_DIR` there and runs in the copy. Mounted key directories are linked, never copied.
3. Tests:
   - the 0.8-76 contract without `expectedFailure`, its reproduction removed;
   - a new contract: working tree and results under a writable mount, and every mounted path that must be writable declared
     as `VOLUME` with owner 10001;
   - `images/smoke.sh`: the pipeline image with `--read-only` and a volume at `/scratch`, running `synthea` with a small
     population and `dbt parse` offline, plus a negative case without the volume.
4. `HOME` stays read-only. The HL7 validator steps write FHIR packages there; they are not part of the C1 smoke. Recorded
   as a limit, to fix before they run on AWS.

## 3. Options for the versioned read (0.8-77)

| Option | For | Against |
|---|---|---|
| **A. `s3:GetObjectVersion` for the cleanup role, on the objects of campaign evidence buckets only (recommended)** | the check keeps reading exactly the versions it is about to delete; read-only permission | one guardrails plan and apply |
| B. Read without `VersionId` | no IAM change | noncurrent versions would be deleted unverified: a weaker evidence rule |

Option A in detail: one statement on `<campaign prefix>*-ev-*/evidence/*` (the exact pattern confirmed against the S3 module
at implementation), a matrix row derived from the `VersionId` call, mutations for the action and for the scope, the 0.8-77
contract without `expectedFailure`. The cleanup inline policy is 6,825 of 10,240 characters. It also unblocks 0.8-79.

## 4. What else rc.5 needs

| Item | State |
|---|---|
| Critical findings in perl (0.8-81) | **blocks publication**: `publish.yml` refuses an unwaived Critical, and Debian has no fix yet |
| C1 balance | the cap left is about USD 2.48 (estimate) and the C1 estimate is USD 2.48: **no margin**. Needs the billed amounts of rc.1 to rc.4, or the owner's decision on the allocation |
| 0.8-74 | still blocks cycle 2 only |

## 5. Sequence after approval

1. Implementation offline, in one pull request.
2. The owner's authorization for one operational package: guardrails plan and apply, IAM simulation, rc.5 records, tag, publication.
3. Before the tag: the image smoke with `--read-only` green in the `images` workflow on both architectures.
4. O-3, go/no-go, C1 cycle 1 on a specific authorization. Then 0.8-79 (the retained bucket).

## 6. Decisions requested

1. Option A for the working tree (section 2).
2. Option A for the versioned read (section 3); the apply is authorized separately.
3. 0.8-81: wait for Debian's fix, or a waiver with a reason and a short expiry.
4. The C1 allocation, once the billed amounts are known.
