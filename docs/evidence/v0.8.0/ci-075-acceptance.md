# CI/CD optimization (0.8-75): acceptance in the real CI

Recorded 2026-12-21; the runs are of 2026-12-16 (Brasília; 2026-12-17 UTC). All figures are **measured** on GitHub-hosted
runners. #86 merged at `e5663aa`, applied and pushed by the owner. The logs are kept in the owner's evidence folder.

## 1. Results

| Run | Lane | Result | Wall | Runner |
|---|---|---|---|---|
| Baseline: median of ten runs before the change | every job | success | 20.2 min | 43.1 min |
| #86, the change itself (run 49952078690) | full | success | 7.4 min | 24.8 min |
| `main` after the merge (run 49953362253) | full | success | 7.7 min | 21.7 min |
| #90, a record mixed with a tool | full | success | 8.0 min | 24.2 min |
| #87, editorial Markdown only | editorial | success | 0.9 min | 1.7 min |
| #88, records only | records | success | 1.1 min | 2.3 min |
| #89, a broken record (negative) | records | **failure, merge blocked** | 1.2 min | 2.2 min |
| #91, a broken link (negative) | editorial | **failure, merge blocked** | 0.9 min | 1.5 min |

- Full validation: −60 % to −63 % of wall time against the baseline median (target −60 %; full regression target 8 to 12 min).
- Cancelling one mutation part on #90 left the consolidated `mutations` check cancelled, which counts as failing. The
  merge state was then `UNSTABLE`, not blocked, because `mutations` was not yet a required check.
- The acceptance pull requests #87 to #91 were closed without merging.
- Limits: one run per lane, so no p95; the baseline has ten runs, not the 20 of the scope.

## 2. Protection of `main`

After this proof the owner added `classify` and `mutations` to `protect-main` (2026-12-16, 23:03 Brasília). Seven checks
are now required: `checks`, `lint`, `security`, `terraform`, `adapters`, `classify`, `mutations`. The other rules are
unchanged (read back through the API). The rollback body is kept by the owner.

## 3. Secondary workflows found red

| Workflow | Cause | Action |
|---|---|---|
| `k6` | the `upstream` jobs fail by design while upstream's image has zlib CVE-2026-4738 (Critical); the `derived` jobs, which matter for C3, pass on both architectures | none: not a regression (D-65) |
| `ducklake-stress` | `cryptography` 51.0.1 (#78) in `tools/requirements-dev.txt` against upstream's pin 50.0.2: pip cannot resolve both | fixed, 0.8-82 |
| `images` (scheduled run 50834442778, 2026-12-21) | two new Critical findings in Debian's perl, in all four images | 0.8-81 |
