# A-62 CI equivalence — post-CDC identity evidence

Recorded 2026-12-10 from the six `eq-ci-*` artifacts in
[run 48385992389](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48385992389)
at AWS commit `a9f09e3` and upstream `7920c4d`. See the
[implementation log](../../15-upstream-v3.9.0-impact.md#9-implementation-log-v070-local-d-68)
for the full run verdict.

## Observations

All six initial PBM truth files had the same digest. Every run reconciled ten
CDC relations against its own legacy PostgreSQL source with zero unmatched
rows. The sources received different changes: `mbr_mstr` received 17, 17 and
21 updates on x86_64, and 23, 25 and 19 on arm64, in reference, control and
adapted order. The CI command generates 200 events without a seed or fixed
clock. Its member-move event changes the legacy ZIP code, a Splink feature
used for comparisons and candidate blocking.

| Architecture | Compared with reference | Legacy identity rows with a different ZIP | Reviewed link changes | Correct Splink links before review (reference → other) | Correct Splink links after review (reference → other) |
|---|---|---:|---:|---:|---:|
| x86_64 | Upstream control | 34 | 0 | 2911 → 2911 | 2941 → 2941 |
| x86_64 | Adapted | 38 | 2 | 2911 → 2909 | 2941 → 2939 |
| arm64 | Upstream control | 48 | 2 | 2910 → 2910 | 2940 → 2940 |
| arm64 | Adapted | 42 | 1 | 2910 → 2911 | 2940 → 2941 |

The matched identity inputs had no differences in first name, last name,
birth date or gender. Every changed reviewed link involved a legacy member
whose ZIP differed. The two x86_64 adapted changes removed existing links.
The one arm64 adapted change added a link. Splink reported zero incorrect
links before and after review in all six runs, with 2,991 eligible truth
rows per run. The x86_64 reference's two stale review decisions became three
in both the control and adapted runs. The extra warning came from the same
`no_match` decision in both comparisons: its legacy candidate had a different
ZIP and the previously scored pair was absent in both. These are observations
from the parquet exports and saved reports. The artifacts contain CDC counts
and digests rather than a row-level event log, so the precise event sequence
cannot be reconstructed from them.

## Reproduce from the saved artifacts

Download the six `eq-ci-*` artifacts and open the selected
`gold/*.parquet` files with DuckDB. Register a view for each file under its
relation name prefixed with `ref_` or `other_`. Run these queries once per
architecture and comparison side:

```sql
select a.source_dataset, count(*) as changed_zips
from ref_identity_people a
join other_identity_people b using (source_dataset, unique_id)
where a.zip_code is distinct from b.zip_code
group by a.source_dataset;

select a.method, a.legacy_members, a.linked_correct, b.linked_correct,
       a.linked_wrong, b.linked_wrong
from ref_identity_match_quality a
join other_identity_match_quality b using (method, scope)
where a.scope = 'all';

select a.review_type, a.decision, a.is_applied, b.is_applied,
       p.zip_code is distinct from q.zip_code as candidate_zip_changed,
       exists (
           select 1 from ref_identity_matches_splink s
           where s.cardholder_id = a.cardholder_id and s.member_id = a.candidate_id
       ) as scored_reference,
       exists (
           select 1 from other_identity_matches_splink s
           where s.cardholder_id = a.cardholder_id and s.member_id = a.candidate_id
       ) as scored_other
from ref_identity_review_audit a
join other_identity_review_audit b using (review_type, cardholder_id, candidate_id)
left join ref_identity_people p
    on p.source_dataset = 'legacy' and p.unique_id = a.candidate_id
left join other_identity_people q
    on q.source_dataset = 'legacy' and q.unique_id = a.candidate_id
where a.is_applied is distinct from b.is_applied;

select count(*) as changed_links,
       count(*) filter (where exists (
           select 1
           from ref_dim_member m
           join other_dim_member n using (member_id)
           where m.member_id in (a.member_id, b.member_id)
             and m.zip_code is distinct from n.zip_code
       )) as changed_links_with_different_member_zip
from ref_member_xref a
join other_member_xref b using (cardholder_id)
where a.member_id is distinct from b.member_id;
```

Use `reports/data/cdc_reconcile.json` for the reconciliation counts and
`fingerprint.json` for the initial PBM truth fingerprint. Use
`gold/cdc_latency.parquet` for update counts by `source_table`.

## Diagnostic replay design

A diagnostic replay can use the upstream simulator's existing `--seed`,
`--as-of` and `--duration 0` options on isolated, matched states. Verify the
simulator's input tables immediately before replay, since earlier suite
steps may have mutated them. Record the simulator seed and reference date,
then compare the post-CDC current state, stale review decisions, and
linkage counts. Keep the existing CI acceptance run intact and use the
deterministic replay only to isolate adapter behavior. The current CI
verdict remains open, including the timing and concurrent-review observations
from the separate FHIR checks.

## Matched-input replay results

On 2026-12-10, ran the unchanged upstream `scripts/change_batch_test.py` at
`7920c4d` in a temporary source copy and a disposable PostgreSQL 16.16 container
at the base image digest from `upstream.lock`. The upstream test passed five
of five checks, including the different-seed negative control.

Ran a separate x86_64 comparison from two temporary copies of `7920c4d` at
AWS code commit `085a08e`. Both sides used separate source and catalog
databases in a disposable local PostgreSQL 16.16 container with wal2json.
The reference database role was a superuser and used local Parquet. The
adapted database role was a non-superuser with replication permissions and
used the two tracked patches, the `s3_emulator` dbt profile, and a loopback
Moto S3 endpoint. The cached legacy image ID was
`sha256:ca7fe0a63ed8e3d79656ccdd10e81c8864fe02883e1f0139861cce3370c1cced`.
The fixture had 400 members, 30 providers, 2,000 claims and 300 prior
authorizations. The generator seed was 42. Both sides took a CDC snapshot,
then replayed 200 events with `--duration 0 --seed 42 --as-of 2026-09-28`.
The adapted side ran `pdr-step cdc-sync` and `pdr-step cdc-reconcile`.

- Both runs committed the same 200 events, including 20 member moves.
- The ten pre-batch source digests matched, as did all ten post-batch digests.
  For each table, SHA-256 covered its sorted row MD5 hashes joined with a
  newline. The aggregate SHA-256 over the compact, key-sorted JSON mapping
  was `b5e9da3d1b07a9f57c765c08ce0c432a49c165341754fd3d8e281656a4fb89bc`
  before the batch and
  `fd3f78e1ed04801ca7ffdcda3fb09f2d7662330cadb16d71f2d8d1d552db5fb0`
  afterwards, on both sides.
- Both sides passed the selected dbt CDC build before and after the change
  batch: ten incremental models and 43 data tests, including
  `assert_cdc_current_state_matches_full`. All ten source relations
  reconciled row for row on each side. The adapted run wrote 26 objects to
  the emulator.

The replay covered a small synthetic CDC workload. The full unseeded
CI suite, FHIR checks, arm64 and live AWS remain outside this result.

The identity extension repeated the same replay with PBM generation before
the change batch (`--seed 42 --as-of 2026-09-28`) and loaded the feed after
CDC. The adapted path ran `pdr-step load-pbm`. Both sides used this explicit
dbt selection, after the CDC build and reconciliation:

```sh
dbt build --profiles-dir . --indirect-selection empty -s \
  +identity_match_quality +identity_review_audit assert_identity_review_decisions_apply
```

Both runs had 14 passes and one warning. The review assertion reported the
same 183 stale decisions on each side because the committed review seed had
no applicable pair in the reduced fixture. All 183 audit decisions and
application flags matched, as did the 253 cardholders' selected member,
candidate, model status, final status and reason, and all 48 rows of
quality metrics. The Splink `all` row recorded 225
correct links out of 232 eligible links, zero incorrect links, 1.0 precision
and 0.9698 recall on each side. The identity extension wrote 39 objects
to the S3 emulator and reproduced all CDC checks above.

The PBM truth SHA-256 was
`9bfb5108cfea8c316c75a0c575a683f8f7ca396691dc9e8feef10df61e0809fd`.
The two ordered identity JSON exports were byte-identical, with SHA-256
`482a56c6a80cfee268f096502f94cb5b9b89e0f944da9e63a896700bf1d4a410`.

## Published candidate rerun

[Run 48649070996](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48649070996)
tested `48457cc`. Input staging, all twelve workload jobs, and both
outage-proxy proofs succeeded. The comparison produced all four reports and
rejected both CI cases. Both scale cases were equivalent. Step outcomes matched
in all four reports. The rejected CI cases had these unresolved differences:

| CI case | Gold | Counts and dbt | Report paths |
|---|---|---|---|
| x86_64 | Two PBM claims for one cardholder shifted from linked to review | Review queue 20 to 21; dbt results matched | 48 quality snapshot and check paths |
| arm64 | Two PBM claims for one cardholder shifted from linked to unmatched | The stale-review test warned on five reference rows and two adapted rows | 47 quality snapshot and check paths |

The six current-artifact CDC reconciliations again compared ten tables each
with zero unmatched rows. On x86_64 the reference, control and adapted runs
recorded 14, 18 and 22 `mbr_mstr` updates respectively. On arm64 they recorded
15, 20 and 23 respectively. Joining the differing claim IDs and cardholders
back to `member_xref` and `identity_people` located one reference legacy
member per architecture whose ZIP changed. First name, canonical first name,
last name, birth date, gender and state matched for both members. The x86_64
adapted member link was sent to review because its probability fell below the
auto-link threshold; the arm64 one had no likely candidate. These two claim
differences were not present in the same-run upstream controls for this
relation. Run 48385992389 did show the same affected columns and two rows
differing for one cardholder between two unmodified upstream arm64 runs,
on different claim IDs.

For the arm64 warning, comparing the unapplied audit keys
`(review_type, cardholder_id, candidate_id)` showed that the adapted and
upstream control had the **same two** stale decisions. The reference had those
two plus three stale `no_match` decisions. All six snapshots passed their 38
quality snapshot consistency checks. The six FHIR failure reports sampled
`in-progress` before the database interruption, and neither the pre-stop
observation nor the PAS review test appeared among the unresolved paths in
this run. No allowance was added to the comparator and the CI gate stays open.

### Approved matched CDC acceptance

D-70 retains the original unseeded CI sequence as a functional and resilience
gate on both architectures. Its full comparison reports are retained for
diagnosis. A step failure still blocks the workflow, except for the existing
shared environment limitation recorded in the comparator. The existing exact
1× scale cases and cross-version regression keep their own gates.

The additional `ci-matched` suite uses the released upstream's workload through
initial FHIR publication, then applies the controlled CDC batch, rebuilds dbt,
and runs incremental publication, HAPI restart persistence and FHIR profile
validation. The unseeded suite still exercises all original authorization, PAS,
failure and quality checks. The matched CDC batch runs before the PAS fixtures
that write their own wall-clock data into the legacy database. A test-only
Python wrapper runs upstream's existing simulator with 200 events, seed 42,
zero delay, and the date recorded by the legacy generator. It records all
legacy table fingerprints immediately before and after that command.

The reference, repeat control and adapted side must provide equal batch
parameters, pre- and post-batch fingerprints and generated PBM file hashes.
A missing or mismatched input stops the matched output comparison. The matched
verdict requires identical dbt results, business Gold and row counts. The
existing comparator still reports functional FHIR outcomes and documented
platform differences. Only the matched repeat control can establish incidental
run-to-run variation in its reports and Gold timing, WAL and run metadata.
The reduced local diagnostic above remains separate from the final 1× matrix.

### First matched candidate on GitHub

[Run 48658643195](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48658643195)
tested `cfa2562`. Both matched comparisons agreed on the exact CDC inputs, dbt
results, counts and business outputs. Both also agreed on incremental
FHIR publication and HAPI restart persistence. The matched workload copied
`fhir-validate-all` from the unseeded flow, where it has Payer-to-Payer and
PAS message fixtures created by preceding API checks. The matched workload
does not run those mutating producers. The x86_64 matched reference job log reported the missing Payer-to-Payer
messages.

The matched sequence therefore uses the pinned upstream's three Gold-only
validation targets (CARIN Blue Button, PDex and Provider Access). The unseeded
case still runs all five profiles after the message producers. Separately, the
unseeded arm64 control received HTTP 409 during setup-java, so this attempt
could not show its functional verdict. The matrix permits one retry of
the same pinned Temurin setup. Both scale comparisons passed.

### Corrected matched validation run

[Run 48669477693](https://github.com/matheusjo83/payer-data-readiness-aws/actions/runs/48669477693)
at `5faaa85` passed all 20 workflow jobs. The four D-70 comparison cases were
equivalent, and both unseeded CI functional verdicts passed.

| Architecture | Unseeded CI functional | Matched CDC and publication | Scale 1× |
|---|---|---|---|
| x86_64 | Pass | Equivalent | Equivalent |
| arm64 | Pass | Equivalent | Equivalent |

Both matched suites reported identical CDC inputs, identical dbt verdicts,
counts and business Gold, and no unexplained report values. All matched
steps succeeded, including the Gold profile validators, incremental FHIR
publication and HAPI restart. The unseeded reports retained the known shared
`dq-check` environment failures and eight diagnostic PAS concurrent-review
values on each architecture. The successful functional verdicts and both
adapted outage proofs are the applicable CI acceptance evidence under D-70.
This closes the four-case equivalence portion of A-62 on `5faaa85`.
