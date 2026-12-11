# 24. Break-glass wrapper (`tools/lifecycle/breakglass.py`)

Status: **implemented offline (D-80, 2026-12-11); never run against AWS.** No break-glass
role, identity or credential is created or configured by this change. AWS spend: USD 0.00.

This document covers the owner's manual destructive operations on a deployment, done with their own
break-glass credentials:
- `terraform destroy` of a campaign whose workflow cannot run;
- deletion of a residual that the cleanup refused;
- a stuck lease.

The emergency procedures of [document 19, section 10](19-cleanup-workflow-design.md) name these
operations. Until now they had no lease and no platform bound (finding of the review of
2026-12-11). The wrapper gives them both, plus an authorization record and an audit trail.

## 1. Use

```
python tools/lifecycle/breakglass.py --deployment-id ID --authorization auth.json \
    --timeout SECONDS --state-bucket BUCKET --out DIR -- COMMAND [ARGS...]
```

The authorization record (JSON, kept with the evidence; never in the repository if it names a
person):

| Field | Rule |
|---|---|
| `schema` | 1 |
| `id` | `BG-YYYYMMDD-NN` |
| `approved_by`, `reason` | not empty |
| `operator` | the principal name of the caller (role or user name, never the ARN) |
| `deployment_id` | the deployment of the run |
| `not_before`, `expires_at` | ISO 8601 with a zone. The window must be at most 24 h and include the start time |
| `max_runtime_s` | the timeout must be at most this value, and at most 3,600 s |
| `commands` | argument prefixes; the command must start with one of them |

## 2. What it enforces, in order

1. **The authorization record.** It is validated as above. Its SHA-256 goes into the audit record.
2. **The operator.** `sts:GetCallerIdentity` must name the operator of the record. A campaign role
   (`pdr-github-*`) or the watchdog's role is refused, whatever the record says.
3. **The lease.** It is acquired with a conditional write as holder `breakglass`:
   - `max_runtime_s` is the timeout plus 150 s (the interruption margin plus skew);
   - TTL is 600 s, safety 180 s;
   - **a valid lease of any other holder refuses the run.** This covers the campaign, the
     cleanup and the watchdog, so there is no concurrency with a campaign;
   - an expired lease is taken over only on its holder's runtime proof (A-72), never on expiry
     alone;
   - an unreadable lease refuses the run.
4. **An intent write** right before the command starts. It needs at least 300 s of validity
   left; if the write fails, the command is not started.
5. **While the command runs:**
   - the heartbeat renews the lease every 60 s;
   - a suspend watcher compares the boot-time clock, the monotonic clock and the wall clock
     every second. On a jump above 5 s it renews the lease at once, and a refused renewal
     interrupts the command;
   - the lease's own clock is `CLOCK_BOOTTIME` where it exists (Linux). That clock counts the
     time spent suspended, so a resumed process never believes in a lease that expired while it
     slept.
6. **Interruption** happens on lease loss, timeout or SIGINT/SIGTERM. The signals are SIGINT,
   then SIGTERM after 60 s, then SIGKILL after 30 s more (the campaign's supervisor, document 22).
   Operations Terraform reported as started but not finished are recorded as *potentially
   started*.
7. **Dying with the wrapper.** On Linux the command dies with the wrapper, even if the wrapper is
   killed with SIGKILL: a launcher sets `PR_SET_PDEATHSIG` and then execs the command, so the
   lease's runtime bound also bounds the command. If the wrapper is already gone, the launcher
   does not start the command.
8. **Release and audit record.** The release records the outcome
   `breakglass <id>: <result> (not audited)`. The audit record (`breakglass-audit.json`) holds:
   - the operator and session names;
   - the authorization ID, approver, reason and hash;
   - the command and timeout;
   - the times, the exit code, the interruption and the signals;
   - the suspensions;
   - the lease events.

   It holds no account ID and no ARN. **A break-glass result is never clean:** only the residual
   audit (document 19) decides that.

Exit codes are 0 for success, 1 for command failure, 2 for refused, 3 for interrupted and 130 for
cancelled.

## 3. Tests (`tests/test_breakglass.py`, standard library)

The suite has 22 tests: 3 runs in a row, all passed (measured 2026-12-11, local).

- **Refusals.** None of them writes the lease or runs the command. The cases are:
  - each record rule (14 cases);
  - the campaign and watchdog roles;
  - an unknown principal;
  - an over-limit timeout;
  - a valid lease of each other holder (campaign, cleanup, watchdog);
  - an expired lease without the runtime proof;
  - an unreadable lease.
- **Runs.** The command runs under the lease with the intent first. The audit record has no
  account ID or ARN. A takeover happens on the runtime proof, and an IAM-user operator works.
- **Interruption:**
  - timeout (SIGINT first);
  - lease stolen during the run: the command is interrupted and the other holder's record is
    left untouched;
  - cancellation;
  - intent failure: no command;
  - the wrapper killed with SIGKILL: the command dies with it;
  - the launcher refuses to start an orphan.
- **Suspension:** no jump; a boot-time jump renews the lease; a wall-clock jump alone is detected;
  a refused renewal after resume interrupts; the lease clock is `CLOCK_BOOTTIME`.

**Mutations:** 11 added to `tools/checks/lease_mutations.py`, all detected (54 of 54 on this
branch). Suites on this branch: standard library 499 OK, 145 skipped; with moto 499 OK, 29 skipped.

## 4. Dependencies

- `tools/lifecycle/supervise.py`, from the campaign controller (pull request #15). This branch is
  stacked on it.
- `lease.KINDS` gains `breakglass`. This is a change to `lifecycle/`, so it is part of the
  watchdog package and needs a new guardrails plan (as does the watchdog change, document 23).
- No IAM change. The owner's break-glass credentials need `s3:GetObject` and `s3:PutObject` on
  `leases/*`. They are an administrator session (document 19, section 10), so no grant is added.

## 5. Limits (stated)

1. **A discipline, not a control.** IAM cannot require the lease. A break-glass session can always
   call AWS without the wrapper. The wrapper protects the owner against mistakes (concurrency
   with a campaign, a forgotten long run, a laptop suspended mid-destroy); it does not protect
   against the owner.
2. **The fencing window remains.** As in the cleanup (document 19, section 12.7), AWS APIs accept
   no fencing token:
   - a call already sent when the lease is lost completes;
   - the window is bounded by the 300 s minimum at the intent, the 60 s heartbeat and the
     immediate renewal after a resume.
3. **Suspension on other platforms.** Without `CLOCK_BOOTTIME` (macOS, Windows), detection relies on
   the wall clock, which NTP can also move. Without `prctl` the command does not die with the
   wrapper: the lease's runtime bound then does not bound the command. Linux is the supported
   platform; elsewhere the operator must watch the run.
4. **SIGKILL of the wrapper.** Neither the release nor the audit record is written. The lease
   expires after 600 s and is provably inactive after the timeout plus 150 s plus 60 s. The
   command is gone (Linux).
5. **The authorization record is self-issued.** The wrapper checks its form and its window, not
   who wrote it. Its hash in the audit record and the lease history makes later edits visible.
6. **No AWS run.** No test calls AWS; the S3 adapter of the lease is tested against moto
   (`tests/test_lease.py`).
