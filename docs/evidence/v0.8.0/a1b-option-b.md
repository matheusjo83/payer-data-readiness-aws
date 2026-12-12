# A1b, option B: the GitHub roles from a validation-only `campaign.yml` (prepared offline, not run)

Recorded 2026-12-12. The owner chose option B (D-85) and authorized its **offline preparation
only**. Nothing here changes IAM, runs Terraform, activates a workflow or runs A1b; each of those
needs its own authorization.

**Revision, 2026-12-12 (owner's review of the first preparation).**
- The first version made A1b a `mode` input of the operational template. The owner refused that:
  the first active `campaign.yml` must allow A1b only, by construction. It must not depend on
  `if:` conditions or on the operator choosing the right input.
- The first version also passed a SHA-256 of the account ID between jobs. That is enumerable, so
  it was unsafe even as a job output.
- Both were replaced, as sections 2 and 3 describe. That first version (commit `f9488c4`) stays
  in the history.

## 1. Why a file named `campaign.yml`

The deployed trust of each GitHub role checks two claims (read from IAM on 2026-12-12):

| Role | `sub` (environment) | `job_workflow_ref` on `refs/heads/main` |
|---|---|---|
| `pdr-github-deploy` | `aws-campaign` | `campaign.yml` |
| `pdr-github-run` | `aws-campaign-run` | `campaign.yml` |
| `pdr-github-cleanup` | `aws-campaign-cleanup` | `campaign.yml`, `cleanup.yml` |
| `pdr-github-audit` | `aws-audit` | `campaign.yml`, `reconcile.yml` |
| `pdr-github-publish` | `aws-publish` | `publish.yml` |

STS would refuse a workflow with any other name. Option A would add a name to the trusts, which
is an IAM change. Option B keeps the trusts and the name.

The trust checks the **path**, not the content. So the first content at
`.github/workflows/campaign.yml` is a different, validation-only file.

The publish role is not part of A1b: it waits for `publish.yml` and the publication
authorization.

## 2. The validation-only workflow (structural lock)

**Files.**
- [`infra/github/validation/campaign.yml`](../../../infra/github/validation/campaign.yml): inactive.
  It is the only content that may first be activated.
- The operational controller stays the inactive template
  [`infra/github/templates/campaign.yml`](../../../infra/github/templates/campaign.yml), back to
  `main`'s version with the F-13 fix (section 5). It has no A1b mode.

**What the file contains: one thing.**
- **Trigger:** `workflow_dispatch` only.
- **Input:** one free-text input, `confirm`, with no default and no options. The plan job
  stops unless it is `A1b`. **No input selects anything.**
- **Jobs:** `plan`, then `a1b-deploy`, `a1b-cleanup`, `a1b-run` and `a1b-audit`, each needing all
  the jobs before it.
- **Commands:** the A1b script, the hash-pinned dependency install, the report sanitization,
  and the plan's own guard. Nothing else.
- **Absent paths:**
  - no deployment, no Terraform, no campaign controller (`campaign.py`), no cleanup controller;
  - no publication, no image, no watchdog;
  - no C1, C2 or C3.

**Why this does not rest on an `if:`.**
- [`tools/checks/a1b_workflow.py`](../../../tools/checks/a1b_workflow.py) checks the file
  against **allow lists**:
  - the exact job list;
  - the exact input;
  - the exact trigger;
  - the allowed actions, pinned by commit;
  - **every line of every `run:` block**, against a closed set of commands.
- A deny list of operational words is added on top.
- [`tests/test_a1b_workflow.py`](../../../tests/test_a1b_workflow.py) applies **31 mutations**,
  each a plausible edit that would bring back an operational path, and requires each one to be
  caught. Among them:
  - a mode input, a deploy job, `terraform apply` and `destroy`;
  - the campaign controller, the cleanup controller, `docker push`, enabling the watchdog
    rule, an AWS CLI call, an arbitrary script;
  - an unlisted action, or an action pinned by tag;
  - a push trigger, a schedule, a default for `confirm`;
  - no `if:` or `if: always()`;
  - the run job in the deploy environment, with the deploy secret, or acting as deploy;
  - a 1-hour session, an unmasked account, an OIDC token in the plan job, `contents: write`;
  - a job output, the account secret, the state bucket outside the run job;
  - jobs in parallel, uploading the raw report, an unpinned install, the publish role.
- **The approved bytes are fixed.**
  - [`approved.json`](../../../infra/github/validation/approved.json) records the file's SHA-256,
    `888b3cd71f4c2952dff5682b6ebd259bc2f242ed38e5de173e68dddc1c25556e`.
  - A test fails when the file and the hash differ, so any change needs a new review.
  - *Later (D-87):* this hash was superseded by `741bc011…`, which adds `disable-retry`.
    The new hash is proposed for review in the activation pull request; see
    [the activation record](a1b-activation.md), section 4.
- **Inactive today.** A test shows that `check_repo.py` refuses the file in place: an OIDC token
  and the AWS credentials action are both refused in `.github/workflows/`.
- The CI `lint` job runs actionlint and zizmor on the file, as it does on the template. Both
  report no findings.

**Defence in depth at run time.**
- Each job has `if: github.ref == 'refs/heads/main'`.
- The plan step checks `GITHUB_REF` and `GITHUB_WORKFLOW_REF`.
- `a1b_roles.py` checks both again before any AWS call.
- STS checks the `sub` and `job_workflow_ref` claims.

**Jobs.**

| Job | Environment | Secrets it can read | `id-token` | Session | What it shows |
|---|---|---|---|---|---|
| `plan` | none | none | no | none | the token and keys (no AWS call) |
| `a1b-deploy` | `aws-campaign` (the owner approves) | `PDR_DEPLOY_ROLE_ARN` | write | 900 s | steps 1 to 10 of the A1 protocol on its own key |
| `a1b-cleanup` | `aws-campaign-cleanup` | `PDR_CLEANUP_ROLE_ARN` | write | 900 s | steps 1 to 10 on its own key; takes deploy's released lease (If-Match, generation 2) and releases it |
| `a1b-run` | `aws-campaign-run` | `PDR_RUN_ROLE_ARN`, `PDR_STATE_BUCKET` | write | 900 s | no lease access (A-80 deferred): read, create, renew and delete refused |
| `a1b-audit` | `aws-audit` | `PDR_AUDIT_ROLE_ARN` | write | 900 s | reads a lease; write and delete refused |

- Workflow permissions: `contents: read`; no job has more than that plus `id-token`.
- 900 seconds is the shortest STS session; each job has a 10-minute timeout.

**Keys.**
- The keys are `leases/a1b-validation-<YYYYMMDD>-<token>-<role>.json` for deploy, cleanup and
  run. Run's key must never be created.
- A key name is never a deployment ID, and no key is in the registry.
- The guard refuses every other key, including A1a's.
- The SDK makes no retries, and the first unexpected outcome stops the role. A stopped job stops
  the jobs after it.

## 3. Identifiers: nothing crosses jobs

The owner asked whether the account and the bucket comparison relied on enumerable hashes. It
did: the first version passed SHA-256(account) between jobs as a job output. Job outputs are
visible to anyone who can read the run, and a 12-digit number is enumerable. It was removed.
**A1b now computes no hash or HMAC of any identifier.** Nothing identifying crosses jobs. The
plan artifact holds a token and key names only. Each job checks its own identity:

| Check | How, inside the job |
|---|---|
| The role | The assumed-role name must be `pdr-github-<role>`. The role ARN secret must be that role under `/pdr/`. |
| The account | The caller's account must equal the account in the job's own role ARN secret, which GitHub masks. `PDR_ACCOUNT_ID` is not used. |
| The bucket (deploy, cleanup, audit) | There must be exactly one `pdr-tfstate-*` bucket when listing. The caller's account is the expected bucket owner on every S3 call. |
| The bucket (run, which cannot list) | Its first call is HeadObject on `registry/deployments.json` in `PDR_STATE_BUCKET`, with the caller's account as expected owner. That object is the one its policy lets it read (`RegistryRead`, `pdr-tfstate-*` only). Only a 200 passes: the bucket exists, belongs to the account and matches `pdr-tfstate-*`. Deploy found exactly one such bucket, so it is the same bucket, shown without sharing its name. Anything else stops the job before any lease call. |

**Checklist against the owner's criteria.**
- **No enumerable hash:** none is computed.
- **No HMAC key to protect:** there is no key, because nothing is compared across jobs.
- **No raw identifier in outputs:** no job has outputs.
- **No exposure in error messages:**
  - `safe()` scrubs every report and message: ARNs, 12-digit numbers, `pdr-tfstate-*` names,
    access key IDs, and the job's own role ARN and bucket.
  - AWS error messages are reduced to a code and an attribution phrase.
  - Lease errors keep only their type.
  - Tracebacks are replaced by the exception type.
  - `tools/security/sanitize.py` runs again before upload.
- **No unnecessary persistence:** the raw report stays on the runner; only `publish/` is
  uploaded. Artifact retention is 90 days, the same as the other workflows' evidence.
- **No credentials or OIDC tokens exposed:**
  - `configure-aws-credentials` masks the account;
  - `checkout` keeps no credentials;
  - the scripts never print credentials;
  - the OIDC token is requested only by the action.

**Precondition.** `registry/deployments.json` must exist. If it does not, the run job stops
before any lease call. Its existence is part of the read-back authorization (section 7, step 5).

## 4. Offline evidence

- **`tools/validation/a1b_rehearsal.py`** replays the workflow against moto, with no AWS access.
  - **16 scenarios, all as expected** (summary SHA-256 `b8a87d04…`).
  - **The happy path:**
    - the deploy key ends `released` at generation 2 with 5 versions;
    - the cleanup key ends `released` with 3 versions;
    - the run key is absent, and there are no delete markers.
  - **Refused before any lease call:**
    - a bad token;
    - dispatch from another branch, or from another workflow file;
    - a role ARN secret naming another account;
    - the wrong role in a job;
    - a key outside the scope;
    - two state buckets;
    - the key already present.
  - **Stopped and marked critical:**
    - an unconditional write accepted;
    - a deletion accepted;
    - the run role able to read a lease;
    - audit able to write.
  - **Stopped (not critical):**
    - an unexpected 500;
    - a wrong `PDR_STATE_BUCKET`;
    - the registry absent.
  - In every scenario, no report, plan or printed line contains the account, the bucket name or a
    role ARN.
- **Tests:**
  - `tests/test_a1b_workflow.py`: the structural lock, the 31 mutations, environments and roles,
    the approved hash, the refusal in place, A-80 still deferred (the run policy grants nothing
    on `leases/`);
  - `tests/test_a1b_roles.py`: plan, guard, main and workflow-file only, role ARN, scrubbing,
    the run role's bucket check;
  - `tests/test_rehearsal_attribution.py`: section 6.
- **Integrity registers:** `tools/checks/required/a1b-option-b.json`, `f13-aws-sdk.json`.

## 5. F-13: the operational template never installed boto3 (corrected offline)

Every job of the template that assumes a role runs `campaign.py`, whose `aws` backend imports
boto3. `setup-python`'s interpreter does not include it, and no step installed it, so C1 would
have failed at its first AWS stage.

**Fix**, in its own commit:
- [`tools/requirements-aws.txt`](../../../tools/requirements-aws.txt) lists boto3 and its six
  dependencies, each pinned with the SHA-256 of its wheel. This is the D-36 mechanism of the lint
  tools.
- The seven credentialed jobs install it with
  `pip --require-hashes --only-binary=:all: --no-deps` **before** `configure-aws-credentials`.
  `preflight` and `report` make no AWS call; it was checked that the controllers import without
  boto3.
- The file is added to the CI dependency scan (OSV-Scanner, D-37).

**Tests:**
- every credentialed job installs before its credentials, and no install is unpinned;
- the closure is exact and hash-pinned;
- boto3 and botocore equal the development pin;
- an unhashed line is refused.

**Checked in a fresh virtual environment:**
- without the file, `import boto3` fails;
- with it, the install passed, `pip check` passed, both controllers imported, and every client
  they create was created (EC2, ECS, IAM, RDS, the tagging API, S3, Step Functions, STS);
- `a1b_roles.py plan` ran.

**Limitation:** the local interpreter is Python 3.14, and the runners use 3.12. All seven wheels
are pure Python (`py3-none-any`).

The template stays inactive.

## 6. The A1a rehearsal defect (correction kept)

- **The defect:** the rehearsals inject S3 errors as XML. Placeholders in angle brackets made the
  XML invalid. botocore then lost the code and the message, and the A1a rerun counted step 7
  "403 by W4" as passing with its attribution lost.
- **The earlier results:**
  - the rehearsal before the real run (`117d776a…`) was correct;
  - the rerun after the placeholder change (`869fac2f…`) was not;
  - the real run read S3's own messages and is unaffected.
  - Both earlier results and the original evidence are kept; see
    [the A1a resumption record](a1a-resumption.md).
- **The fix:** plain words, and the rehearsal asserts the attribution of step 7 and of the
  deletions. The corrected rehearsal gives 18 of 18 with summary `117d776a…`, **identical to the
  rehearsal before the real run**.
- **The regression test:** `tests/test_rehearsal_attribution.py` passes every injected message
  through a real botocore client and requires the code and the attribution to survive. Its
  mutation (angle brackets) shows the loss. It also requires the A1a rehearsal to keep asserting
  the attribution.
- No A1a operation was repeated on AWS.

## 7. Future activation (proposed; nothing implemented)

**Minimal `check_repo.py` change.**
- `.github/workflows/campaign.yml` is exempted from the "OIDC token permission" and "AWS
  credentials action" rules **only** when both of these hold:
  - its bytes hash to `approved.json`'s `sha256`;
  - `a1b_workflow.findings()` returns nothing.
- In every other case, all rules apply, including Terraform. Every other workflow file is
  unchanged. Sketch:

```python
APPROVED = json.loads((ROOT / "infra/github/validation/approved.json").read_text())

def approved_validation_workflow(f: str) -> bool:
    if f != APPROVED["activate_as"]:
        return False
    data = (ROOT / f).read_bytes()
    return hashlib.sha256(data).hexdigest() == APPROVED["sha256"] and not a1b_workflow.findings(data.decode())
# in check_guards: skip only the two OIDC labels of WORKFLOW_FORBIDDEN when approved_validation_workflow(f)
```

The exception names one path and one hash. Replacing the file with the operational controller
fails both, so the operational template needs its own, later authorization.

**Path and hash.**
- Path: `.github/workflows/campaign.yml`, a byte-for-byte copy of
  `infra/github/validation/campaign.yml`.
- SHA-256: `888b3cd71f4c2952dff5682b6ebd259bc2f242ed38e5de173e68dddc1c25556e`, unless a
  reviewed change updates it.

**Permissions.**
- Workflow: `contents: read`.
- The plan job: `contents: read`.
- The four role jobs: `contents: read`, `id-token: write`.

**Sessions:** 900 s each (the STS minimum), with 10-minute job timeouts.

**Environments:**
- `aws-campaign` (deploy, with the owner as required reviewer);
- `aws-campaign-cleanup`;
- `aws-campaign-run`;
- `aws-audit`.

Not used: `aws-preflight`, `aws-publish`.

**Procedure.**
1. Authorization of the activation. A pull request adds the `check_repo.py` exception and the copy
   of the file. The required checks run, and the owner merges.
2. **Execution.** The owner dispatches `campaign` from `main` with `confirm = A1b`.
   - `plan` runs.
   - `a1b-deploy` waits in `aws-campaign`. The owner approves it in the run page's review dialog,
     after checking that the run is on `main` and that `confirm` was `A1b`.
   - cleanup, run and audit follow without a reviewer.
3. **Interruption.**
   - Before approval: reject the deployment, or cancel the run.
   - After approval: cancel the run. Each job stops within its session and timeout.
   - Lease keys left `held` expire by their TTL (600 s).
   - The guard prevents any touch outside the A1b keys.
4. **Deactivation**, right after the run.
   - A pull request removes `.github/workflows/campaign.yml`, or the owner disables the workflow
     in the Actions tab, which is immediate and reversible.
   - Nothing else changes: trusts, environments and secrets stay as they are.
5. **Read-back by the operator** (read only, with its own authorization):
   - `ListObjectVersions` on the three A1b keys: expected 5, 3 and 0 versions, and no delete
     marker;
   - `GetObject` of each version;
   - `HeadObject` on the registry;
   - comparison with the uploaded reports.

**Expected evidence:**
- the four sanitized reports;
- each job's log;
- the run page: who dispatched it, who approved it, and when;
- the read-back report;
- a record in `docs/evidence/v0.8.0/` comparing each outcome with section 2's hypotheses.

**Cost (estimate, list price, us-east-1).**
- Requests, from the rehearsal's happy path:
  - 21 PutObject and 3 ListBuckets: 24 requests at USD 0.005 per 1,000, so USD 0.00012;
  - 19 GetObject and HeadObject: under USD 0.00001;
  - 6 DeleteObject, which are refused;
  - 4 STS calls, at no charge.
- Storage: 8 small versions, a few kilobytes.
- Total: **under USD 0.001**. That is not zero; it is to be reconciled with the bill.
- GitHub-hosted runner minutes are not an AWS cost.

## 8. Residual risks

- **Expectations are level-M hypotheses** until the run.
- **The run role's bucket check needs the registry to exist.** If it is absent, the run job stops
  without evidence about the run role.
- **The trusts are not exercised negatively.** A role is never attempted from another
  environment. V-1 showed that `job_workflow_ref` is evaluated.
- **The structural check binds the file, not GitHub's evaluation of it.** actionlint and zizmor
  run on it in CI.
- **The read-back uses the operator's administrator session.**
- **Once active, the file can be dispatched by anyone with write access.** Today the owner is the
  only collaborator. The deploy job still waits for the owner's approval.
