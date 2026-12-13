# Payer Data Readiness — AWS reference architecture

An experimental, reproducible AWS implementation of
[Payer Data Readiness](https://github.com/matheusjo83/payer-data-readiness), the reference
lakehouse that turns a legacy payer warehouse into FHIR-ready data (CDC, DuckLake, dbt, Splink,
SQL on FHIR, HAPI FHIR, SMART authorization, Da Vinci prior authorization).

> **Status: AWS v0.1.0 — architecture and FinOps foundation, for review.** Nothing has been
> deployed. Authorized AWS expenditure is **USD 0.00** through AWS v0.7.0. All data is synthetic.
> This is not a certified healthcare product and makes no HIPAA, CMS or production-readiness claim.

## Upstream compatibility

| This project | Upstream | Status |
|---|---|---|
| v0.1.0 – v0.4.0 | v3.5.0 (`fb4d005`), pinned in [`upstream.lock`](upstream.lock) | authorized, local only |
| v0.5.0 / v0.6.0 / v0.7.0 | v3.6.0 / v3.7.0 / v3.8.0 | blocked until each upstream release exists |
| v0.8.0 – v1.0.0 | v3.8.0 | blocked; cloud campaigns need explicit authorization |

Gates per release: [`release-gates.json`](release-gates.json). Per-area view:
[compatibility matrix](docs/compatibility-matrix.md).

## Documents

| Document | Content |
|---|---|
| [Status](docs/status.md) | Current state, approvals so far, next steps |
| [00 Upstream assessment](docs/00-upstream-assessment.md) | Release and commit, component inventory, external dependencies, benchmarks, bottlenecks, reuse classification, decision matrix |
| [01 Architecture alternatives](docs/01-architecture-alternatives.md) | EC2, serverless hybrid (recommended), extended managed, high availability: diagrams and trade-offs |
| [02 Cost estimate](docs/02-cost-estimate.md) | Pricing method, campaigns against allocations, monthly projections, preventive cost controls |
| [03 Risk register](docs/03-risk-register.md) | 21 risks with mitigation and the release that can retire them |
| [04 Release plan](docs/04-release-plan.md) | Prioritized backlog for v0.1.0–v0.4.0; blocked releases |
| [05 Approvals](docs/05-approvals.md) | Decided items and open decisions |
| [06 Workload contract](docs/06-workload-contract.md) | Provider-independent interfaces for AWS, Azure and GCP |
| [07 Lifecycle policy](docs/07-lifecycle-policy.md) | Lifetime, teardown, residual audit |
| [08 Security requirements](docs/08-security-requirements.md) | Requirements and differences from a regulated deployment |
| [09 Experimental methodology](docs/09-experimental-methodology.md) | Stages, measures, analysis, evidence |
| [EEF on AWS](docs/evidence/v0.8.0/eef-aws.md) | Experimental Evidence Framework (common with GCP and Azure): contract `pdr.cec/1.0`, AWS adapter, conformance ([ADR 0012](docs/adr/0012-eef-adoption.md)) |
| [ADRs](docs/adr/README.md) | Eight accepted decisions |

## Reproduce the cost estimate

Python 3.11+, standard library only:

```bash
python tools/pricing/extract_prices.py download --dir .cache/pricing   # public AWS Price List files (~520 MB)
python tools/pricing/extract_prices.py extract  --dir .cache/pricing   # writes cost/prices.us-east-1.json
python cost/estimate.py --json cost/estimate.json                       # campaigns, alternatives, monthly projections
python cost/estimate.py --lines C2-benchmark                            # priced lines of one scenario
python cost/estimate.py --set M2-continuous-api.hapi_tasks=4            # what-if: override one parameter
python -m unittest discover -s tests                                    # unit tests
python tools/checks/check_repo.py                                       # JSON, links, no account IDs/ARNs/keys
tools/terraform/install.sh && tools/terraform/check.sh                  # Terraform, offline only (mocked providers)
```

The committed snapshot was taken on 2026-12-07 (offer files published 2026-11-25 to 2026-12-07);
a later download gives current prices and a different snapshot. The estimate exits non-zero if a
planned campaign exceeds its allocation, the USD 50 cap or 24 hours. The same checks run in CI
(`.github/workflows/ci.yml`) on every push and pull request, without any cloud credentials.

## How this is built

Developed with AI assistance (Claude Code) under the supervision of the upstream author, following
the upstream project's practice of design first, explicit approvals, and evidence for every claim.

## License

[MIT](LICENSE), as the upstream project.
