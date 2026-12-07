# Architecture alternatives

Status: **proposed, for review** (AWS v0.1.0). Region: us-east-1. Upstream baseline: v3.5.0.
Costs are gross public list prices from the snapshot in
[`cost/prices.us-east-1.json`](../cost/prices.us-east-1.json) (offer files published 2026-11-25 to
2026-12-07), priced by [`cost/estimate.py`](../cost/estimate.py), with 30% contingency. Expected
performance figures are **hypotheses** derived from the upstream measurements; nothing on AWS has
been measured.

## Common ground

Every alternative runs the same workload: the v3.5.0 generators, CDC loader, loaders, dbt project
(Splink included), SQL on FHIR compiler, HAPI servers, SMART server and gateways, with the same
seeds, datasets, thresholds and quality gates. They differ in where those processes run, how
state is stored, how they are orchestrated and how they are reached. The workload contract that
makes this possible is in [06-workload-contract.md](06-workload-contract.md).

Decisions shared by all four (each in an ADR):

- Synthetic data only; one experiment ID per campaign, carried in every resource name and tag (ADR 0007).
- Inputs (Synthea jar, validator jar, FHIR packages, CMS and FDA code system files, the
  sql-on-fhir test suite) are pre-staged in a versioned input bucket with SHA-256, so a campaign
  does not depend on what a website serves that day; tx.fhir.org stays a live dependency of HL7
  validation (ADR 0004).
- Images are built in CI, mirrored to ECR and referenced by digest.
- Evidence is exported and verified outside AWS before anything is destroyed (ADR 0008).

---

## A. EC2-based containerized baseline

One EC2 instance (m7i.xlarge: 4 vCPU, 16 GiB, the upstream runner's shape) runs the upstream
`docker-compose.yml` as it is: both Postgres databases, HAPI, the gateways and the pipeline, with
Parquet on EBS gp3. Access through SSM Session Manager (no SSH, no inbound rule).

```mermaid
flowchart LR
  subgraph VPC["VPC (one public subnet, no inbound rule)"]
    subgraph EC2["EC2 m7i.xlarge · Docker Compose"]
      PG1[(legacy Postgres<br/>wal2json)]
      PG2[(DuckLake catalog<br/>Postgres)]
      PIPE[pipeline: CDC, loaders,<br/>dbt, Splink]
      API[HAPI x2 · SMART · gateways]
      EBS[(EBS gp3<br/>Parquet, spill)]
    end
  end
  S3[(S3: inputs, evidence)]
  GH[GitHub Actions<br/>OIDC] -->|SSM RunCommand| EC2
  EC2 --> S3
```

| Attribute | Assessment |
|---|---|
| Functional equivalence | Highest: the upstream topology, unchanged; `docker` calls in the harness and checks work as they are |
| Security model | Instance role (least privilege to the buckets); no inbound; IMDSv2; EBS encrypted; secrets in Compose environment as upstream (weakest point) |
| Expected performance | Close to the GitHub runner (same shape; local sockets to Postgres); CPU model recorded |
| Scalability | Vertical only; one factor at a time |
| Availability | Single instance, single AZ |
| Operational complexity | Low to build; the host must be patched and bootstrapped (user data or AMI) |
| Portability | Highest: any VM in any cloud |
| Cost per benchmark campaign | **USD 3.65** |
| Estimated monthly production cost | Not a production design (a pet server); comparable to M1 without RDS |
| Known limitations | Not cloud-native; no managed database; long-lived host state; does not exercise IAM-per-task, managed orchestration or private DB connectivity |

## B. Serverless hybrid: ECS Fargate, S3, RDS, Step Functions — **recommended**

The pipeline runs as ECS Fargate tasks (one image, one task definition per step family); the two
Postgres databases move to RDS PostgreSQL 16 in private subnets; Parquet goes to S3 (or task
storage, ADR 0005); Step Functions replaces Airflow with the same tasks, order and retries; the
API stack runs as one multi-container ECS task, reachable only inside the VPC.

```mermaid
flowchart LR
  subgraph VPC["VPC · single AZ for experiments"]
    subgraph PUB["public subnet (egress only: no inbound rule)"]
      T1[Fargate task<br/>pipeline 4 vCPU / 16 GB]
      T2[Fargate task<br/>API stack: HAPI x2,<br/>SMART, gateways]
      T3[Fargate task<br/>checks / k6]
    end
    subgraph PRIV["private subnets (no route to the internet)"]
      R1[(RDS PostgreSQL 16<br/>legacy source<br/>logical replication)]
      R2[(RDS PostgreSQL 16<br/>DuckLake catalog)]
    end
    S3GW{{S3 gateway endpoint}}
  end
  SFN[Step Functions<br/>+ EventBridge Scheduler] -->|RunTask .sync| T1
  SFN --> T2
  L[Lambda: slot monitor,<br/>cost meter] --> R1
  T1 -->|5432 TLS| R1
  T1 -->|5432 TLS| R2
  T1 --> S3GW --> S3[(S3: inputs,<br/>lakehouse, evidence)]
  T3 --> T2
  T1 -.->|443| EXT[tx.fhir.org]
  GH[GitHub Actions · OIDC] --> SFN
  WD[watchdog Lambda<br/>separate stack] -.->|expiry| VPC
```

| Attribute | Assessment |
|---|---|
| Functional equivalence | High. Unchanged business logic; adapters for the slot drill (RDS privileges), the benchmark's resets and resource sampling, and the checks' container restarts (see the assessment's reuse table). Equivalence is proven, not assumed: the same dbt tests, EXCEPT ALL against an upstream local run at 1x, the same dataset fingerprints |
| Security model | One IAM role per task family; RDS private, TLS required, master secrets managed by RDS in Secrets Manager; S3 Block Public Access, SSE-S3, bucket policies denying non-TLS; tasks have no inbound rule; no long-lived keys (GitHub OIDC) |
| Expected performance | Hypothesis: pipeline steps within the upstream runners' spread at 1x; slower where Postgres or Parquet I/O crosses the network (CDC snapshot, catalog commits, S3 reads). The 1x sidecar control measures that effect |
| Scalability | Per-task sizing up to 16 vCPU / 120 GB; parallel factors possible with per-run databases (not used: sequential runs keep results comparable) |
| Availability | Single AZ for experiments (no failover); D adds it |
| Operational complexity | Moderate: Terraform modules, task definitions, a state machine per DAG |
| Portability | High: containers plus a thin adapter layer; maps to Azure Container Apps Jobs + Flexible Server + Blob, GCP Cloud Run Jobs + Cloud SQL + GCS |
| Cost per benchmark campaign | **USD 10.48** (RDS is 46% of it) |
| Estimated monthly production cost | M1 daily batch USD 94; M2 continuous API USD 366 (see 02-cost-estimate.md) |
| Known limitations | wal2json on RDS 16 and the slot drill's privileges are unverified until the smoke test; DuckDB S3 credential chain inside Fargate unverified; Fargate CPU model not selectable (recorded per task); task-local state (Bulk Export jobs, SMART keys) lost on task stop, as upstream |

## C. Extended AWS-managed architecture

B plus: private subnets only, with a NAT gateway and interface endpoints (ECR, Logs, Secrets
Manager, STS); an ALB in front of the APIs; customer managed KMS keys; Glue Data Catalog and
Athena over a published Parquet copy of gold; Container Insights; possibly replacing DuckLake with
Iceberg tables and Airflow with MWAA.

```mermaid
flowchart LR
  subgraph VPC["VPC · private subnets only"]
    T[Fargate tasks] --> RDS[(RDS x2)]
    T --> NAT[NAT gateway] --> EXT[internet]
    T --> VPCE{{interface endpoints}}
  end
  ALB[ALB · TLS] --> T
  T --> S3[(S3 · SSE-KMS)]
  S3 --> GLUE[Glue Data Catalog] --> ATH[Athena]
  SFN[Step Functions] --> T
```

| Attribute | Assessment |
|---|---|
| Functional equivalence | **Lower if pushed to its end.** Replacing DuckLake with Iceberg, dbt-duckdb with dbt-athena or Airflow with MWAA changes the engine and the SQL dialect under the tests: the results would no longer be the upstream results. Kept equivalent only if those replacements stay out, in which case C is "B plus managed extras" |
| Security model | Strongest network isolation of the single-AZ options; CMK key policies; private egress |
| Expected performance | As B for the pipeline; Athena adds a separate query path over published data |
| Scalability | As B; Athena scales reads independently |
| Availability | As B unless combined with D |
| Operational complexity | High: many more resources to create, tag, audit and destroy |
| Portability | Low: Glue, Athena, MWAA and Lake Formation have no like-for-like equivalents |
| Cost per benchmark campaign | **USD 16.40** (over the USD 12 benchmark allocation) |
| Estimated monthly production cost | Between M2 and M3 plus NAT and endpoints |
| Known limitations | Athena cannot read DuckLake metadata: a separate Parquet publication with its own schema is needed (ADR 0005 keeps that as an optional, later item); MWAA, Glue Spark and the NAT gateway are excluded without an approved ADR |

## D. Optional high-availability production-like profile

B (or C) across two Availability Zones: Multi-AZ RDS, two tasks per API service behind an ALB,
one NAT gateway per AZ, backups retained, alarms.

```mermaid
flowchart LR
  ALB[ALB · two AZs] --> A1[API task AZ-a]
  ALB --> A2[API task AZ-b]
  A1 --> P[(RDS primary AZ-a)]
  A2 --> P
  P <-->|sync replication| S[(RDS standby AZ-b)]
  A1 --> N1[NAT AZ-a]
  A2 --> N2[NAT AZ-b]
```

| Attribute | Assessment |
|---|---|
| Functional equivalence | As B for the data; **not** for the APIs as they are: in-memory export jobs and SMART keys are per task, so two API tasks behind a load balancer would break export polling and token validation unless upstream v3.7.0/v3.8.0 make that state persistent |
| Security model | As C |
| Expected performance | Cross-AZ latency between tasks and the primary; failover time to measure |
| Scalability | Horizontal for stateless services only |
| Availability | Survives one AZ (RDS failover, tasks in two AZs) |
| Operational complexity | Highest |
| Portability | Medium |
| Cost per benchmark campaign | **USD 22.68** (over allocation; not a benchmark profile) |
| Estimated monthly production cost | M4: **USD 1,582** per month |
| Known limitations | Blocked by upstream state handling (above); an experiment for v0.9.0 at most, after approval |

---

## Recommendation

**B, the serverless hybrid**, with two controls:

1. **Sidecar control.** In the benchmark campaign, three 1x runs with both Postgres databases as
   sidecar containers in the Fargate task (A's topology on B's compute). The difference between
   these and the RDS runs is the measured effect of the managed database, so it is not confused
   with the effect of the compute platform.
2. **Equivalence gate.** Before any cloud campaign, the AWS images run locally at 1x against the
   same upstream release (AWS v0.3.0), and the results must match upstream's own local run
   (dbt tests, EXCEPT ALL on the gold models, dataset fingerprints).

Why not the others: A is cheaper (USD 3.65 against 10.48) and more faithful, but it demonstrates a
VM, not the cloud-native architecture the project is for, and its teardown is a host, not a set of
managed resources whose lifecycle must be proven. C and D exceed the benchmark allocation and C,
taken to its end, would change the engine under the tests. Both stay documented as later options.

Decisions behind B are recorded as ADRs in [`docs/adr/`](adr/README.md), accepted at the
architecture review on 2026-12-07 (D-08, D-09 in [05-approvals.md](05-approvals.md)).

## Services evaluated and excluded

| Service | Decision | Reason |
|---|---|---|
| MWAA | excluded | Always-on environment (hourly minimum) for three DAGs; Step Functions covers the same semantics (ADR 0003) |
| EKS | excluded | Control-plane hourly charge and cluster operations for a handful of tasks |
| Redshift, Glue Spark, EMR | excluded | Would replace DuckDB/DuckLake, changing the engine under the tests |
| DMS | excluded | The upstream CDC loader (wal2json, LSN watermark) is the subject of the experiment |
| HealthLake | excluded | Would replace HAPI and the gateway semantics |
| QuickSight | excluded | Per-user subscription; the Streamlit dashboard stays in the local/GitHub path |
| NAT gateway | excluded from experiments (ADR 0004) | Hourly charge plus per-GB processing; public-subnet tasks without inbound rules and an S3 gateway endpoint give the needed egress |
| Application Load Balancer | excluded from experiments | No client outside the VPC; checks and k6 run as tasks in the VPC. Included in M2–M4 |
| Glue Data Catalog + Athena | optional, later | Needs a separate Parquet publication; Athena cannot read DuckLake metadata (ADR 0005) |
| Lambda | used | Slot monitor (5-minute schedule), cost meter, watchdog: short, cheap, VPC-attached where needed |
| SQS / SNS | SNS used for alerts only | No queue-based semantics in the upstream; SQS added only if a dead-letter path is needed by Step Functions |
| KMS customer managed keys | not in experiments | AWS managed keys avoid the monthly key charge and the 7–30 day deletion waiting period; CMKs in M2–M4 |
