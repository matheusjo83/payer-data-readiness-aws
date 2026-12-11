# Intermittent failure of `test_cancellation_during_apply`: investigation

Recorded 2026-12-11, at the owner's request (authorization of 2026-12-11, section 7). Base:
`main` at `0a7e41b` (the old-version rounds ran on `3b0bfc4`; the test files are identical). Offline only; AWS spend USD 0.00.

## 1. The failure

| | |
|---|---|
| Where | CI run 48837293357, `adapters` job, attempt 1, on `537b8dd` (main merged into #17) |
| Test | `tests.test_campaign.StageTest.test_cancellation_during_apply` (from #15) |
| Assertion | `(3, 'recovery') != (130, 'cancelled')` |
| Timing (job log) | the previous test finished at 17:36:59.85Z; this one failed at 17:37:00.12Z, **across a minute boundary**, 0.27 s after it started (before its 1.0 s cancel timer) |
| Re-run | attempt 2 of the failed job passed. That is not a resolution and is not counted as one |

## 2. Cause (reproduced deterministically)

The test built the plan for the deployment ID `smoke-<UTC minute>-ab12` from **its own** clock.
The controller then generated the ID again from **its** clock (`new_deployment_id`). When the
minute changed between the two reads, the plan's tags named the previous minute. The
controller's plan check refused it, which is correct behaviour (`the plan failed its checks;
nothing was applied`), so the outcome was `recovery`, before any cancellation.

**Reproduction.** a scratch script (kept outside the repository) gives the controller a clock one minute ahead.
Every run fails with the same signature:
- `reason: the plan failed its checks; nothing was applied`;
- `plan_problems: ['module.network.aws_vpc.this: tags do not name this deployment']`;
- `(3, 'recovery') != (130, 'cancelled')`.

The controller is not at fault: it refused a plan that did not match the deployment.

**A second race of the same kind.** Fixed timers (`threading.Timer(1.0, …)`, `time.sleep(1.0)`)
assumed the Terraform apply had started within one second.

| Test | Fixed trigger | On a loaded machine |
|---|---|---|
| `test_lease_loss_during_apply_interrupts_terraform` | the lease was stolen 1.0 s after start | the steal ran before the lease existed (`KeyError: 'Contents'`) or before the apply (no apply action) |
| `test_cancellation_during_apply` | cancel after 1.0 s | the cancellation arrived before the apply. The test still passed, through `check_cancel`, so it **silently tested a different path** |
| break-glass `test_lease_loss_interrupts_the_command`, `test_cancellation` | 0.6 s and 0.5 s | the same pattern, with a shorter margin |

## 3. Factors evaluated

| Factor | Finding |
|---|---|
| Race conditions | two in the test fixtures: the minute-derived ID, and fixed timers. None found in the controller |
| Thread synchronization | the triggers ran on timers, not on events; now they wait for the event itself |
| Timers and sleeps | `Timer(1.0)`, `sleep(1.0)`, `Timer(0.5)` and `sleep(0.6)` replaced in the stage and break-glass tests. The supervision tests (`SuperviseTest`, `Timer(0.5)` on `supervise()` directly) were reviewed and kept: a cancel set before the child starts is still seen by the loop and gives the same result |
| Subprocess cancellation | not involved: the failure happened before any apply started |
| Local against GitHub Actions | a slower runner widens both windows. The minute race depends on when a test runs, not on the machine |
| CPU pressure and concurrency | decisive for the timer race; see the rounds below |
| Test order | not a factor: each test builds its own state (moto, temporary directory, events) |

## 4. Fix (tests only; no controller change)

- **Anchored clock.** `anchored_clock()`: the stage tests give the controller a clock that starts
  at the beginning of the current UTC minute and then advances in real time. The ID the test
  expects is derived from the same instant, so it cannot change underneath.
- **Event-driven triggers.** `when_applying(action)` waits until the fake Terraform has logged its
  `apply` call. The break-glass `when_started(action)` waits until the command has written its
  marker. Each event therefore happens during the operation, on any machine.
- **A stronger assertion.** The cancellation test now also requires that the apply action was
  interrupted with `cancelled`. A cancellation before the apply no longer passes it.
- **Diagnostics.** The assertion message carries the record's `reason`.

The test is not disabled, and no timeout was increased.

## 5. Repeated rounds (measured)

The rounds ran the three timing-sensitive stage tests:
- `test_cancellation_during_apply`;
- `test_lease_loss_during_apply_interrupts_terraform`;
- `test_a_plan_that_deletes_is_never_applied`.

| Version | Condition | Rounds | Failures | Interval (UTC) |
|---|---|---:|---:|---|
| old (`main` at `3b0bfc4`) | no load | 100 | 0 | 21:05:51 to 21:12:44 |
| old | 2 × 20 busy processes on 20 cores | 100 | **100**. All in the lease-loss test: 95 errors (no apply action) and 5 failures (`None != 'lease lost'`, steal before the lease existed) | 20:46:16 to 21:04:59 |
| fixed | no load | 100 | 0 | 20:20:55 to 20:26:57 |
| fixed | 2 × 20 busy processes on 20 cores | 100 | 0 | 20:26:57 to 20:45:57 |

Plus:
- `tests.test_campaign` (30 tests) and `tests.test_breakglass` (22 tests) pass in full;
- one extra observation: a run of the old suite under load from another process (the consolidated
  check, 20:3xZ) failed the same lease-loss test, with `StopIteration` (no apply action).

**Frequency of the CI failure (estimate, not measured).** About 15 stage tests call `deploy()`.
The window between the two clock reads is of the order of 0.1 s. A CI run therefore crosses a
minute boundary inside one of those windows with a probability of very roughly 15 × 0.1 / 60,
about 2 % (hypothesis). One failure was observed in 11 CI runs of the six branches of #13 to #18.

## 6. Impact and residual risk

- **On the product:** none found. The controller behaved correctly in both races: it refused a
  mismatched plan, and it cancelled before the apply.
- **On the evidence:** the old cancellation test could pass without testing cancellation during
  an apply. That gap is now closed.
- **Residual risk:** another test may use a fixed timer that this review did not cover. The
  repository-wide search covered every `threading.Timer` and every minute-derived ID under
  `tests/`. `tests/integration/test_dbt_lock.py` still uses `Timer(1.0)` to release a lock. A late
  release there only makes the waiting side wait longer, so it cannot cause a false pass; it is
  left as it is.
