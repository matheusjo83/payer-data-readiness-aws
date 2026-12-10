# A-62 FHIR export state before database interruption

Investigated 2026-12-10 at upstream `7920c4d` and AWS checkout `c0b34aa`.

## Existing run evidence

In [run 48385992389](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48385992389)
at AWS `a9f09e3`, the arm64 adapted run observed `accepted` before stopping
the legacy database. The other five CI runs observed `in-progress`. Each
side passed all four database-down assertions. Fourteen older reports from
runs 48167405921, 48175672274 and 48182766686 also showed `in-progress` and
passed those four assertions. Those reports used the earlier v3.7.0 pin. Both upstream arm64 reports from
[run 48376703307](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48376703307)
at `c5cc106` also observed `in-progress` and passed all four assertions.
Across these artifacts, the only naturally observed `accepted` state was
on the adapted arm64 run at `a9f09e3`.

The pinned upstream gateway inserts the export as `accepted`, starts a
background thread, and answers HTTP 202. The worker's claim transitions the
row to `in-progress` and increments the attempt counter. The upstream
failure check reads the row once, immediately after the 202 and before issuing
the database stop. Its functional checks then verify service errors during
the outage, the database coming back, completion of the same export on its
first attempt, and completion of a new export.

## Controlled local verification

Run the pinned upstream `check_database_down` on loopback against its
Provider Access HTTP handler and job store in PostgreSQL 16.16. Use two
roles in separate disposable databases: a PostgreSQL superuser and a
non-superuser that owns the application database. Use the cached PostgreSQL
base image pinned in `upstream.lock`, with a stable loopback port across
stop and start. Keep the gateway process running while restarting only
the diagnostic database container.

Supply a synthetic provider token and attribution group through local test
doubles, and replace only export content generation with a synthetic
manifest and one Patient NDJSON file. Keep the upstream routes, database
error mapping, PAS read, persistent job store, and job retry logic. Set a
short worker retry interval for the probe. Force each ordering by using a
thread barrier:

- `accepted`: delay the first worker claim until after the database stop.
- `in-progress`: wait for the first claim before reading the row, then hold
  export completion until after the database stop.

In each case, verify the worker reaches a real connection failure after
the stop. Resume the upstream check, restart the database, and inspect
the export row and the four recorded assertions.

| Database role | State sampled before stop | Database failure while the worker ran | Upstream assertions passed |
|---|---|---|---:|
| Superuser | `accepted` | Claim retried | 4/4 |
| Superuser | `in-progress` | Completion write retried | 4/4 |
| Non-superuser owner | `accepted` | Claim retried | 4/4 |
| Non-superuser owner | `in-progress` | Completion write retried | 4/4 |

All four probes returned 503 for status, new export, and PAS read during the
outage. The status response included Retry-After. After restart the original
export returned 200 with one attempt and one output file, and a subsequent export
went from 202 to 200. SHA-256 of the four structured local reports:
`cdab5c07eb83276cbdfaeca2aa99d9e5864b5821a41a9b76f18d547cbed38ad5`.

This x86_64 diagnostic demonstrates that both observations are possible with
the pinned gateway and compatible with the database-outage checks. The worker
ordering was controlled, authentication and the upstream content were fixtures,
and no natural upstream arm64 observation of `accepted` was found. Keep the
original arm64 CI verdict open and verify the full four-case matrix on the
release candidate. No comparator or gate change was made.
