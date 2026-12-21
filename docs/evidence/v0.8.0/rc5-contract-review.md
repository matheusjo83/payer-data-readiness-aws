# rc.5: review of the operational contracts behind the earlier failures

Prepared 2026-12-21, offline, on the owner's instruction after D-101 (item 5). It reuses existing evidence where the inputs
are unchanged and repeats no test without a reason. **No AWS operation.** NOT SHOWN EQUIVALENT unchanged.

**Inputs since the evidence.**
- From `14a4c0d`, where the `images` run 50910149641 is recorded, to `main` at `9daf18b`: nothing changed in `images`,
  `adapters`, `upstream.lock`, `patches`, `infra`, `lifecycle`, `tools/lifecycle` or the workflows.
- From the merge of #99 (`7c168b8`): only `images/pipeline/requirements.txt` changed (boto3 1.45.0, #101), and run
  50910149641 covers that change.

| Contract (earlier failure) | Evidence | Inputs unchanged? | Status |
|---|---|---|---|
| Read-only root, writable `/scratch` only (0.8-76, 0.8-83; rc.4 `Seed` Errno 30) | #99: working copy in `/scratch/upstream`, declared volumes, `/scratch` owned by 10001 with mode 0700. Images runs 50897166850 and 50910149641: the read-only checks pass on amd64 and arm64 (`views` runs in the working copy; a root-owned `/scratch` exits 2 cleanly) | yes | **proven offline** (Docker `--read-only`); not yet in Fargate |
| Seed, PBM, Synthea (rc.4 `Seed` exit 1) | bwrap simulation, read-only root: `synthea` exit 0, `views` exit 0, source tree unchanged ([rc.5 implementation](rc5-implementation.md)) | yes | proven in simulation |
| dbt under the read-only root | `dbt parse` in a copy passed; `dbt` against PostgreSQL **not proven** under a read-only root | — | **gap** (R-1) |
| Evidence export and its verification (0.8-77) | rc.4 export succeeded; D-101: `delete-verified` verified the exported package against the campaign artifact in AWS ([results](cleanup-079-results.md)) | yes | **proven in AWS** |
| Versioned S3 reads (0.8-77) | applied 2026-12-21 (D-101); simulation 454 rows, 0 mismatches; real-name checks; used by the execute | yes | **proven in AWS** |
| IAM permissions of the campaign roles | guardrails applied from `6f98ba2`, post-apply `No changes`; the full simulation is the current baseline | yes | proven (simulation) |
| Cleanup, lease, independent audit (0.8-69, 0.8-70, rc.3 and rc.4 recoveries) | D-101: plan and execute `clean`, lease taken and released (generation 3), verify `audited-clean`, the owner-session audit agrees | yes | **proven in AWS** |
| Financial controls (0.8-74) | the cumulative control of the second execution, implemented offline with tests and mutations (this pull request) | new | implemented offline |
| Financial controls during a run | the in-run cost guard projects one execution's cost against 90 % of the campaign allocation, not against what earlier attempts left (**0.8-86**) | — | **finding** |
| Mechanical blocking of candidates | `candidate.py`: only `authorized` is admitted; `retired` and `consumed` are refused, a number is never reused; the cap is cumulative (ADR 0014). rc.4 is retired in the finance pull request | yes | proven offline (tests) |
| Image publication with Critical findings (0.8-81) | `publish.yml` and `images` run the Grype gate; the perl CVEs block all four images; no waiver (D-100) | — | **blocked by design** |

## Recommendations (small, offline)

- **R-1, dbt under a read-only root.** Run the pipeline image with `--read-only`, the `/scratch` volume and a PostgreSQL
  container, through `lakehouse-full-refresh`, once and locally. It is the only step of the rc.4 failure class without
  evidence. Not run here: it needs the local image build and costs nothing in AWS. Proposed before the rc.5 pin.
- **R-2, the in-run cost guard (0.8-86).** Stop a run at 90 % of what the candidate may still spend, instead of 90 % of
  the campaign allocation. The admission gate and the second-execution gate already count earlier spend. A small change
  in `tools/lifecycle/campaign.py`, proposed for the rc.5 pull request. Not done here, to keep this change contained.

## 0.8-81 (perl): status and safe alternatives

**Status, read 2026-12-21 23:40Z:** the Debian tracker still lists both CVEs as vulnerable in bookworm, bookworm-security,
trixie, forky and sid, with no DSA. Publication stays blocked and no exception is granted (D-100, D-102).

Alternatives, evaluated on paper only:

| Option | Removes the finding? | Function, reproducibility, provenance | Verdict |
|---|---|---|---|
| Wait for the Debian fix, then rebuild on the new base digest | yes, when it ships | nothing else changes; the existing evidence stays valid apart from the rebuild | **recommended** |
| Remove `perl`, `libperl` or `perl-modules` from the image | no: `perl-base` is Essential in every Debian image and carries the same source-package finding | forcing it out breaks `dpkg` and hides the package from the SBOM rather than fixing it | rejected |
| Another Debian release (bookworm) | no: also vulnerable | — | rejected |
| A non-Debian base (Wolfi-style glibc, distroless, Alpine) | probably | changes the C library or Python build, `postgresql-client` and the system libraries under the pipeline. It needs an ADR, the image contracts again, the equivalence and regression evidence again, and the upstream's pins checked for wheels | only if the fix is not out by an agreed date; an ADR first |

Proposal: wait. If Debian has no fix by 2027-01-05, prepare an ADR on a non-Debian base, as a design decision for the
owner, with no implementation before approval.

## Still blocking

- 0.8-81: perl. All Debian releases are vulnerable with no fixed version (tracker read 2026-12-21). No exception.
- The C1 cap and the rc.4 retirement: in the finance pull request, pending the owner's confirmation.
- Cycle 2: 0.8-74 is implemented here and becomes effective on merge. Cycle 2 still needs a passed cycle 1 and its own
  authorization.
