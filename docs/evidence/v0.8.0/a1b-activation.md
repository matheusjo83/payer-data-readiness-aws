# A1b activation (D-86, D-87): registry initialized, workflow revised, pull request prepared (not merged, not run)

Recorded 2026-12-12.
- **D-86.** The owner approved PR #41, which was merged by the owner as `428bf97`, and authorized
  preparing the activation pull request after a read-only check of the registry. **The registry
  did not exist**, so the work stopped before the pull request (section 2).
- **D-87.** The owner then approved:
  - creating the empty registry with one conditional write (section 2A);
  - `disable-retry: true` on the four credentials steps, with a new hash to be reviewed in the
    pull request (section 4).

**Order deviation (recorded, history kept).** The activation branch was prepared locally before
the registry check had run. The SSO session had expired, and the local commit is `3eb6019`. The
instruction was to prepare only after that check. Nothing was pushed or opened before the check,
and that commit is kept as it is.
- **Not authorized:** merging it, or running A1b. Each needs its own authorization.
- **Presence does not mean authorization:** that the workflow is on the branch, or later on
  `main`, does not authorize running it.

## 1. Synchronization

- #41 was merged at 19:42:13Z. Its checks passed: `checks`, `lint`, `security`, `terraform`,
  `adapters` and `mutations`.
- The branch `a1b-activation` starts from `origin/main` `428bf97`.
- **No concurrent work:**
  - no other pull request is open, and there are no stashes;
  - the other local worktrees hold only untracked build directories;
  - the unmerged local branches `a79-c1-scope-docs` and `backup/a81-resolution-5000819` were left
    untouched.

## 2. Read-only check of the registry

Read only, authorized by the owner. Operator's SSO profile, us-east-1, 2026-12-12 19:50:46Z.
- The first attempt, at 19:44Z, stopped before any request: the SSO token had expired. The owner
  renewed it.
- Nothing was written. No bucket name, account or ARN is recorded here.

| Check | Result |
|---|---|
| Identity | the caller's account equals the profile's SSO account; the role is the SSO permission set |
| Session, profile, region | valid; `pessoal`; us-east-1 |
| Bucket | `terraform output state_bucket` of the guardrails root equals the only `pdr-tfstate-*` bucket; location us-east-1; every S3 read named the account as expected owner |
| `registry/deployments.json` | **absent**: `HeadObject` 404; no version and no delete marker under `registry/` |
| Schema | not applicable (no object) |
| Active campaigns | none: no registry entry, so nothing registered; the deployment registry has never been written |
| Unexpected changes | none: the top level holds only `guardrails/` and `leases/`; `leases/` holds A1a's two keys only (3 and 20 versions, no marker, last written 18:23:33Z and 18:23:34Z, as the A1a record says) |

**Consequence.**
- The A1b run job proves `PDR_STATE_BUCKET` by reading the registry, with an expected owner. With
  no registry, that job would stop before any lease call. The run role has no `s3:ListBucket` on
  the state bucket, so a missing key gives 403, the same answer as a wrong owner.
- So the registry is a precondition, and the activation pull request was not opened.

**Proposal: a separate initialization, needing the owner's authorization.**
- **Option 1 (recommended).** The operator creates the empty registry once, with a conditional
  create.
  - The bytes are `Registry().dumps()` of `lifecycle/pdr_lifecycle/tags.py`:
    `{"deployments": []}` with a trailing newline, 24 bytes, SHA-256 `b0218484…c652`. They are the
    same bytes the controllers write: `put_json`, indent 2.
  - The request is `PutObject` with `If-None-Match: *`, `ExpectedBucketOwner` and
    `ContentType: application/json`. Then a read-back of the version, the bytes and the hash.
  - **The readers agree with it:**
    - `unresolved_deployments` sees no deployment, so nothing blocks;
    - the watchdog and cleanup have nothing to act on;
    - the first deploy appends with `If-Match`, exactly as it would to the object it now
      creates.
  - W4 covers `leases/` only, so the operator's write is not refused. It writes nothing under
    `leases/`.
  - **Cost:** 1 PUT and 3 reads, under USD 0.00001.
- **Option 2.** Change A1b so the run job does not need the registry. Not recommended: without
  a readable object, the run role cannot tell a missing key from a wrong bucket owner, so the
  `PDR_STATE_BUCKET` check would be lost.
- **Option 3.** Wait for C1's first deploy, which creates the registry. Not recommended: A1b is a
  prerequisite of C1.

## 2A. Registry initialization (D-87, the one authorized AWS write)

**Before the write.**
- **Offline validation**, with the project's real readers. The candidate is `Registry().dumps()`:
  `{"deployments": []}` and a newline, 24 bytes, SHA-256
  `b02184845cf0ee9d5ea6ce2606cfdafea55c5e6fea20e92ce6a014dd83f6c652`.
  - `tags.Registry` reads 0 deployments, and dumping gives identical bytes.
  - `campaign.put_json` formats it identically.
  - `campaign.unresolved_deployments` returns nothing, so nothing is blocked.
  - `watchdog.run` in dry-run makes no session call and takes no lease.
  - `cleanup.registry_entry` refuses an unknown deployment.
  - Under moto, a second `If-None-Match` create gets 412. The first deploy's `register` on the
    created object succeeds, and `unresolved_deployments` then reports it as active.
- **Script.** It lives outside the repository, makes one attempt per client and prints sanitized
  facts only.
- **Run 1 (19:57:06Z):** stopped before the write. My precondition was wrong: it required no
  delete marker anywhere in the bucket. Terraform's S3 lockfile (`guardrails/*.tflock`) leaves one
  marker per lock release (9; the last at 12:15:34Z), which is expected. The condition was
  narrowed to `leases/` and `registry/`.
- **Run 2 (19:57:39Z):** stopped on an `SSLError` in a read, before the write. With retries off,
  a transient network error is not repeated.
- **Run 3 (19:58:20Z to 19:58:39Z):** completed.

| Run 3 step | Result |
|---|---|
| Identity | SSO session valid; the account equals the profile's; the role is the SSO permission set; `pessoal`, us-east-1 |
| Bucket | the only `pdr-tfstate-*`; equals `terraform output state_bucket`; us-east-1; versioning `Enabled`; default encryption AES256 (bucket key off) |
| Watchdog | schedule `pdr-watchdog-hourly` `DISABLED`; `PDR_WATCHDOG_MODE` unset, so dry-run |
| Before | registry absent (404), no version under `registry/`, so no campaign; 43 versions over 4 keys (Terraform state and lockfile, A1a's two leases with 3 and 20 versions, no marker on `leases/`) |
| Write | `PutObject` with `If-None-Match: *`, `ExpectedBucketOwner`, `ContentType: application/json` and `ChecksumSHA256`, made once: **200**, version created, SSE AES256 |
| Read-back | identical bytes and SHA-256; S3's own SHA-256 checksum matches; schema `{"deployments": []}`; same version; AES256 |
| After | exactly one version added (`registry/deployments.json`); nothing removed or changed; A1a's leases unchanged |

The bucket policy, W4, IAM and Terraform were not touched. Logs are sanitized, with no bucket
name, account or ARN.

## 3. F-13 on Python 3.12 (offline)

**Environment.**
- Image: the pinned `python:3.12-slim` (digest in `upstream.lock`), with Python 3.12.16 and
  pip 25.0.1.
- The container ran with `--network none`, so AWS could not be reached.
- No credentials were present: `AWS_CONFIG_FILE` and `AWS_SHARED_CREDENTIALS_FILE` were
  `/dev/null`, and the instance metadata lookup was disabled.
- The repository was mounted read-only.
- The wheels were the seven files downloaded from PyPI for #41. pip installed them with
  `--no-index --require-hashes --only-binary=:all: --no-deps`, so each was checked against
  `tools/requirements-aws.txt`.

| Check | Result |
|---|---|
| `import boto3` before the install | `ModuleNotFoundError`: the image has no boto3 (only pip) |
| Install with the required hashes | passed: boto3 1.44.20, botocore 1.44.20, jmespath 1.1.0, python-dateutil 2.9.0.post0, s3transfer 0.19.3, six 1.17.0, urllib3 2.8.0 |
| `pip check` | no broken requirements |
| Import of `campaign`, `cleanup` and `a1b_roles` | passed |
| The 8 clients of the controllers (EC2, ECS, IAM, RDS, tagging, S3, Step Functions, STS) | created; credentials resolved: none |
| A remote call | `NoCredentialsError`, before any connection |
| `a1b_roles.py plan` | passed |
| `test_a1b_roles`, `test_rehearsal_attribution`, `test_requirements_aws`, `test_campaign_template`, `test_a1b_workflow` | 35 tests OK, 16 skipped (they need PyYAML, which is not part of the AWS dependencies) |

**D-87 rerun with PyYAML.** In the same image, with the PyYAML 6.0.4 wheel installed by hash
(checked against PyPI), 51 tests passed with **none skipped**:
`test_a1b_roles`, `test_a1b_workflow`, `test_a1b_activation`, `test_campaign_template`,
`test_rehearsal_attribution` and `test_requirements_aws`. The structural check passed too.
`check_repo.py` needs `git`, which the image lacks, so it ran on the host.

**Limitation.** The image is not the runner. `setup-python` installs its own 3.12 build on
`ubuntu-24.04`. The seven wheels are pure Python, so the difference does not affect them; the
first real use stays C1 (F-13).

## 4. Integrity of the approved workflow

- **Hash history.**

  | SHA-256 | Bytes | Status |
  |---|---|---|
  | `888b3cd71f4c2952dff5682b6ebd259bc2f242ed38e5de173e68dddc1c25556e` | #41 (`5275d0f`) | approved with #41 (D-85); superseded by D-87 |
  | `741bc01170f7338de915cef6ff7b97ce18032002e7b8cbeff026b502253e7544` | this pull request | **proposed, not yet approved**: the owner reviews it in this pull request |

- **The change.** `disable-retry: true` in each of the four credentials steps, and the header
  comment reflowed. Nothing else changed: pins, sessions, timeouts, permissions, environments,
  approval, `main`, `confirm` and concurrency are the same.
- **The record.** `approved.json` holds the new hash, with the old one under `history`.
  `.github/workflows/campaign.yml` is a byte-for-byte copy of the source.
- **How changes are controlled.**
  - The `protect-main` ruleset is active on `main` only, with no bypass actor. It requires a
    pull request, with thread resolution, and the five checks, in strict mode. It forbids
    deletion and force push.
  - The owner is the only collaborator, and no CODEOWNERS file exists.
  - The `mutations` check runs but is not required.
- **The hash is not an authorization.**
  - One pull request can change the workflow, its source and `approved.json` together. Then
    the hash matches.
  - What the automated checks still catch:
    - every change that leaves the allow lists (section 6);
    - a copy that differs from the source;
    - any other path.
  - What only the owner's review catches: a coherent change that stays inside the allow lists,
    such as a different timeout. A test records this limit.
  - `check_repo.py`, `a1b_workflow.py`, the integrity registers and the CI workflow are changed
    the same way, by a pull request the owner reviews. `security_integrity.py` refuses the
    silent removal of a registered test.
- **Actions settings (read only).**
  - Actions is enabled, with all actions allowed. Every workflow pins its actions by commit.
  - The default token permission is `read`, and workflows cannot approve pull requests.
  - These settings were not changed.

## 5. The exception in `check_repo.py`

The exception lifts only the rules "OIDC token permission" and "AWS credentials action". It
lifts them **only** for `.github/workflows/campaign.yml`, a path fixed in the code and not read
from the manifest, and only when all of the following hold:
1. `approved.json` names that path and `infra/github/validation/campaign.yml` as its source;
2. the file's SHA-256 equals `approved.json`'s;
3. the file is a byte-for-byte copy of the source;
4. where PyYAML is available (the `adapters` job, the tests), `a1b_workflow.findings()`
   returns nothing.

The two OIDC rules come back for the file if any condition fails, and the message names the
condition. Every other rule still applies to the file, including Terraform and the
environment-to-file map. Every other workflow file keeps every rule.

**The `checks` job has no PyYAML.** There, the exception rests on conditions 1 to 3. The
structure of those same bytes is checked by the `adapters` job, which is also required.

**Not restored:** `aws-oidc-check.yml` and the retired temporary role. No other workflow is
activated.

## 6. The active workflow and what it runs

**The workflow.**

| Property | Value |
|---|---|
| Triggers | `workflow_dispatch` only: no `push`, `pull_request`, `schedule`, `workflow_run` or `workflow_call` |
| Branch | each job has `if: github.ref == 'refs/heads/main'`; the plan step checks `GITHUB_REF` and `GITHUB_WORKFLOW_REF`; `a1b_roles.py` checks both again |
| On other branches | dispatch from another branch fails the `if:`; on another branch the file's content could differ, but the environments deploy from `main` only and STS requires `job_workflow_ref` on `main` |
| Confirmation | the free-text `confirm` input must be `A1b` |
| Jobs | `plan`, `a1b-deploy`, `a1b-cleanup`, `a1b-run`, `a1b-audit`, in series |
| Environments | `aws-campaign` (the owner is the required reviewer), `aws-campaign-cleanup`, `aws-campaign-run`, `aws-audit` |
| OIDC sessions | 900 s; the account is masked |
| Timeouts | 10 min per role job, 5 min for the plan |
| Permissions | workflow `contents: read`; role jobs add `id-token: write` |
| Concurrency | group `campaign`, `cancel-in-progress: false` |
| Outputs | none |
| Artifacts | the plan (token and keys), then each role's sanitized report |

**What it runs.**
- `a1b_roles.py`, plus `a1a_lease.py` and `lifecycle/pdr_lifecycle/lease.py`, which it imports.
- `tools/security/sanitize.py`.
- The seven hash-pinned wheels.
- Nothing from the campaign controller, Terraform, the watchdog or images.

**Retries.**
- **S3:** the lease client already made one attempt per call. This pull request makes the
  identity (STS) and listing clients do the same; a test checks it. That is a script change,
  not a workflow change.
- **GitHub Actions:** it does not retry jobs.
- **`configure-aws-credentials`** (D-87).
  - The pinned commit (`dc15517b`, v6.3.2) reads `disable-retry` with `getBooleanInput`. It wraps
    both `getIDToken` and the assume-role call in one retry helper (12 attempts by default), and
    `disable-retry` turns that helper off.
  - Only `special-characters-workaround` overrides it. The structural check now requires the exact
    credentials inputs, so that option, `retry-max-attempts`, `use-existing-credentials` and
    `sts-endpoint` are refused.
  - The operational template's retries are unchanged in this step, as instructed.

## 7. Tests and mutations

- **`tests/test_a1b_activation.py`:** 12 tests.
  - The accepted copy, and a clean `check_guards`.
  - A divergent hash.
  - A modified workflow (an added byte, a changed timeout, CRLF line endings).
  - A copy that differs from the source.
  - An additional workflow and unauthorized paths (`a1b.yml`, `campaign.yaml`, a subfolder,
    `cleanup.yml`, `publish.yml`).
  - A manifest that tries to move the exception.
  - Only the two OIDC rules are lifted: Terraform and the environment rules still apply.
  - Every other workflow keeps every rule.
  - End to end: a modified active file fails the check.
  - **Simultaneous change of workflow, source and manifest:** all 31 mutations of
    `test_a1b_workflow.py` are refused by the structure. These cover a changed trigger or
    environment, an operational job, provisioning commands and a mode input.
  - **The two limits:** a coherent change inside the allow lists, and the `checks` job without
    PyYAML.
- **Existing tests** keep their names and registrations; two were adapted to the active copy:
  - `test_not_in_a_workflow_directory` now requires the active `campaign.yml`, if present, to be
    the validation copy and never the template;
  - `test_the_operational_template_stays_a_template` requires the same.
- **Integrity register:** `tools/checks/required/a1b-activation.json`.

**D-87 additions.**
- 7 workflow mutations, reported apart from the 31:
  - `disable-retry` removed from one job, `false`, or a string;
  - `retry-max-attempts`, `special-characters-workaround`, `use-existing-credentials`, or
    `sts-endpoint` added.

  All are caught, and its removal is reported once for each of the four jobs.
- A static test: every AWS client on the A1b path passes a one-attempt config. These are the two
  clients of `a1b_roles.py` and `Guarded.client` of `a1a_lease.py`, which A1b's guard inherits. A
  mutation that drops the config is caught. A1a's own identity call is not on the A1b path and
  stays as recorded.
- Integrity register `tools/checks/required/a1b-retries.json`.

## 8. Running A1b later (instructions; not authorized)

**Before the run.**
1. In the merged activation pull request, note the merge commit. Locally, run
   `git show <merge-commit>:.github/workflows/campaign.yml | sha256sum`. It must give
   the hash in `approved.json` at that commit (proposed here: `741bc011…7544`).
2. On the repository's **Actions** tab, select the workflow named **campaign**. Its file is
   `.github/workflows/campaign.yml`.

**Dispatch.**
3. Click **Run workflow**.
4. Under "Use workflow from", select **Branch: main** only.
5. Type `A1b` in **confirm**, then click **Run workflow**.

**Approval.**
6. Open the run. Check that:
   - the commit is the merge commit from step 1;
   - the branch is `main`;
   - the `plan` job passed.
7. `a1b-deploy` shows **Waiting** with "Review deployments". Select `aws-campaign`, then
   **Approve and deploy**.
8. If anything in step 6 differs, choose **Reject** instead.

**Following the jobs.**
9. Each job's summary ends with `<role>: done` or `<role>: STOPPED[ (CRITICAL)]: <reason>`,
   followed by its operation counts.
10. Each job uploads `a1b-<role>`, the sanitized report, and the jobs after a failed job are
    skipped.

**What counts as a failure.**
- Any red job. A `CRITICAL` stop means a protection accepted what it must refuse.
- A job outside `main`.
- A log line showing an account, ARN or bucket name.

**Cancelling.**
11. Click **Cancel workflow** on the run page.
12. **Cancelling does not release a lease.** A key acquired and not yet released stays `held`
    until its expiry, 600 s after its last write, and then stays as an expired object.

**Disabling, right after the run, pass or fail.**
13. On the Actions tab, open **campaign**, then the **…** menu, then **Disable workflow**. The
    same can be done with `gh workflow disable campaign.yml`.
14. The removal of the file, by pull request, follows with its own authorization.

**Operator's read-back** (read only, own authorization). With the operator's SSO profile in
us-east-1, and the plan's date and token from the `a1b-plan` artifact:
15. `ListObjectVersions` with prefix `leases/a1b-validation-<date>-<token>-`:
    - expected keys: `-deploy.json` with 5 versions, `-cleanup.json` with 3, and no `-run.json`;
    - no delete marker.
16. `GetObject` of each version: the states and holders of section 9.
17. `HeadObject` on the registry, unchanged since section 2.
18. Compare each version's ETag with the reports.
19. Record everything without the bucket name.

**Objects left `held` after a failure or cancellation.** Do nothing beyond recording them.
- Every test key is unique to its run, by date and token. No deployment, campaign or later A1b
  run uses it, and the registry does not name it.
- The roles cannot delete it (W4).
- Removing or overwriting it needs its own authorization: the break-glass path, as for A1a. A
  later A1b run uses new keys.

## 9. Expected results (hypotheses, level M)

| Aspect | Deploy | Cleanup | Run | Audit |
|---|---|---|---|---|
| OIDC authentication | credentials for `pdr-github-deploy` (environment `aws-campaign`, `campaign.yml` on `main`) | the same for `pdr-github-cleanup` | the same for `pdr-github-run` | the same for `pdr-github-audit` |
| Assumed identity | role name `pdr-github-deploy`; the account equals its ARN secret's | `pdr-github-cleanup` | `pdr-github-run` | `pdr-github-audit` |
| Positive permissions | list buckets (exactly one `pdr-tfstate-*`); create 200; renew 200; release 200 | the same on its own key; take deploy's released lease with If-Match (generation 2) and release it | HeadObject on the registry 200 (its `RegistryRead`) | list buckets; GetObject on deploy's key 200 (released, generation 2) |
| Negative permissions | none beyond W4 | none beyond W4 | lease GetObject, create, renew and DeleteObject: all 403, with no identity-based allow (A-80 deferred) | lease write (current ETag) 403; DeleteObject 403 |
| W4 | unconditional write 403 (W4 shown when S3 names a resource-based policy); `If-Match: *` and `If-None-Match: <ETag>` refused (403 W4 or 501 S3, D-84); DeleteObject and DeleteObjectVersion 403 | the same | not reached (refused by IAM first) | not reached (refused by IAM first) |
| `PDR_STATE_BUCKET` | — | — | shown to be the state bucket by the registry read with expected owner; otherwise the job stops before any lease call | — |
| Isolation | only the three `a1b-validation-*` keys; the guard refuses others; no SDK retry | the same | the same | the same |
| Logical release | `released` at version 5 (after cleanup) | its own key `released` at version 3 | — | reads released |

**Limits kept.**
- A1a's limitations stay as recorded: the W4 attribution for the wildcard forms, and TLS shown
  only through B8.
- The trusts are not exercised negatively; V-1 is the only evidence of `job_workflow_ref`.
- **Not validated by A1b:** the publish role, A2 and F-12.

## 10. Cost (estimates at list price, not billed amounts)

| Item | Estimate |
|---|---|
| Registry read (section 2): about 5 LIST-class and 2 GET-class requests, STS free | under USD 0.00005 |
| Registry initialization (section 2A): 1 PUT; 3 runs of reads, about 15 LIST-class and 6 GET-class requests in all, plus scheduler and Lambda reads at no charge | under USD 0.0001 |
| A1b run (#41 record, section 7) | under USD 0.001 |
| A1a (earlier record) | about USD 0.0003 |

Kept unchanged: USD 50 in total, USD 3 for C1, USD 0.31 a month recurring.

## 11. Residual risks

- **The new hash is proposed, not approved.** It is approved only by the owner's review of this
  pull request.
- **The registry now exists.** The first deploy appends to it with `If-Match`. The watchdog
  stays disabled and in dry-run.
- **The `checks` job does not see the structure:** without PyYAML it relies on the hash and the
  copy. The `adapters` job checks the structure, and both are required.
- **A coherent change inside the allow lists** is caught only by review.
- **Once merged, the workflow can be dispatched** by anyone with write access. Today that is the
  owner alone, and deploy waits for the owner's approval.
- **Expectations are hypotheses** until the run.
