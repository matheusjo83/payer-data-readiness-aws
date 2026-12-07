# Resource lifecycle policy

Status: proposed (AWS v0.1.0). Implemented and tested locally in v0.4.0; exercised on AWS only from
v0.8.0, under explicit authorization. Design rationale: [ADR 0008](adr/0008-lifecycle-teardown-watchdog.md).

## Rules

1. **Nothing exists outside a campaign** except the guardrail stack (state bucket, OIDC role,
   budget, SNS topic, watchdog), about USD 0.05 per month.
2. **Every campaign resource is created by Terraform or by a state machine of the campaign**, never
   by hand, and carries the tags `pdr:project`, `pdr:experiment-id`, `pdr:deployment-id`,
   `pdr:release`, `pdr:upstream`, `pdr:expires-at`, `pdr:owner`, `pdr:managed-by`.
3. **Maximum lifetime 24 hours** from deployment (`pdr:expires-at`); the authorized window may be
   shorter and is then the one enforced.
4. **Lifecycle:** Preflight → Deploy → Smoke test → Benchmark → Evidence export → Destroy →
   Residual audit → Reconcile. Export, Destroy and Audit run after success, failure,
   cancellation or timeout.
5. **Evidence before destruction:** the evidence package is copied out of AWS and its checksums
   verified before the evidence bucket may be deleted.
6. **Scope of deletion:** only resources in the campaign's Terraform state, or carrying the
   project tag **and** a deployment ID registered at deploy time **and** past expiry (watchdog).
   An untagged or foreign resource is never deleted; it is reported.
7. **The watchdog outlives the campaign** until the residual audit is clean.
8. **Waiting periods:** none expected (no customer managed KMS keys; Secrets Manager deleted
   without a recovery window; RDS without a final snapshot and with automated backups deleted).
   Any resource that cannot be deleted at once is listed in the audit with its date.

## Deletion checklist (residual audit)

ECS services and tasks · EC2 instances · RDS instances, snapshots and retained automated backups ·
EBS volumes and snapshots · load balancers and target groups · NAT gateways · VPC endpoints ·
Elastic IPs · unused network interfaces · ECR images and repositories · S3 objects, object
versions and buckets · CloudWatch log groups · EventBridge schedules · Step Functions state
machines · Lambda functions · SQS queues · SNS topics · experiment secrets · security groups,
subnets, route tables and the VPC.

The audit's output (resource type, identifier with the account ID removed, tag values, state) is
part of the evidence package; a non-empty audit fails the campaign.
