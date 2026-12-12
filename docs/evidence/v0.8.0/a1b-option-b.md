# A1b, option B: the GitHub roles as a mode of `campaign.yml` (prepared offline, not run)

Recorded 2026-12-12. The owner chose option B (D-85) and authorized its **offline preparation
only**. Nothing here changes IAM, runs Terraform, activates a workflow or runs A1b; each of those
needs its own authorization.

## 1. Why a mode of `campaign.yml`

The deployed trust of each GitHub role checks two claims (read from IAM on 2026-12-12):

| Role | `sub` (environment) | `job_workflow_ref` on `refs/heads/main` |
|---|---|---|
| `pdr-github-deploy` | `aws-campaign` | `campaign.yml` |
| `pdr-github-run` | `aws-campaign-run` | `campaign.yml` |
| `pdr-github-cleanup` | `aws-campaign-cleanup` | `campaign.yml`, `cleanup.yml` |
| `pdr-github-audit` | `aws-audit` | `campaign.yml`, `reconcile.yml` |
| `pdr-github-publish` | `aws-publish` | `publish.yml` |

STS would refuse a separate validation workflow. The alternatives were:
- **Option A:** add a validation file to the trusts. That is an IAM change with its own plan
  and apply.
- **Option B (chosen):** run A1b from the one file all four campaign roles already trust. The
  trust stays unchanged.

The publish role is not part of A1b. It can be used only from `publish.yml` in `aws-publish`, so
it waits for the publication authorization.

## 2. Design

**Mode.** `campaign.yml` gets the input `mode`, with choices `campaign` (the default) and
`a1b-validation`. The A1b mode does this:
- **Preflight.** A typed confirmation is required: the campaign input must be `A1b`, or the run
  stops before anything else. The release gate and the campaign preflight are skipped.
  `a1b_roles.py plan` writes the token and the keys. It needs no AWS call.
- **Campaign jobs.** Deploy, smoke, benchmark, export, destroy, audit, reconcile and report are
  skipped. Each is gated on `inputs.mode == 'campaign'`, and every one of them also needs
  `deploy`.
- **Four validation jobs.** They run in series, and each runs only on `main`:

| Job | Environment (role) | What it shows |
|---|---|---|
| `a1b-deploy` | `aws-campaign` (deploy; the owner approves it as reviewer) | steps 1 to 10 of the A1 protocol on its own key |
| `a1b-cleanup` | `aws-campaign-cleanup` (cleanup) | steps 1 to 10 on its own key, then takes deploy's **released** lease (If-Match, generation 2) and releases it |
| `a1b-run` | `aws-campaign-run` (run) | no lease access (A-80 deferred): read, create, renew and delete refused; `PDR_STATE_BUCKET` checked |
| `a1b-audit` | `aws-audit` (audit) | reads a lease; write and delete refused |

**Keys.** `leases/a1b-validation-<YYYYMMDD>-<token>-<role>.json` for deploy, cleanup and run.
Run's key must never be created. A key name is never a deployment ID
(`<profile>-<MMDDHHMM>-<token>`), and no key is in the registry. The guard refuses every other
key, including A1a's. The SDK makes no retries, and the first unexpected outcome stops the role.
A stopped job stops the jobs after it.

**Identity, without publishing anything.**
- **Account.** The preflight hashes `PDR_ACCOUNT_ID` and hands the hash to the role jobs as a
  **job output only**. Each job compares it with the caller's account.
  - A hash of a 12-digit number can be reversed by enumeration, so it is never in the plan
    artifact, a report or a log.
  - This follows the `cleanup.yml` pattern for its plan salt.
- **Role.** Each job checks that the assumed role is `pdr-github-<role>`.
- **State bucket.** deploy, cleanup and audit find it by listing; there must be exactly one
  `pdr-tfstate-*`. The run role cannot list buckets, so it uses the secret.
  - deploy publishes HMAC-SHA256(salt, bucket) as a job output, with a salt drawn for each run.
  - run compares its secret against it. A wrong `PDR_STATE_BUCKET` stops the run, and neither
    name is shown.
- **Reports.** Each report is sanitized by the script (the bucket name is replaced) and again by
  `tools/security/sanitize.py` before upload.
- **Dependencies.** boto3 is pinned as in `tools/requirements-dev.txt` and installed before any
  credential.

**Criteria.** Expectations come from the deployed policies (level M) and are hypotheses until
run. Steps 6 and 7 follow D-84: 403 means refused, 501 means refused by S3 with W4 not shown,
2xx is critical, and anything else stops. Any accepted forbidden write or deletion is critical.

| Role | Expected (hypothesis) |
|---|---|
| deploy, cleanup | conditional create 200; a second create 412; renewal 200; a stale ETag 412; unconditional write 403; `If-Match: *` and `If-None-Match: <ETag>` 501 (A1a); release 200; `DeleteObject` and `DeleteObjectVersion` 403 |
| cleanup, cross-role | taking deploy's released lease with If-Match 200, generation 2; release 200 |
| run | `GetObject`, conditional create, `If-Match` write and `DeleteObject` on a lease: all 403 (no identity-based allow) |
| audit | `GetObject` 200 (released, generation 2); write with the current ETag 403; `DeleteObject` 403 |

**Read-back.** The roles cannot list versions: deploy and cleanup have only `s3:ListBucket` and
`s3:GetBucketVersioning` on the state bucket. So, after the run, the versions and delete markers
are read with the operator's session. That is a read-only step and needs its own authorization.

## 3. Offline evidence

- **`tools/validation/a1b_rehearsal.py`** replays the workflow against moto, with no AWS access.
  - The roles are real moto roles assumed through moto's STS. The per-role decisions and S3's
    501 are injected at the HTTP layer.
  - **12 scenarios, all as expected** (summary SHA-256 `e01d6969…`):
    - all four roles as the policies say: the deploy key ends `released` at generation 2 with
      5 versions, the cleanup key `released` with 3 versions, the run key absent, no delete
      marker;
    - a bad `PDR_ACCOUNT_ID`; a wrong account hash; the wrong role in a job; a key outside the
      scope; two state buckets; the key already present;
    - an unconditional write accepted (critical); a deletion accepted (critical);
    - a wrong `PDR_STATE_BUCKET`; the run role able to read a lease (critical); audit able to
      write (critical).
  - In every scenario, no report and no plan contains the account or the bucket name.
- **`tests/test_a1b_roles.py`:** 6 tests on the plan, the guard, the hashes and the HMAC.
- **`tests/test_campaign_template.py`:**
  - the modes never mix;
  - each A1b job runs in its role's environment, only on `main`, without `campaign.py` or
    Terraform;
  - the jobs run in series;
  - dependencies are installed before credentials;
  - reports are sanitized before upload;
  - the account hash travels only as a job output.
- **Integrity register:** `tools/checks/required/a1b-option-b.json`.

## 4. What running A1b needs (none authorized)

1. Merge of this preparation.
2. **Activation.** Today `check_repo.py` refuses OIDC tokens and AWS credential actions in
   `.github/workflows/` (D-25). Running A1b needs a scoped exception for `campaign.yml` and the
   move of the file into `.github/workflows/`. Both need the owner's authorization.
3. **The campaign mode becomes runnable too.** Moving `campaign.yml` makes `mode: campaign`
   dispatchable from `main`. Its protections remain:
   - only the owner can dispatch it;
   - deploy waits for the owner as reviewer;
   - the preflight checks the release gate, the estimate and the account;
   - the shared denies apply.

   A further guard is possible before activation: the preflight could refuse `mode: campaign`
   until C1 is authorized, for example through a reviewed file on `main`. That is the owner's
   decision.
4. A1b itself, with the owner approving `a1b-deploy` in `aws-campaign`.
5. The read-back of section 2, with the operator's session.

**Cost (estimate).**
- About 25 S3 writes and lists and about 25 reads: under USD 0.001 at list price, plus a few
  kilobytes of storage. This is not zero, and it is to be reconciled with the bill.
- Actions minutes on GitHub-hosted runners are not an AWS cost.

## 5. Found while preparing (not part of A1b)

- **F-13: the campaign jobs never install boto3.** Every OIDC job of `mode: campaign` runs
  `tools/lifecycle/campaign.py`, which imports boto3 for its `aws` backend. `setup-python`'s
  interpreter does not include boto3, and no step installs it.
  - Found by reading; not run.
  - The A1b jobs install it.
  - The campaign jobs need the same step before C1. Recorded in the backlog (0.8-20).

## 6. Residual risks

- **Administrator session for the read-back:** A1b's own evidence is the roles' S3 answers.
  The version history comes from the operator.
- **Expectations are level-M hypotheses** until the run.
- **The trusts are not exercised negatively.** For example, a role is never attempted from
  another environment, because a job cannot hold another environment's secret. V-1 showed that
  `job_workflow_ref` is evaluated.
- **Activation of `campaign.yml`** (section 4, item 3).
