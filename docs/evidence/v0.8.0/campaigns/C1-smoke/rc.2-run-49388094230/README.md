# C1 cycle 1, v0.8.0-rc.2 — run 49388094230 (MEASURED, sanitized)

- Source: GitHub Actions run 49388094230 (campaign.yml, ref main 00799e5, tag v0.8.0-rc.2 = c331c78), 2026-12-14 20:42:55Z–20:48:37Z.
- Outcome: failure. deploy = recovery (terraform apply: 47 AccessDenied, explicit identity-policy deny on
  tag-on-create: iam:TagRole 22, secretsmanager:TagResource 8, rds:AddTagsToResource 3, ecs:TagResource 1;
  45 resources created first). smoke/benchmark not run; export refused (no lease window from deploy);
  terraform destroy exit 0, 45 destroyed; audit clean (no residual) but stage = failure (disagrees with destroy);
  reconcile failure (registry = destroyed, recovery path applies); report: EEF 40 of 58 required, incomplete.
- Root-cause HYPOTHESIS (not verified): guardrail statement DenyControlTagRewrite treats create-time tagging as
  "resource has no tags yet"; for IAM/ECS/RDS/Secrets Manager the request tags appear to satisfy
  aws:ResourceTag/pdr:deployment-id at authorization. EC2 (ec2:CreateAction path) was not affected.
- Independent read-only residual check (owner profile, 20:5xZ): 0 IAM roles/policies, 0 secrets, 0 ECS/RDS,
  0 non-default VPCs/SGs, 0 VPC endpoints/EIPs, 0 campaign buckets; Tagging API still listed 7 deleted
  EC2 ids (6 SG rules, 1 VPC endpoint) — each confirmed NotFound (index lag). Watchdog DISABLED. Leases 6/6 released.
- Costs: estimate only (cost.estimate_usd 2.478, execution 1.08, list prices); infrastructure hours 0.052 (measured);
  billed pending (Cost Explorer, 0.8-05). No billed figure is claimed.
- Layout: artifacts/ (all 7 run artifacts as downloaded), job-logs/ (job logs fetched via API), all sanitized.
