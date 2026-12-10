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

## Follow-up experiment

A diagnostic replay can use the upstream simulator's existing `--seed`,
`--as-of` and `--duration 0` options on isolated, matched states. Verify the
simulator's input tables immediately before replay, since earlier suite
steps may have mutated them. Record the simulator seed and reference date,
then compare the post-CDC current state, stale review decisions, and
linkage counts. Keep the existing CI acceptance run intact and use the
deterministic replay only to isolate adapter behavior. The current CI
verdict remains open, including the timing and concurrent-review observations
from the separate FHIR checks.
