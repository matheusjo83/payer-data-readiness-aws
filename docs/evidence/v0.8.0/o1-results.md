# Block O-1: results (2026-12-12)

Authorized by the owner on 2026-12-12, in the message approving the #47 correction: "O bloco O-1
já está autorizado". D-89 had said "Não executar O-1 ainda", so that message is the O-1
authorization. Protocol: [O-1 preparation](o1-preparation.md). The O-1 cost ceiling is USD 0.10.
All figures are measured unless they are marked as estimates.

## Baseline (read only, 22:45Z)

- Registry: `{"deployments": []}`, SHA-256 prefix `b0218484`.
- State bucket: 43 object versions and 9 delete markers.
- Tagged resources (`pdr:project`): 10, all guardrails.
- Watchdog: `Active`, arm64, 120 s, 256 MB; environment holds only `PDR_REGISTRY_URI`
  (dry-run); schedule `DISABLED`.
- Budgets: USD 50 limit each, actual USD 0.00, forecast USD 0.32.

## Activation of `cleanup.yml`

- #45 merged as `f94131a`, at 22:48:30Z.
- The workflow `cleanup` is `active`.
- The workflow `campaign` is still `disabled_manually`.

## A2: passed

- **Run.** 49036495112, dispatched at 22:49:03Z with `deployment_id = smoke-12122249-a2test0`
  and `mode = plan`. The plan job ran from 22:49:09Z to 22:49:21Z.
- **Credentials.** OIDC credentials were issued with the plan session policy, for the session
  `pdr-cleanup-plan-<run>`.
- **Guards.** The inputs, identity and registry guards passed.
- **Verdict.** `refused`: "the registry has 0 entries for this deployment (exactly one required)".
  There was no action, no lease and no registry write.
- **Other jobs.** `execute` and `verify` were skipped.
- **Read-back.**
  - The state bucket's versions and delete markers are identical to the baseline.
  - CloudTrail shows exactly one `AssumeRoleWithWebIdentity` (environment
    `aws-campaign-cleanup`) and no write by the cleanup role.
- **Not shown** (unchanged from the protocol):
  - a write denied by the session policy;
  - the verify session policy.

## Watchdog dry-run rehearsal: passed

- **Invocation.** One manual invocation at 22:50:38Z, status 200, no function error.
- **Result.**
  - `mode: dry-run`;
  - `selected: []`, `would_act: []`, `leases: {}`;
  - `calls: 0`.
- **Duration.** Billed 3,007 ms, 95 MB used.
- **CloudTrail.** The only write is `CreateLogStream` by the function.
- **Schedule.** Still `DISABLED`; the mode is unchanged.

## F-12 DryRun, first run: stopped by throttling, nothing left

- **Run.** Token `2b782176`, from 22:50:26Z to 22:50:40Z, exit code 2 (stopped, teardown done,
  not critical).
- **What happened.**
  - The VPC and subnet were created.
  - Four of the seven endpoint creations succeeded.
  - The fifth `CreateVpcEndpoint` was rejected with `Client.RequestLimitExceeded`. The script
    makes one attempt per call by design, so it stopped.
  - No NAT gateway and no temporary role were created.
  - No case ran (0/15).
- **Teardown.** It ran on the ledger only: one `DeleteVpcEndpoints` for the four endpoints, then
  `DeleteSubnet` and `DeleteVpc`.
- **Independent inventory.**
  - No VPC, subnet or endpoint of the run remains; each of the four endpoint IDs reads
    `InvalidVpcEndpointId.NotFound`.
  - No NAT gateway; no role under `/pdr-f12/`.
  - Only the default VPC remains, untouched.
  - The tagging API still listed three of the deleted endpoints a few minutes later. It lags
    after deletions; the EC2 reads are authoritative.
- **Cost.** About USD 0.00 (gateway endpoints and the VPC carry no charge, and no NAT gateway was
  created).
- **Correction (this change).**
  - Creation calls are retried only when EC2 throttles them: at most 4 attempts, 2, 4 and 8 s apart.
  - The seven endpoint creations are paced 1 s apart.
  - The endpoints and the NAT gateway carry a `ClientToken`, so a retry cannot create a second
    resource.
  - Destructive, DryRun and every other call keep one attempt, and so does every other error.
  - Three tests were added.
- **Second run.** Authorized by the owner after the merge of #48 (`0c14f76`, `main` CI green).

## F-12 DryRun, second run: 13/15, two endpoint cases inconclusive (throttled), nothing left

- **Preconditions.** Checked read only:
  - no residue of the first run (one VPC, the default; no subnet, endpoint, NAT gateway, ENI or
    `/pdr-f12/` role);
  - budgets at an actual USD 0.00.
- **Run.** Token `a4ce5257`, from 23:20:25Z to 23:23:48Z, run from `main` at `0c14f76`; exit 2,
  not critical.
- **Creation.**
  - One `CreateVpcEndpoint` was throttled and retried once (`throttle_retries: 1`).
  - The ClientToken kept it to one endpoint per case.
  - The private NAT gateway lived from 23:20:44Z to 23:22:54Z.

| Resource | Case | Expected | Decision |
|---|---|---|---|
| NAT gateway | legitimate | allow | allow, twice |
| NAT gateway | project tag absent, project tag wrong, deployment tag absent, deployment malformed, Name absent, Name foreign | deny | deny, twice each; explicit deny matched |
| VPC endpoint | legitimate; legitimate, real delete | allow | allow; the real delete by the temporary role succeeded |
| VPC endpoint | project tag absent, project tag wrong, deployment tag absent, Name absent | deny | deny; explicit deny matched |
| VPC endpoint | deployment malformed, Name foreign | deny | **inconclusive**: the DryRun call itself was throttled (`RequestLimitExceeded`). DryRun calls keep one attempt by protocol, so they were not retried. |

- **No decision contradicts the policies.** There was no unexpected allow.
- **Coverage.** The two missing endpoint cases are the same tag conditions that were shown
  denying on the NAT gateway in this run. Offline, they are covered by the simulation and the
  static tests. In AWS they stay **not shown for `DeleteVpcEndpoints`**.
- **CloudTrail.**
  - The temporary role made 8 `DeleteVpcEndpoints`: 4 `UnauthorizedOperation`, 2
    `RequestLimitExceeded`, 1 `DryRunOperation` and 1 real delete.
  - It made 14 `DeleteNatGateway`: 12 `UnauthorizedOperation` and 2 `DryRunOperation`.
  - No GitHub role wrote anything.
  - The IAM events of the role's removal had not arrived yet at the time of the audit (global
    events lag); IAM itself shows no `/pdr-f12/` role.

## Final audit (independent, read only, about 23:27Z)

- **Resources.**
  - One VPC, the default, untouched.
  - No subnet, endpoint, NAT gateway (the run's NAT gateway is `deleted`), network interface, or
    `/pdr-f12/` role.
- **State.** The state bucket's versions and delete markers, and the registry, are identical to
  the baseline.
- **Watchdog.** `Active`, still in dry-run, schedule `DISABLED`.
- **Tagging API.** It still listed three endpoints of the first run that EC2 reports as
  `NotFound`. That listing lags behind deletions; the EC2 reads are authoritative.

## F-12 DryRun, third run (endpoints only): 8/8, nothing left

- **Authorization.** The owner authorized a third run in the `--only endpoints` scope, after the
  merge of #50 (`4834ad6`, `main` CI green).
- **Preconditions.** Checked read only:
  - no residue (one VPC, the default; no endpoint, NAT gateway, network interface or `/pdr-f12/`
    role);
  - budgets at an actual USD 0.00;
  - no Cost Explorer query.
- **Run.** Token `9a2a0711`, from 23:45:32Z to 23:46:40Z, run from `main` at `4834ad6`; exit 0.
  - No NAT gateway was created.
  - The temporary role had the same permissions and trust as before.
  - DryRun calls were spaced 3 s apart, one attempt each.
  - Throttling did not occur, so there were no retries.

| Case | Expected | Decision |
|---|---|---|
| legitimate | allow | allow (`DryRunOperation`) |
| project tag absent, project tag wrong, deployment tag absent, Name absent | deny | deny; explicit deny matched |
| **deployment malformed** | deny | **deny; explicit deny matched** (inconclusive in the second run) |
| **Name foreign** | deny | **deny; explicit deny matched** (inconclusive in the second run) |
| legitimate, real delete | allow | the real delete by the temporary role succeeded |

- **No regression.** The five endpoint cases already shown in the second run gave the same
  decisions.
- **CloudTrail** (after its delivery delay).
  - The temporary role made 8 `DeleteVpcEndpoints`: 6 `UnauthorizedOperation`, 1
    `DryRunOperation` and 1 real delete.
  - It made no `DeleteNatGateway` call.
  - The operator created and removed the VPC, the subnet, the seven endpoints and the role.
  - No GitHub role wrote anything.
- **Final audit (read only, about 23:50Z).**
  - One VPC, the default, untouched.
  - No subnet outside the default VPC, endpoint, NAT gateway, network interface, or `/pdr-f12/`
    role.
  - The state bucket's versions and delete markers, and the registry, are identical to the
    baseline.
  - The watchdog schedule is still `DISABLED`.

## F-12 consolidated (three runs)

| Resource | Case | Shown in AWS | Inconclusive (kept) | Simulated or static only |
|---|---|---|---|---|
| NAT gateway | all seven | run 2, each read twice and consistent | none | none |
| VPC endpoint | legitimate; four tag cases; real delete | runs 2 and 3, the same decisions | none | none |
| VPC endpoint | deployment malformed, Name foreign | run 3 | run 2 (DryRun throttled) | none |
| Both | creation under throttling | run 1 stopped; runs 2 and 3 completed with the bounded retry | run 1 (no case reached) | the retry, the backoff and the stop after four attempts are tested on the fake cloud only |

**F-12 is concluded.** All fifteen cases are shown in AWS, there is no regression, and each run
left nothing behind. Not shown in AWS:
- the stop after four throttled attempts, which never happened;
- teardown after a persistent throttle.

Both are covered by the offline tests only.

## O-1 status: concluded

| Part | Result |
|---|---|
| Activation of `cleanup.yml` | done |
| A2 | **passed** |
| Watchdog dry-run rehearsal | **passed** |
| F-12 | **concluded**: 15/15 across runs 2 and 3; three teardowns clean |
| Final audit | **clean** after every run |

## Evidence for the multicloud comparison

These are observations of this experiment. They do not rank providers.

- EC2's request rate limit stopped the first run, at the fifth `CreateVpcEndpoint` in about one
  second.
- It then made two DryRun authorization reads inconclusive in the second run.
- The rework this caused:
  - one fix pull request (#48), with one review and merge cycle and one CI cycle on `main`;
  - one more run;
  - this follow-up for spacing.
- The governance choice of one attempt per call, which keeps every call observable and avoids
  hidden retries, is what turned throttling into stops instead of silent retries. That cost is
  attributed to the governance, not to AWS.

## Times (D-88 methodology; UTC, from the commands and runs)

| Category | Interval | Measured |
|---|---|---|
| Human wait: merge of #45 after its CI | to 22:48:30Z | merge time yes, start approximate |
| Real execution: A2 | 22:49:03Z to 22:49:21Z | yes |
| Real execution: watchdog | 22:50:38Z to 22:50:41Z | yes |
| Real execution: F-12, first run | 22:50:26Z to 22:50:40Z | yes |
| Rework: fix, tests, pull request #48 | about 22:52Z to 23:02Z | approximate |
| CI: #48 and `main` | about 23:02Z to 23:20Z | from the runs |
| Human wait: merge of #48 | to 23:10:47Z | merge time yes |
| Real execution: F-12, second run | 23:20:25Z to 23:23:48Z | yes |
| Audit and records (second run) | about 23:24Z to 23:35Z | approximate |
| Human wait: merge of #50 | to 23:36:27Z | merge time yes |
| CI: `main` at `4834ad6` | about 23:36Z to 23:45Z | from the runs |
| Real execution: F-12, third run | 23:45:32Z to 23:46:40Z | yes |
| Audit (CloudTrail delivery wait included) and records | about 23:47Z to 00:05Z | approximate |

## Cost (estimate, list prices; not billed)

| Item | Cost |
|---|---|
| A2 | under USD 0.001 |
| Watchdog | under USD 0.0001 |
| F-12, first run | about USD 0.00 |
| F-12, second run: the private NAT gateway, about 2 minutes, billed as one hour | about USD 0.045 |
| Cost Explorer query (pre-run check) | USD 0.01 |
| Requests (EC2, IAM, STS, S3, CloudTrail lookups) | under USD 0.001 |
| F-12, third run: gateway endpoints (no hourly charge), no NAT gateway | about USD 0.00 |
| **O-1 total** | **about USD 0.057 of the USD 0.10 ceiling** |

The budgets showed an actual spend of USD 0.00 before the third run. That is not a billed
figure for O-1, because billing data lags behind usage.
