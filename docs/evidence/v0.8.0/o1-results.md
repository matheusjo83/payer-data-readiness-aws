# Block O-1: results (first pass, 2026-12-12)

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
- **Re-run.** The re-run of F-12 follows the merge of this correction, under the same protocol
  and ceiling.

## Cost so far (estimate)

| Item | Cost |
|---|---|
| A2 | under USD 0.001 |
| Watchdog | under USD 0.0001 |
| F-12, first run | about USD 0.00 |
| **O-1 so far** | **under USD 0.002 of the USD 0.10 ceiling** |
