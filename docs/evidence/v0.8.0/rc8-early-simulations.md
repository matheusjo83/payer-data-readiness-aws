# rc.8: lifecycle simulations and pre-pin check, done in advance

2026-12-24, on the owner's authorization of the same day. Fake cloud on GitHub runners: no AWS call, USD 0.00. No tag, publication or change of the candidate.

**Result: the four simulations passed on the reference commit, and `prepin.py` answers "may be pinned".** rc.8 stays `proposed`.

| Scenario | Run | Run's own conclusion | `verify` job |
|---|---|---|---|
| success | [51561641544](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/51561641544) | success | **success** |
| failure | [51561646042](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/51561646042) | failure, by design | **success** |
| cancel | [51561650409](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/51561650409) | cancelled, by design | **success** |
| timeout | [51561655263](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/51561655263) | failure, by design | **success** |

All four ran at `d4efbfed37ab443639313e5402805e25d7c2a6e1`, once each, about 4 minutes in parallel. The `verify` job is the one that counts: it checks that export, destroy, audit and reconcile were reached.
`prepin.py` also confirmed the CI and image runs of that commit, the `proposed` entry and the cap of USD 2.98.

## Can they be reused?

**Yes, approved by the owner (D-121). They do not need to be repeated in the next session**, while these conditions hold:

| Condition | Why |
|---|---|
| The candidate is pinned at this same commit | `prepin.py` requires the four scenarios on the exact commit |
| `main` receives only records until then | any other change refuses the candidate anyway |
| The runs still exist in GitHub | the admission reads them online; the artifacts are kept for 90 days, and a copy with checksums is kept outside the repository |

The code sets no age limit for these runs. **Still to repeat in the next session:** `prepin.py` itself (seconds, read-only), the security revalidation before the publication and before each execution, and the whole go/no-go.
Those depend on the day, not on the commit.

## Admission rehearsed offline

The records of the authorization were written in a throwaway clone, with a local tag that was never pushed, and checked with `candidate.py --offline`:

- the pin, the ancestry, the upstream pin, the cap and "only records changed" pass;
- the candidate is **refused for the missing approval of the owner**, as it must be;
- the financial gate accepts two executions at the planned figure (USD 1.02 booked);
- a change to `cost/campaign-ledger.json` **refuses the candidate**: this confirms the [note on the ledger](billing-2026-12-24.md#5-the-ledger-is-not-changed-yet).

The draft of the four files is kept outside the repository, without an approval. It becomes a pull request only after the authorization.

## Security, looked at early

CISA's catalog of 2026-12-23 (1,867 entries, none new since the review) lists none of the 12 accepted CVEs, and Debian's fixed versions are the ones recorded. This does **not** replace the revalidation.
