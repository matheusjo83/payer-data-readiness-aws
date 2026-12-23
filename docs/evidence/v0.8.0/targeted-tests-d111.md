# Targeted tests and the 0.8-100 study (D-111)

> **Later the same day (D-112):** both tests ran once and M1 to M3 were implemented: [results](equivalence-method-2.md). The text below is the preparation, as written before.

Prepared offline on 2026-12-23. **The two tests have not run.** No official criterion changed, no recorded verdict changed, no AWS call; NOT SHOWN EQUIVALENT stays.

They follow the open causes of the [three matrices](equivalence-51345476082.md). Tools: `tools/targeted/`. Dispatch: the manual option `targeted` of the `equivalence` workflow,
which the owner pushes, because the session's token may not change workflow files.

## 1. Interrupted FHIR export (`targeted=export`)

Question: does a gateway stopped during an export leave files on the real FHIR server, and does our outage proxy change that?

- Two machines, x86_64: one path without the proxy, one with it. Nothing else differs, and the test adds no network element of its own: upstream's gateway runs unchanged inside a
  small wrapper that stops it at a chosen point.
- Per path, 3 repetitions of each point (before the request; after the server accepts it; after its address is recorded), then 10 kills timed as upstream's own check does.
- A scenario counts only if the gateway's event, the server's log and the job store agree on the point. If they do not, it is `INVALID` and the job fails. An interruption before
  the export reached the server is `NOTHING TO CLEAN`, never a cleanup that passed.
- After each restart the interrupted export must complete, and the files are counted for 45 to 150 s: upstream discards an old export for up to 120 s.
- Exit 1 if files are left over, 2 if a scenario is invalid. No retry.

It can show the mechanism and compare the two paths. It cannot prove what happened in run 51335162343, and 10 kills per path show only a large difference between the paths.

**Checked locally** with upstream's real gateway, authorization server and job store on PostgreSQL 16, and a stand-in FHIR server: 0 files left before, **2** between, 0 after. The
real FHIR server, the containers and the proxy path are first exercised by the workflow.

## 2. CARIN validator on arm64 (`targeted=carin`)

Question: does the validator again stop without output?

- Fixed in advance: 3 arm64 machines, 9 repetitions each, 27 in all; 600 s each (a normal one takes 137 to 170 s).
- The data and the running servers are those of the case that failed: `ci-matched`, every step up to the validation. Every repetition starts with an empty output and package cache.
- Recorded per repetition: exit code, time, peak memory of the process, lowest memory available on the machine, input hashes, sanitized logs, JVM crash files, and the kernel log after
  a failure. Versions once per machine.
- One failure fails the job. The other repetitions still run, and none replaces another.

What a result would mean: the failure was 1 of the 9 arm64 `ci-matched` validations. At that rate, 27 repetitions would show it at least once with about 96% probability. If none
fails, the rate is probably under about 11% (95% bound) and **the cause stays unknown**. Repetitions on one machine share its data, so they are less independent than this assumes.

## 3. Study for 0.8-100: a repeatable experiment

### 3.1 The generator

Upstream's Synthea recipe, same seeds, with its default threads and with one thread (`generate.thread_pool_size = 1`), on x86_64:

| Setting | Runs | Versions of `AllergyIntolerance` |
|---|---:|---|
| Default threads, UTC, 4 CPUs | 4 | `149a2f62ad` × 3, `c4a25209b6` × 1 |
| One thread, UTC | 3 | `37b7d9f54d` × 3 |
| Default threads, UTC−3 | 4 | two versions, 3 and 1 |
| One thread, UTC−3 | 8 | one version × 8 |

- The UTC versions are among the five that the matrices recorded, so the local experiment reproduces the CI's variation.
- Between two versions compared (UTC−3), 2 of 704 allergies differ, only in the presence of the severity of some reactions.
- **Shown:** with one thread the output was the same in 11 of 11 runs; with the default it was not. **Hypothesis:** threads share a random sequence. The generator's code was not examined.
- **Also found:** the time zone changes almost every file, so it must be fixed (the CI uses UTC). `CarePlan` varies too, in 2 of 54 sides of the three matrices; it did not vary here.
  `Patient` differs between x86_64 and arm64, always in the same way.

### 3.2 The change batch

`ci-matched` already applies a fixed batch (seed 42, fixed date) and checks the tables before and after it. `ci` uses upstream's unseeded changes, which is what moved the dbt warning at
`69320d8`.

### 3.3 The order of equal messages

`tools/targeted/canonical.py` (now `tools/equivalence/canonical.py`) sorts only neighbours with the same count in the validator's list of frequent messages. The official comparison does not use it.

- Positive: any order of the tied messages gives the same result.
- Negative, all still detected: each of the 25 values of the test report changed alone; a message missing, added, repeated or replaced; counts or severities exchanged; a list
  out of count order; another list or another report in another order; a different message in a tie cut by the list's limit.
- Simulated on the preserved evidence of the three matrices (36 comparisons): it removes 60 to 62 differences in the 5 comparisons with such ties, adds none, and changes nothing in the
  other 31. In `ci-matched` x86_64 at `89660c4` the adapted side goes from 62 differences to 0. That is a simulation: **the recorded verdict stays**.

### 3.4 Proposal, for the owner's decision

| # | Change | Why | What it could hide, and the guard |
|---|---|---|---|
| M1 | Generate the Synthea data once per architecture and give the same files to the three sides, with their hashes | exact by construction; one thread is only shown empirically, and changes upstream's settings | a generator problem on the adapted side: each side still runs its own generation, whose hashes are reported apart |
| M2 | In `ci`, draw one seed per run, record it, and give it to the three sides | differences become repeatable, while the data still varies between runs | nothing in the comparison; the changes stay different in each run |
| M3 | Compare the validator's messages in the canonical form | their order says nothing | the tests of 3.3 become required checks |

None is implemented. M1 and M3 change the official method, so earlier verdicts would not be recalculated.

## 4. Order

1. The owner pushes the workflow change (it starts no matrix, targeted test or image build; only the pull request's usual CI).
2. `targeted=export` and `targeted=carin`, on the owner's word; they can run at the same time.
3. The owner decides M1 to M3.
4. One final regression and matrix on the resulting commit.
5. The `images` workflow with the C1 contract run, then the review of #121.
