# Redactions in the repository copies of the C1 evidence packages

The original artifacts are unchanged: in GitHub Actions (retention 90 days) and in the owner's local
evidence store. The repository copies differ only as listed here, so that `check_repo.py` passes.

| Package | File | Change | SHA-256 before | SHA-256 after |
|---|---|---|---|---|
| rc.1-run-49138425217 | `campaign-report/evidence/results/execution/audit.json` | One sanitizer placeholder in ARN form (an SQS ARN prefix whose account was already `<account-1>`) replaced with `<arn-5>`. The package's own `SHA256SUMS` keeps the original value for this file. | `274735eba5eec0107df399e8902b8f095392b4089d5145beac3373bfb2b48eef` | `72b2194cd7149e3d0fd3bc26310a9b3bd21d423f1f0216afab489b143364396a` |
| rc.2-run-49388094230 | `job-logs/` (6 job logs) | Not copied: GitHub masks the credentials (`***`), but the masked environment lines still match the secret-key pattern. The run artifacts in `artifacts/` are the evidence of record. `PACKAGE-SHA256SUMS` still lists the logs. | – | – |
