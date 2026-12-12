# F-12: NAT gateway and VPC endpoint removals without `ec2:Vpc` (decision and offline fix)

Recorded 2026-12-12. **Offline implementation only.** No apply, no IAM change in AWS, no AWS call
in this change. The decision is D-82 ([approvals](../../05-approvals.md)).

## 1. Finding and decision

- **Finding (measured, M-pre of the `0b7ca07` plan, scenario W12;
  [record](guardrails-plan-main-0b7ca07.md)).** In the IAM simulator the default-VPC deny
  (`ArnEquals ec2:Vpc`) had no effect on `ec2:DeleteNatGateway` or `ec2:DeleteVpcEndpoints`, while
  it denied `DeleteSecurityGroup` and `DeleteSubnet`. **The direct protection of the default VPC
  for these two actions was not shown by the simulator.** The earlier results stay as recorded.
- **Official reference (read 2026-12-12,
  [Actions defined by Amazon EC2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonec2.html)):**
  - `DeleteNatGateway`: resource type `natgateway*`; condition keys `aws:ResourceTag/${TagKey}`,
    `ec2:Region`, `ec2:ResourceTag/${TagKey}`.
  - `DeleteVpcEndpoints`: resource type `vpc-endpoint*`; condition keys `aws:ResourceTag/${TagKey}`,
    `ec2:Region`, `ec2:ResourceTag/${TagKey}`, `ec2:VpceMultiRegion`, `ec2:VpceServiceName`,
    `ec2:VpceServiceRegion`.
  - **Neither lists `ec2:Vpc`.** `DeleteSecurityGroup` and `DeleteSubnet` do. The simulator agrees
    with the reference. Document 23 had recorded `ec2:Vpc` for `DeleteNatGateway` (reading of
    2026-12-11); that row is corrected.
- **Decision (owner, 2026-12-12): option 2.** Explicit denies for the two actions on resources
  that do not meet every mandatory identification of the project, plus fail-closed checks in the
  code. The apply stays blocked.

## 2. IAM semantics relied on (official documentation)

From [Condition operators](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_condition_operators.html):
- a key absent from the request context makes a normal operator (`StringEquals`) **false**;
- a negated operator (`StringNotEquals`, `StringNotLike`) is **true** when the key is absent;
- `Null` tests presence: `true` means the key is absent.

Several conditions in one statement must all hold. A Deny holding "project wrong" **and**
"deployment missing" would let through a resource that fails only one of them. So each condition
is its own statement, and the tests forbid a statement with more than one condition.

## 3. The change

**IAM** (`infra/terraform/modules/iam-guardrails`):
- six Deny statements in `nat-endpoint-protection.json`, each on the two actions, `Resource "*"`,
  one condition each:

  | Statement | Denies when |
  |---|---|
  | `DenyNatEndpointWithoutProjectTag` | `pdr:project` absent (`Null`) |
  | `DenyNatEndpointOtherProject` | `pdr:project` ≠ `payer-data-readiness` (absent included) |
  | `DenyNatEndpointWithoutDeploymentTag` | `pdr:deployment-id` absent (`Null`) |
  | `DenyNatEndpointMalformedDeployment` | `pdr:deployment-id` not `<profile>-????????-*` for the five profiles (absent included) |
  | `DenyNatEndpointWithoutName` | `Name` absent (`Null`) |
  | `DenyNatEndpointForeignName` | `Name` not `pdr-<profile>-????????-*` (absent included) |

  The patterns follow `tools/lifecycle/campaign.py` `new_deployment_id` and the network module's
  names (`<name prefix>-nat`, `<name prefix>-s3`).
- a new managed policy `pdr-github-network-guardrails` with these statements, attached to the
  five GitHub roles. `pdr-github-guardrails` is at 5,718 of the 6,144 characters a managed policy
  may hold, so the statements cannot go there. The inline policies wait for both attachments
  (`depends_on`).
- the watchdog's own policy carries the same six statements (no managed policy is attached to it).
- **kept unchanged:** the default-VPC denies (`DenyDefaultVpc` by ARN, `DenyDefaultVpcContents` by
  `ec2:Vpc`), which work where the key exists; the G1 allow conditions; `DenyPermanentRemoval`;
  `DenyOtherRegions`; the tag protections. No permission was widened.

**Code** (`lifecycle/pdr_lifecycle`):
- `cleanup.protected_reason`: a NAT gateway or endpoint whose VPC is unknown is kept; when the
  default VPCs are unknown (`None`), every VPC-bound resource is kept.
- `watchdog.select`: a NAT gateway or endpoint is acted on only inside a VPC that the inventory
  lists for the deployment itself and that is not protected (not default, not permanent), and only
  when its `Name` is the registry's name prefix or starts with it followed by `-` (a longer prefix
  of another deployment does not match). An unknown prefix or VPC keeps it. The
  watchdog no longer turns unknown default VPCs into an empty set.
- `cleanup.assess` already required the resource's VPC to be an eligible VPC of the deployment,
  the tags to match the registry, the name prefix and the state; it is unchanged.
- The watchdog's package changes, so the next plan updates the Lambda code hash.

## 4. Protection by level

| Concern | Static (policy text, tests) | Simulated (M) | Application code | Validated in AWS |
|---|---|---|---|---|
| Project tag absent or wrong | yes: two denies; `terraform test`, offline evaluator | pending (new M-pre) | inventory keeps only `belongs()` resources; cleanup checks the tags | no |
| Deployment tag absent | yes: two denies | pending | yes | no |
| Deployment ID malformed | yes: pattern deny | pending | registry ID compared exactly | no |
| Another deployment (well-formed ID) | **no**: IAM cannot compare a tag with the deployment being removed | — | yes: exact match with the registry; the VPC must be the deployment's | no |
| Name absent or foreign | yes: two denies | pending | yes: registry prefix (watchdog and cleanup) | no |
| Permanent resource | yes: `DenyPermanentRemoval` (unchanged) | yes (C4, W5) | yes | no |
| Default VPC | **not for these two actions**: no `ec2:Vpc` key | **not shown** (W12) | yes: known VPC, deployment's VPC, not default; fail closed | no |
| Region | yes: `DenyOtherRegions` (GitHub roles), region condition (watchdog) | yes (D2, C5, W3) | the registry's region | no |
| Tag removal or rewrite | yes: `DenyTagRemoval`, `DenyControlTagRewrite`, `DenyTagWrites`; `CreateTags` only at creation | yes (D4–D6, C14–C15, A2) | — | no |
| State and registry agree | — | — | cleanup: absent from the state, or in the state but tagged for another deployment, is an inconsistency | no |
| A listing fails | — | — | watchdog blocks the deployment; cleanup records an inconsistency | no |

**The default-VPC protection of NAT gateways and VPC endpoints is not fully guaranteed by the
tags.** A NAT gateway in a default VPC that someone tagged with this project's tags, a well-formed
deployment ID and a campaign name would pass IAM; the code keeps it.

## 5. Tests and mutations (measured locally)

- `tests/test_f12_nat_endpoint.py`, 20 tests with sub-tests for every case below:
  - the policy file evaluated per scenario (IAM's documented semantics; a missing key, a wrong
    value, a malformed ID, a foreign name, no tags, the legitimate resource of each profile);
  - the watchdog and the cleanup: project tag missing or wrong, deployment tag missing or wrong,
    both missing, permanent, another deployment, default VPC, a VPC of another deployment, VPC
    unknown, default VPCs unknown, name missing or foreign, the registry prefix unknown, a
    protected VPC (`is_default` disagreeing with the default-VPC list; permanent), a listing
    error, the default-VPC read failing, registry and state diverging, and the legitimate resource.
- `tests/test_watchdog_lease.py`: the endpoint fixtures now carry a VPC of the deployment and a
  name with the registry prefix. The assertions are unchanged.
- `terraform test`: `f12_nat_endpoint_identification` (exact statements, one condition each,
  attachments, the watchdog restatement, default-VPC denies kept, the G1 allow unchanged).
- Mutations, all detected: 12 IAM mutations (`tools/checks/iam_mutations.py`, `f12-*`) and 8 code
  mutations (`tools/checks/lease_mutations.py`, `f12-*`).
- Required by the integrity check: `tools/checks/required/f12-nat-endpoint.json`.
- Full local run on the final change: 622 unit tests OK (37 integration skips, run by the
  `adapters` job); 117 of 117 lease and code mutations and 57 of 57 IAM mutations detected;
  `tools/terraform/check.sh` exit 0, Checkov 0 failures in every profile; Ruff, `check_repo`
  (0 findings) and the integrity check (14 registers, 0 problems).

**Negative results during the work (kept):**
1. The code mutation `f12-default-vpc-counted-as-the-deployments` first survived: the test put the
   NAT gateway itself in the default VPC, which another check already kept. A test now isolates
   the VPC's own protection (`is_default` disagreeing with the default-VPC list; a permanent VPC).
2. The first full run failed six watchdog tests (`test_lifecycle`, the `watchdog` simulation
   scenario): the fake cloud names resources exactly the prefix, and the check required the
   prefix followed by `-`. The check now accepts the prefix itself or the prefix and `-`; a test
   and a mutation (`f12-name-prefix-without-separator`) show that a longer prefix of another
   deployment is still refused.
3. Moving the statements into the JSON file required re-anchoring the IAM mutations; all twelve
   were run again and detected.

## 6. Residual risks

1. IAM cannot tell one deployment from another; the code does (exact registry match, the
   deployment's VPC). A role used outside this code is bound only by the tags.
2. The default-VPC protection of these two actions rests on the tags and the code, not on IAM.
3. A deployment ID or name outside the patterns (a future profile, a changed generator) would make
   the removal fail closed; changing the patterns needs a plan.
4. Break-glass and administrator sessions are not bound by role policies (document 24).
5. Nothing here is validated in AWS until the level-A proposal (section 7) runs.

## 7. Proposed real validation (not authorized; needs its own authorization)

**Objective.** Show in AWS that the planned policies deny `DeleteVpcEndpoints` and
`DeleteNatGateway` without every identification, and allow them for a correctly tagged resource,
with no destructive call on anything outside a disposable test VPC.

**Design.**
- A disposable, non-default VPC created for the test only (tags `pdr:project`,
  `pdr:deployment-id = smoke-<MMDDHHMM>-f12v`, `Name`), with a **gateway** VPC endpoint for S3 (no
  hourly charge) per tag case, and one **private** NAT gateway (no Elastic IP) for the NAT case.
- **Calls with `DryRun=true`** where the API supports it (both actions take `DryRun`): AWS checks
  the authorization and answers `DryRunOperation` (allowed) or `UnauthorizedOperation` (denied)
  without deleting.
- The principal: a temporary role with the planned cleanup inline policy and both managed
  policies, assumable only by the owner's session, created and deleted in the same session (an
  IAM change: part of this authorization). No GitHub role is assumed outside its workflow.
- No resource of the default VPC is a target. The default-VPC case is not tested in AWS: IAM has
  no key for it, and the code's protection is shown offline.
- Teardown: the endpoints, the NAT gateway, the VPC and the role, then an inventory showing none
  left.

**Cases and acceptance:** each tag case of section 4 gives `UnauthorizedOperation`; the legitimate
endpoint and NAT gateway give `DryRunOperation`; a final real delete of the legitimate endpoint
succeeds; nothing outside the test VPC is touched; the inventory after teardown is empty.

**Cost (estimate, list prices):** a private NAT gateway at about USD 0.045 an hour for at most
30 minutes, about USD 0.03; gateway endpoints, the VPC, IAM and dry-run calls: no charge. Total
under USD 0.05, inside the USD 50 budget and outside the C1 allocation.

**Limits and risks:** a dry run shows the authorization decision, not the service's own checks; a
NAT gateway takes minutes to delete (the run waits for `deleted`); the temporary role is an IAM
change and must be removed even on failure (the teardown runs in a `finally`).
