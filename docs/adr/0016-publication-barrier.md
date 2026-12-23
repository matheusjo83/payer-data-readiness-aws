# ADR 0016: A fail-closed barrier before publication

- **Status:** approved in principle by the owner on 2026-12-23 (D-117); this implementation waits for review
- **Date:** 2026-12-23
- **Decision ID:** D-117

## Context

The repository is public, so everything a workflow uploads is public. A review found AWS resource identifiers in
published records of earlier runs. They were removed, after private copies were verified. No password, key, token or
other credential was found, in the artifacts, the job logs, the Git history, the pull requests or the releases.

The sanitizer existed, but each publisher had to call it, it changed files in place, and it returned success also for
files it could not read. Nothing checked its result.

## Options

| Option | For | Against |
|---|---|---|
| A. A sanitizing step before each upload, in each workflow | visible in the workflow | one more call to forget; a killed step leaves unsanitized files where the upload finds them |
| B. A private repository, or private storage of records | nothing public | loses the public evidence that the project exists to show; needs new infrastructure |
| **C. The producer writes to a private directory; only a checked copy reaches the uploaded one** | an omission, a failure or a kill publishes nothing; no change to the workflows | code between the records and their publication, which must never hold back a cleanup |

## Decision

Option C, in `tools/security/publication.py`:

1. **Records are made in a private directory.** The uploaded directory gets a sanitized copy, after the copy is checked.
   `tools/security/sanitize.py`, which the other workflows with AWS access call, moves its paths away first and follows the same rule.
2. **The check does not trust the sanitizer.** A copy is refused if a file is binary, compressed or a link; if a pattern of the repository
   check matches, or a second pass would change something; if a value the process holds (account, credentials) is there, also in base64,
   hexadecimal or URL encoding; if JSON, JSON lines, CSV or XML lost its form; if a sealed package no longer matches its checksums; or if a
   file name holds an identifier.
3. **A refusal withholds the whole artifact.** A notice, `WITHHELD.json`, takes its place, with kinds and file names and no value.
4. **A refusal never stops a destroy, a cleanup or an audit.** These stages keep their own result. The three small records that later jobs need
   (`deployment.json`, `handoff.json`, `ownership.json`) are accepted by their exact fields and forms, so they survive a refusal. Any other
   stage fails, and the campaign goes to its destroy. A campaign with withheld records is never reported clean.
5. **A test reads the workflows:** each upload of a job with AWS credentials must take a directory that only the barrier fills.

## Consequences

- A withheld record is lost with the runner, since it is not public and has no private store. The campaign is then incomplete evidence. A private
  store would need infrastructure and its own decision.
- An evidence package that would still need sanitizing is withheld, not changed: its checksums are what the destroy job compares.
- Workflows without AWS access (tests, equivalence, regression, images) handle synthetic data and hold no AWS credential. They stay outside the
  barrier; some publish binary files, which it would refuse.
- **Known limit:** the action that assumes the AWS role prints the role's unique ID in the job log. It is not a credential and gives no access.
  The barrier covers files, not the log of a third-party action.
- Patterns cannot know every form of a secret. The values the process holds are searched literally; others are found only by pattern.

## Validation

Offline, with made-up identifiers and credentials: `tests/test_publication.py`, and the `d117` tests of `tests/test_campaign.py`, which run deploy,
destroy and audit against a fake cloud with a sanitizer that fails. Five mutations that weaken it are all detected. The barrier was also run on private copies of real records: all were
published, with no identifier left and every file present. That run found one form the patterns missed, an ARN without a resource; the check refused it, and
the pattern is corrected.
