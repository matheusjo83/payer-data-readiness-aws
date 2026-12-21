# Results: cleanup role (0.8-77) and the retained evidence bucket (0.8-79)

Executed 2026-12-21 under D-101, following the [authorization package](cleanup-079-authorization.md). Times in UTC.
Labels: measured unless stated otherwise. Sanitized: no account, role, bucket or key identifier. The raw outputs are in
the owner's folder. NOT SHOWN EQUIVALENT unchanged.

## Outcome

| # | Step | Result | Stop criteria |
|---|---|---|---|
| 1 | Cleanup role, minimal change | Plan from `main` `6f98ba2` (equal to `7c168b8` in `infra/terraform` and `lifecycle`): **0 to add, 1 to change, 0 to destroy**. The change was the cleanup role's inline policy: `EvidenceVersionReads` added, no statement removed, no other attribute changed. Saved plan SHA-256 `f500570f…fd0713` checked, and `main` had not moved. **Apply 22:51:47 to 22:51:56, `Apply complete! Resources: 0 added, 1 changed, 0 destroyed.`** Post-apply plan: `No changes`. Watchdog `DISABLED`, environment only `PDR_REGISTRY_URI`, code SHA-256 equal to the archive | none hit |
| 2 | Authenticated validation | `iam_simulate.py`: **454 rows, 0 mismatches**. Every asserted row of the 485-row matrix was simulated; the other 31 are `not-required` and are not simulated by design. The package's "485 rows" was imprecise. The six `s3:GetObjectVersion` rows: cleanup allowed on evidence objects, and implicit deny elsewhere and for the other roles. Targeted on the real names: retained bucket under `evidence/` **allowed**; same bucket outside `evidence/` implicit deny; state bucket implicit deny | none hit |
| 3 | Retained bucket removal | `cleanup.yml` plan 50923325171 (23:16Z): verdict `clean`, 1 eligible, 0 inconsistencies, lease released, no run in progress. The tag index also listed the rc.4 ECS cluster, which is `INACTIVE` (deleted). Execute 50923599757 (23:18Z to 23:20Z): **`evidence_verification: verified`** against the rc.4 campaign artifact (run 49917263176); `terraform destroy` exit 0; the bucket deleted; no failure; verdict `clean`. No environment approval was requested | none hit |
| 4 | Independent audit (owner's session, outside the workflow, 23:21Z) | the bucket: `head-bucket` 404. 0 resources tagged with the deployment, except the `INACTIVE` cluster record. No RDS instance, DB subnet group or manual snapshot; no non-default VPC, NAT gateway, VPC endpoint, Elastic IP or network interface; no load balancer, secret, state machine or active ECS cluster. One bucket left in the account, the state bucket. Watchdog `DISABLED`. Guardrails plan `No changes` | agrees with the workflow |
| 5 | Registry | The verify (23:20:35Z) wrote **`audited-clean`**: audit clean, residual 0, listing errors 0, no evidence bucket left. Read back by step 4: one entry, `audited-clean`. Lease `released`, generation 3, outcome `clean` | confirmed |

**0.8-77 and 0.8-79 are closed.** The rc.4 deployment is `audited-clean`, so the rc.4 cycle 1 recovery is complete.

## Cost

About USD 0.00 (estimate): IAM changes and simulation carry no charge, and the S3 requests (a listing, 39 versioned reads,
deletions) cost well under a cent. USD 0.01 is booked as a ceiling, project operations, outside C1. Billing pending.

## Rework and lessons

- The first parallel simulation, one process per role, hit IAM throttling: 17 errors, none a policy mismatch, kept as
  evidence. The sequential run is the reliable form.
- One sequential run was lost because `--out` was given a folder instead of a file. The tool simulated every row, then
  failed to write. It was rerun: about 10 minutes of rework, no AWS effect.
- The S3 lifecycle deadline (expiry from 2026-12-24 00:00Z) set the timing. The step finished about 48 hours before it.

## Not done here

- `release-gates.json` (rc.4 retirement and its USD 0.25) and the C1 cap of USD 4.00: awaiting the owner's authorization
  (D-100).
- rc.5, cycle 2, C2 and C3: not started. 0.8-81 (perl) and 0.8-74 still block them.
