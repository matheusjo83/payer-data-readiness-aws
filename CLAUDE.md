# payer-data-readiness-aws

AWS reference implementation of https://github.com/matheusjo83/payer-data-readiness.
Current status and open decisions: `docs/status.md` (read it first), `docs/05-approvals.md`.

See [AGENTS.md](AGENTS.md) for the shared handoff and work-log protocol.

## Rules (from the approved version-gated plan)

- AWS v0.1.0–v0.7.0 are released. D-72 authorizes only C1 smoke under the
  approved us-east-1 plan, with a USD 4 allocation (D-102 amends D-72's USD 3). Live deployment stays
  blocked until the protected OIDC lifecycle, registry, watchdog and cleanup
  prerequisites are ready. C2, C3, C4 and release v0.8.0 require separate
  approval. See [C1 readiness](docs/evidence/v0.8.0/c1-preflight.md).
- Upstream pinned to v3.10.0 (`upstream.lock`, D-110); v3.9.0 (v0.7.0 and C1 candidate rc.7) is the historical baseline and comparison reference. Never consume upstream `main`; never modify the
  upstream repository; never upgrade upstream without an impact assessment and approval.
- Do not re-implement upstream work; do not change Splink thresholds,
  quality gates, FHIR authorization or interoperability semantics.
- Never assume free tier or credits; estimates are gross list prices. Do not claim HIPAA, CMS or
  production readiness.
- Design first: alternatives and a recommendation, approved before implementation; decisions as
  ADRs in `docs/adr/`. Keep negative results; label figures measured, estimate or hypothesis.
- Everything in the repository (code, docs, ADRs, commit messages) in professional English.
- Do not publish account IDs, ARNs, endpoints or credentials.

## Commands

- `python cost/estimate.py` — campaign and monthly estimates (non-zero exit if over allocation);
  `--set SCENARIO.PARAM=EXPR` for what-if runs; `--profile NAME` prices a deployment profile.
- `python -m unittest discover -s tests` — unit tests (standard library only).
- `python tools/checks/check_repo.py` — JSON parses, links resolve, no account IDs/ARNs/keys/endpoints.
- `tools/terraform/install.sh` — pinned IaC toolchain into `.tools/` (checksum-verified).
- `tools/terraform/check.sh` — offline fmt, validate, `terraform test` with mocks, TFLint, Checkov.
  This check never uses the AWS backend. Real operations belong to the authorized protected campaign workflow.
- `tools/upstream/fetch.sh && tools/upstream/prepare.sh` — pinned upstream into `.upstream/` (read-only)
  and the patched build copy in `.build/upstream` (listed patches in `patches/upstream/`).
- `adapters/bin/pdr-step <step>` — workload entry point (upstream `make` target, `docker` shim on PATH);
  `PDR_UPSTREAM_DIR=.build/upstream`, `PDR_PLATFORM=local|aws`.
- `PDR_INTEGRATION=1 python -m unittest discover -s tests/integration -t .` — needs PostgreSQL, moto,
  psql (see the `adapters` job in `.github/workflows/ci.yml`).
- `images/build.sh && images/smoke.sh` — build the pipeline, API, dashboard and legacy-db images for this
  machine (bases pinned by digest in `upstream.lock`) and smoke-test them offline.
- `python tools/inputs/stage.py` — stage every external input into `.inputs/` (mirror of the input
  bucket), verified against upstream pins and `tools/inputs/inputs.lock.json` (`--update-lock` to change it).
- `python tools/inputs/campaign.py --dir .inputs-campaign` — fetch and check the C1 inputs (`campaign-inputs.lock.json`); the
  deploy and smoke stages use the same module (0.8-24).
- `python tools/contract/requirements.py` — what each C1 step needs against the rendered task definitions and policies (in the
  Terraform check); `python tools/contract/run.py --out DIR [--faults]` — the C1 workload in containers from that contract
  alone (R-1; needs Docker, moto and the local images; always a simulation, never AWS evidence). `tools/contract/c1-expected.json` is the approved C1 baseline (D-116): only a reviewed commit changes it.
- `python -m pdr_adapters.lakehouse_check [--footers]` (with `PYTHONPATH=adapters` and a step's environment) — catalog against bucket, after a failure or by hand;
  `pdr-step` runs it around every writing step (`docs/30-object-storage-recovery.md`). `python tools/inputs/frozen_dataset.py` — frozen Synthea dataset, not adopted.
- `python tools/contract/compare_aws.py --out FILE RECORDS [RECORDS ...]` — a C1 run on AWS against that baseline, from the campaign's downloaded stage records (0.8-104).
- `python tools/asl/harness.py infra/state-machines/NAME.asl.json --set key=value ...` — run a state
  machine locally (ECS tasks become `pdr-step`); tests in `tests/test_asl.py`.
- `tools/lambda/build_slot_check.sh` — reproducible arm64 package of the slot check Lambda in `.build/lambda/`.
- `tools/equivalence/run.py reference|adapted --suite ci|scale --upstream DIR --out DIR`, `snapshot.py`,
  `compare.py --reference --adapted --control` — 1x equivalence (workflow `equivalence`; adapted side
  needs `eval "$(tools/equivalence/bootstrap.sh)"` first). Exclusions only in `tools/equivalence/volatile.json`, with reasons.
- `tools/regression/overlay.py --base DIR --harness DIR --out DIR [--patches]`, `lineage.py --check|--write` (identity lineage from `dbt ls`, `lineage.json`), `classify.py --base --head --control
  [--head-other] --side --out` — cross-version regression (workflow `regression`): previous pin's pipeline on the pinned
  harness, classes E/T/Q/R, upstream's published 1x identity figures (`published.json`); explanations only in `explained.json`.
- `python tools/regression/measurements.py judge|calibrate` — regression method 2 (D-113): times, memory and sizes judged by five controls per side;
  `classify.py` without `--method 2` stays method 1 (`tools/regression/method.json`).
- `python tools/pricing/extract_prices.py download|extract --dir .cache/pricing` — price snapshot.
- `tools/security/install.sh` — pinned Ruff, ShellCheck, actionlint, zizmor, OSV-Scanner, Grype into `.tools/`
  (job `lint`); `python tools/security/sources.py kev --out FILE`, then
  `python tools/security/scan.py deps|images|artifact --kev FILE --out DIR FILES...` — the security gate (`docs/29-security-gate.md`; red on the current baseline, never relaxed), exceptions only in
  `tools/security/waivers.json` (by vulnerability ID, reason, owner, expiry).
- `python tools/security/integration.py merge|state|known|propose` — may a pull request be merged (D-126, ADR 0017): compares it with `main`, never approves operation. `tools/security/baseline.json`
  changes only by the owner's review of the exact commit; the operational gate is the job `operational-security` with `images/build`, required by `gate.py` and `candidate.py`.
- `python tools/security/sanitize.py PATHS --report FILE` — remove account IDs, ARNs, endpoints, keys, tokens
  (patterns shared with `check_repo.py`) before any log or evidence leaves a run. Fail closed (ADR 0016, `publication.py`): what cannot be
  sanitized and checked is withheld, exit 1; write a run's records to a private directory, never straight into an uploaded one.
- `python tools/release/gate.py VERSION [--commit REF] [--offline] [--out FILE]` — release gate check; run it before every
  `gh release create` (D-40); the `release` workflow runs it on `v*` tags.
- `python -m pdr_adapters.smart_keys store|stage|promote|register-key|retire-key` (with `PYTHONPATH=adapters`) — the SMART
  client keys on AWS (A-58): writer post-step and planned rotation; families and secrets in `infra/smart-keys.json`.
- `python -m tools.eef_report extract|report|fixture|png|package` — derived EEF reports from preserved evidence, offline
  (`docs/evidence/v0.8.0/eef-editorial/`; originals are only read; a test compares the committed output).
- `python tools/lifecycle/simulate.py STAGE --dir DIR --scenario success|failure|cancel|timeout|cost-shutdown` —
  lifecycle against the fake cloud only (moto at a loopback `AWS_ENDPOINT_URL`); workflow `lifecycle`.
